#include "run_slots.inc"
#define RV_RUNS_USAGE "omnis run-rv64 --slice-instructions 명령수 --image 파일.elf|파일.bin [--from-obc 파일.obc [함수] [--exact | --exact-small | --exact-opt]] [--limit 명령수] [--image 파일 ...]"
typedef struct {
    const char *path,*entry,*digest;
    int exact;
    RvEmit plan;
    RvDebug debug;
} RvBinding;
typedef struct { RunSlot slot; RvBoard board; RvBinding *binding; } RvJob;

static int rv_job_advance(RunSlot *job,unsigned slice) {
    return rv_advance(&((RvJob *)job)->board,slice);
}

/* Use the single-board decoder even for malformed results. Only decoding
   may recover here. Host allocation failures and internal errors stay fatal. */
static const char *rv_try_value(const RvBoard *board,char number[96],ReviewFailure *failure) {
    ReviewFailure *outer=task_run->failure;
    task_run->failure=failure;
    if(setjmp(failure->jump)) {
        task_run->failure=outer;
        return NULL;
    }
    const char *value=rv_value(board,number);
    task_run->failure=outer;
    return value;
}

static int rv_job_result(Buffer *out,const RunSlot *job,unsigned index) {
    const RvJob *image=(const RvJob *)job;
    const RvBoard *b=&image->board;
    tool_document_location(job->path);
    char prefix[384];
    int n=snprintf(prefix,sizeof(prefix),
        "%s{\"index\":%u,\"imageSha256\":\"%s\",\"limit\":%u,\"instructions\":%u,"
        "\"stack_peak\":%u,\"bank_switches\":%u,\"pc\":\"0x%llx\",\"turns\":%u,\"lastTurn\":%u,",
        index>1?",":"",index,job->digest,b->limit,b->count,b->stack,b->switches,
        (unsigned long long)b->pc,job->turns,job->last);
    if(n<0||(size_t)n>=sizeof(prefix)) om_fail("E_INTERNAL","보드 실행 정보를 표시하지 못했습니다.");
    append(out,prefix);
    if(image->binding) {
        append(out,"\"obcSha256\":"); json_string(out,image->binding->digest); append(out,",");
    }
    Allocation *base=allocations; size_t bytes=allocated;
    ReviewFailure failure={0};
    char number[96];
    const char *value=rv_try_value(b,number,&failure);
    Allocation *end=allocations; size_t used=allocated;
    if(value) {
        append(out,"\"status\":\"returned\",\"value\":");
        json_string(out,value);
    } else {
        append(out,"\"status\":\"fault\",\"code\":");
        json_string(out,failure.code);
        append(out,",\"message\":");
        json_string(out,failure.message);
        if(image->binding) {
            const RvDebug *debug=&image->binding->debug;
            SourceLocation site=rv_locate(debug,rv_diagnostic_pc(b,debug));
            if(site.line) {
                append(out,",\"origin\":{\"line\":"); integer_text(out,site.line);
                if(site.file) { append(out,",\"file\":"); json_string(out,site.file); }
                if(site.path) { append(out,",\"path\":"); json_string(out,site.path); }
                if(site.id) { append(out,",\"id\":"); json_string(out,site.id); }
                append(out,"}");
            }
        }
    }
    append(out,"}");
    discard_between(base,bytes,end,used);
    return failure.code!=NULL;
}

static int rv_run_group(int argc,wchar_t **argv) {
    if(argc<6) om_fail("E_ARGUMENT",RV_RUNS_USAGE);
    unsigned slice=run_quantity(argv[3],RV_INSTRUCTION_LIMIT),count=0,pending=0;
    RunSlot *jobs[RUN_IMAGES_MAX];
    for(int i=4;i<argc;) {
        if(wcscmp(argv[i++],L"--image")||i==argc||!*argv[i]||!wcsncmp(argv[i],L"--",2))
            om_fail("E_ARGUMENT",RV_RUNS_USAGE);
        if(count==RUN_IMAGES_MAX) om_fail("E_COUNT","한 번에 보드 입력을 %d개까지 지정하세요.",RUN_IMAGES_MAX);
        RvJob *job=om_alloc(sizeof(*job));
        jobs[count++]=&job->slot;
        job->slot.path=utf8(argv[i++]);
        job->board.limit=RV_INSTRUCTION_LIMIT;
        if(i<argc&&!wcscmp(argv[i],L"--from-obc")) {
            if(++i==argc||!*argv[i]||!wcsncmp(argv[i],L"--",2)) om_fail("E_ARGUMENT",RV_RUNS_USAGE);
            RvBinding *binding=job->binding=om_alloc(sizeof(*binding));
            ++pending;
            binding->path=utf8(argv[i++]);
            if(i<argc&&wcsncmp(argv[i],L"--",2)) {
                if(!*argv[i]) om_fail("E_ARGUMENT",RV_RUNS_USAGE);
                binding->entry=utf8(argv[i++]);
            }
            if(i<argc&&(binding->exact=rv_exact_option(argv[i]))) ++i;
        }
        if(i<argc&&!wcscmp(argv[i],L"--limit")) {
            if(++i==argc) om_fail("E_ARGUMENT",RV_RUNS_USAGE);
            job->board.limit=run_quantity(argv[i++],RV_INSTRUCTION_LIMIT);
        }
    }
    /* Complete the per-input proofs before reusing the loader. Only the
       last bound program can borrow the current type table. */
    int opened=0;
    for(unsigned i=0;i<count;++i) {
        RvJob *job=(RvJob *)jobs[i];
        rv_open_board(&job->board,jobs[i]->path,&jobs[i]->digest);
        RvBinding *binding=job->binding;
        if(!binding) continue;
        if(!opened) { open_standalone_checker(NULL,NULL); opened=1; }
        reset_image_input();
        load_board_obc(binding->path,&binding->digest);
        binding->plan=rv_prepare_target(find_entry(binding->entry),binding->exact,NULL,--pending!=0);
    }
    /* No guest RAM or dispatch until every code and ROM comparison passes. */
    for(unsigned i=0;i<count;++i) {
        RvJob *job=(RvJob *)jobs[i];
        RvBinding *binding=job->binding;
        if(!binding) continue;
        tool_document_location(binding->path);
        RvEmit e=rv_emit_prepared(binding->plan,0);
        tool_document_location(binding->path);
        binding->debug=rv_bind_board(&job->board,&e);
    }
    om_memory_begin();
    for(unsigned i=0;i<count;++i) {
        RvBoard *b=&((RvJob *)jobs[i])->board;
        tool_document_location(jobs[i]->path);
        rv_start_board(b,b->limit);
    }
    unsigned turns=run_schedule(jobs,count,slice,rv_job_advance,NULL);
    return run_report(jobs,count,slice,turns,"omnis-rv-runs/1",rv_job_result);
}
