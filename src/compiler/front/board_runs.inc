/* A run group admits every image before executing any of them. Each job
   owns a private OM-RV1 address space. The host heap is shared and bounded. */
enum { RV_MAX_IMAGES=16 };
#define RV_RUNS_USAGE "omnis run-rv64 --slice-instructions 명령수 --image 파일.elf|파일.bin [--limit 명령수] [--image 파일 ...]"
typedef struct {
    RvBoard board;
    const char *path,*digest;
    unsigned turns,last;
} RvJob;

static unsigned rv_allowance(const wchar_t *s) {
    unsigned n=0;
    for(;*s;++s) {
        if(*s<L'0'||*s>L'9'||n>(RV_INSTRUCTION_LIMIT-(unsigned)(*s-L'0'))/10)
            om_fail("E_ARGUMENT","명령 수는 1부터 %u까지의 정수입니다.",RV_INSTRUCTION_LIMIT);
        n=10*n+(unsigned)(*s-L'0');
    }
    if(!n) om_fail("E_ARGUMENT","명령 수는 1 이상이어야 합니다.");
    return n;
}

/* Use the single-board decoder even for malformed results. Only decoding
   may recover here. Host allocation failures and internal errors stay fatal. */
static const char *rv_try_value(const RvBoard *board,char number[96],ReviewFailure *failure) {
    ReviewFailure *outer=review_failure;
    review_failure=failure;
    if(setjmp(failure->jump)) {
        review_failure=outer;
        return NULL;
    }
    const char *value=rv_value(board,number);
    review_failure=outer;
    return value;
}

static int rv_job_result(Buffer *out,const RvJob *job,unsigned index) {
    const RvBoard *b=&job->board;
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
    unsigned slice=rv_allowance(argv[3]),count=0;
    RvJob *jobs[RV_MAX_IMAGES],*ready[RV_MAX_IMAGES];
    for(int i=4;i<argc;) {
        if(wcscmp(argv[i++],L"--image")||i==argc||!*argv[i]||!wcsncmp(argv[i],L"--",2))
            om_fail("E_ARGUMENT",RV_RUNS_USAGE);
        if(count==RV_MAX_IMAGES) om_fail("E_COUNT","한 번에 보드 입력을 %d개까지 지정하세요.",RV_MAX_IMAGES);
        RvJob *job=om_alloc(sizeof(*job));
        jobs[count++]=job;
        job->path=utf8(argv[i++]);
        job->board.limit=RV_INSTRUCTION_LIMIT;
        if(i<argc&&!wcscmp(argv[i],L"--limit")) {
            if(++i==argc) om_fail("E_ARGUMENT",RV_RUNS_USAGE);
            job->board.limit=rv_allowance(argv[i++]);
        }
    }
    for(unsigned i=0;i<count;++i) rv_open_board(&jobs[i]->board,jobs[i]->path,&jobs[i]->digest);
    om_memory_begin();
    for(unsigned i=0;i<count;++i) {
        tool_document_location(jobs[i]->path);
        rv_start_board(&jobs[i]->board,jobs[i]->board.limit);
        ready[i]=jobs[i];
    }

    /* Compact in place, preserving the order of the surviving jobs. */
    unsigned turns=0,pending=count;
    while(pending) {
        unsigned next=0;
        for(unsigned i=0;i<pending;++i) {
            RvJob *job=ready[i];
            ++job->turns;
            job->last=++turns;
            if(!rv_advance(&job->board,slice)) ready[next++]=job;
        }
        pending=next;
    }

    Buffer out={0};
    append(&out,"{\"format\":\"omnis-rv-runs/1\",\"sliceInstructions\":");
    integer_text(&out,(int)slice);
    append(&out,",\"turns\":"); integer_text(&out,(int)turns);
    append(&out,",\"images\":[");
    int failed=0;
    for(unsigned i=0;i<count;++i) failed|=rv_job_result(&out,jobs[i],i+1);
    append(&out,"]}");
    puts(out.data);
    return failed;
}
