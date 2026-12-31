#include "run_slots.inc"
#define RV_RUNS_USAGE "omnis run-rv64 --slice-instructions 명령수 --image 파일.elf|파일.bin [--limit 명령수] [--image 파일 ...]"
typedef struct { RunSlot slot; RvBoard board; } RvJob;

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
    const RvBoard *b=&((const RvJob *)job)->board;
    tool_document_location(job->path);
    char prefix[384];
    int n=snprintf(prefix,sizeof(prefix),
        "%s{\"index\":%u,\"imageSha256\":\"%s\",\"limit\":%u,\"instructions\":%u,"
        "\"stack_peak\":%u,\"bank_switches\":%u,\"pc\":\"0x%llx\",\"turns\":%u,\"lastTurn\":%u,",
        index>1?",":"",index,job->digest,b->limit,b->count,b->stack,b->switches,
        (unsigned long long)b->pc,job->turns,job->last);
    if(n<0||(size_t)n>=sizeof(prefix)) om_fail("E_INTERNAL","보드 실행 정보를 표시하지 못했습니다.");
    append(out,prefix);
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
    }
    append(out,"}");
    discard_between(base,bytes,end,used);
    return failure.code!=NULL;
}

static int rv_run_group(int argc,wchar_t **argv) {
    if(argc<6) om_fail("E_ARGUMENT",RV_RUNS_USAGE);
    unsigned slice=run_quantity(argv[3],RV_INSTRUCTION_LIMIT),count=0;
    RunSlot *jobs[RUN_IMAGES_MAX];
    for(int i=4;i<argc;) {
        if(wcscmp(argv[i++],L"--image")||i==argc||!*argv[i]||!wcsncmp(argv[i],L"--",2))
            om_fail("E_ARGUMENT",RV_RUNS_USAGE);
        if(count==RUN_IMAGES_MAX) om_fail("E_COUNT","한 번에 보드 입력을 %d개까지 지정하세요.",RUN_IMAGES_MAX);
        RvJob *job=om_alloc(sizeof(*job));
        jobs[count++]=&job->slot;
        job->slot.path=utf8(argv[i++]);
        job->board.limit=RV_INSTRUCTION_LIMIT;
        if(i<argc&&!wcscmp(argv[i],L"--limit")) {
            if(++i==argc) om_fail("E_ARGUMENT",RV_RUNS_USAGE);
            job->board.limit=run_quantity(argv[i++],RV_INSTRUCTION_LIMIT);
        }
    }
    for(unsigned i=0;i<count;++i)
        rv_open_board(&((RvJob *)jobs[i])->board,jobs[i]->path,&jobs[i]->digest);
    om_memory_begin();
    for(unsigned i=0;i<count;++i) {
        RvBoard *b=&((RvJob *)jobs[i])->board;
        tool_document_location(jobs[i]->path);
        rv_start_board(b,b->limit);
    }
    unsigned turns=run_schedule(jobs,count,slice,rv_job_advance,NULL);
    return run_report(jobs,count,slice,turns,"omnis-rv-runs/1",rv_job_result);
}
