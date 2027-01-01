#define IMAGE_RUNS_USAGE "omnis run-images --slice-instructions 명령수 [--workers 작업자수] --image 파일.obc 함수 [--arg 값 | --read-file 파일]... [--channel-bytes 수] [--chunk-bytes 수] [--image-memory 크기] [--limit 명령수] [--image 파일.obc 함수 ...] (--workers 사용 시 모든 프로그램에 --image-memory 필요)"

/* The host schedules verified programs in input order. The two targets
   own their states, instruction units and result decoders. */
enum { RUN_IMAGES_MAX=16 };
typedef struct {
    const char *path,*digest;
    unsigned turns,last;
} RunSlot;

/* Check the complete bytes before either runtime reuses immutable work.
   Each target must also check the settings relevant to its proof. */
static int same_obc_input(const ObcInput *saved,const ObcInput *input) {
    return saved->data && input->bytes==saved->bytes && equal(input->path,saved->path) &&
           !memcmp(input->data,saved->data,input->bytes);
}

/* One checked input owns all its declarations, bodies and type columns.
   The scratch document is reused on every load. Keep the prefix verified
   before any entry literals can intern types, and no run-time authorities. */
typedef struct {
    ObcInput input;
    VerifiedProgram program;
    Node *records_root;
    ImportLock *lock;
    unsigned long initial_steps;
    unsigned proof_work;
} ObcSnapshot;

static VerifiedProgram freeze_program(VerifiedProgram p) {
    p.info=save_column(p.info,p.types,sizeof(*p.info));
    p.properties=save_column(p.properties,p.types,sizeof(*p.properties));
    p.names=save_column(p.names,p.types,sizeof(*p.names));
    return p;
}
static ObcSnapshot retain_obc(ObcInput input) {
    return (ObcSnapshot){.input=input,.program=freeze_program(current_program()),
                         .records_root=roots,.lock=active_lock,
                         .initial_steps=*task_run->budget.ticks,.proof_work=obc_proof_work};
}
/* Only the host selects the next input. The checker may extend its private
   scratch columns but must never write through a previously admitted image. */
static void restore_obc(const ObcSnapshot *source) {
    const VerifiedProgram *p=&source->program;
    core_require(p->info!=NULL);
    type_count=p->types;
    memcpy(types,p->info,(size_t)type_count*sizeof(*types));
    memcpy(traits,p->properties,(size_t)type_count*sizeof(*traits));
    memcpy(record_decls,p->names,(size_t)type_count*sizeof(*record_decls));
    functions=p->decls; function_count=p->functions;
    roots=source->records_root; active_lock=source->lock;
    multiple_app_files=p->multiple;
    core_records=p->records; core_functions=p->code;
    loaded_obc=portable_core=1;
    /* Entry-specific verification continues from the same proof budget as
       a fresh load, even after an unrelated document was selected. */
    obc_proof_work=source->proof_work;
    begin_obc_execution(source->initial_steps);
}

static unsigned run_count(const wchar_t *s,unsigned maximum) {
    unsigned n=0;
    for(;*s;++s) {
        if(*s<L'0'||*s>L'9'||n>(maximum-(unsigned)(*s-L'0'))/10)
            return maximum+1;
        n=10*n+(unsigned)(*s-L'0');
    }
    return n;
}
static unsigned run_quantity(const wchar_t *s,unsigned maximum) {
    unsigned n=run_count(s,maximum);
    if(n>maximum) om_fail("E_ARGUMENT","명령 수는 1부터 %u까지의 정수입니다.",maximum);
    if(!n) om_fail("E_ARGUMENT","명령 수는 1 이상이어야 합니다.");
    return n;
}

static unsigned run_schedule(RunSlot **jobs,unsigned count,unsigned slice,
                             int (*advance)(RunSlot *,unsigned),const _Atomic int *stop) {
    RunSlot *ready[RUN_IMAGES_MAX];
    memcpy(ready,jobs,count*sizeof(*jobs));
    unsigned turns=0,pending=count;
    while(pending) {
        unsigned next=0;
        for(unsigned i=0;i<pending;++i) {
            /* Finish any in-flight turn. A cancelled assignment must not
               change counters or interrupt a file operation or collection. */
            if(stop&&atomic_load_explicit(stop,memory_order_relaxed)) return 0;
            RunSlot *job=ready[i];
            ++job->turns;
            job->last=++turns;
            if(!advance(job,slice)) ready[next++]=job;
        }
        pending=next;
    }
    return turns;
}

static int run_report(RunSlot **jobs,unsigned count,unsigned slice,unsigned turns,
                      const char *format,int (*result)(Buffer *,const RunSlot *,unsigned)) {
    Buffer out={0};
    append(&out,"{\"format\":"); json_string(&out,format);
    append(&out,",\"sliceInstructions\":"); integer_text(&out,(int)slice);
    append(&out,",\"turns\":"); integer_text(&out,(int)turns);
    append(&out,",\"images\":[");
    int failed=0;
    for(unsigned i=0;i<count;++i) failed|=result(&out,jobs[i],i+1);
    append(&out,"]}");
    puts(out.data);
    if(ferror(stdout)||fflush(stdout)) om_fail("E_IO","실행 결과를 출력하지 못했습니다.");
    return failed;
}
