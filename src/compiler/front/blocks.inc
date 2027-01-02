/* A read-only replay, isolated from fold-file. The original file is staged
   before timing starts. Only independent, verified region calls can observe
   this input. A lost arrival is never passed to the VM as a synthetic value. */
#include "pace_clock.inc"
#include "cooperate.inc"
#include "front/block_timer.inc"
#include "worker_team.inc"

#define OM_BLOCK_USAGE "omnis run-blocks 파일.obc 함수 --read-file 파일 [--arg 값 | --state 초깃값] ... " \
                       "[--expect 파일지문] [--workers 작업자수] [--pace-bytes 초당바이트 [--slots 칸수]] [--yield-every 조각수] [--lower-priority] [--trace-progress]"
typedef struct {
    uint64_t taken, start, returned, done;
    unsigned long instructions;
    unsigned items;
    int accepted, reset;
} BlockSample;
typedef struct {
    int fn, input, state, list_result, high_resolution;
    int slots[MAX_PARAMS];
    Value args[MAX_PARAMS], initial;
    Expr *literals[MAX_PARAMS];
    unsigned count, capacity, lost, late, resets, workers;
    int completed;
    size_t size, width, out_width, stride;
    uint64_t frequency, rate, instructions, origin;
    OmCooperation share;
    unsigned char *source,*output;
    BlockSample *rows;
    OmRegionCase binding;
    OmRegionPlan plan;
} BlockRun;

static _Noreturn void block_usage(void) { om_fail("E_ARGUMENT",OM_BLOCK_USAGE); }
static _Noreturn void block_type(void) {
    om_fail("E_BLOCK_TYPE","8·16·32·64비트 정수 목록 하나와 고정 폭 정수 인자를 받는 계산이 필요합니다. "
            "출력은 고정 폭 정수 또는 길이 상한이 확인된 고정 폭 정수 목록이어야 합니다.");
}
static void block_load(BlockRun *b,const wchar_t *path) {
    if(atexit(file_exit_grants)) om_fail("E_FILE_GRANT","입력 종료 처리를 등록할 수 없습니다.");
    FileHandle file=file_open_stable(0,path);
    uint64_t length;
    if(!file_host_size(file,&length))
        om_fail("E_FILE_GRANT","입력 파일의 길이를 확인할 수 없습니다.");
    if(length>MEMORY_LIMIT)
        om_fail("E_RESOURCE","주기 재생용 원본이 준비 한도를 넘었습니다.");
    b->size=(size_t)length;
    if(b->size%b->width) om_fail("E_BLOCK_SIZE","마지막 정수의 바이트가 부족합니다.");
    b->count=(unsigned)((b->size+FOLD_CHUNK_BYTES-1)/FOLD_CHUNK_BYTES);
    b->source=om_alloc(b->size);
    if(b->size>UINT_MAX||file_read_exact(file,b->source,(unsigned)b->size).count!=b->size)
        om_fail("E_FILE_READ","주기 재생용 원본을 끝까지 읽을 수 없습니다.");
    if(file_release_grants()) om_fail("E_FILE_GRANT_CLOSE","입력 파일을 닫을 수 없습니다.");
}

static void block_bind(BlockRun *b,const wchar_t **params,int count,int state) {
    Function *fn=&functions[b->fn];
    Type result=fn->result;
    int n=0;
    b->input=b->state=-1;
    for(int k=0;k<fn->params;++k) {
        Type t=fn->inputs[k]->declared;
        b->slots[k]=k;
        if(types[t].family==F_LIST) {
            Type item=types[t].first;
            if(b->input>=0 || !fixed(item)) block_type();
            int bits=scalar_width(item);
            if(bits!=8&&bits!=16&&bits!=32&&bits!=64) block_type();
            b->input=k;
            b->width=(size_t)bits/8;
            b->args[k].type=t;
        } else {
            if(!fixed(t)) block_type();
            if(n>=count) block_usage();
            if(n==state && t!=result) om_fail("E_BLOCK_STATE","이어 쓸 값의 종류와 반환 종류가 다릅니다.");
            b->literals[k]=entry_data(utf8(params[n]),t);
            if(n==state) b->state=k;
            ++n;
        }
    }
    if(b->input<0) block_type();
    if(n!=count) block_usage();
    om_region_plan(&b->plan,&b->fn,1);
    om_region_require(&b->plan);
    size_t max_items=FOLD_CHUNK_BYTES/b->width;
    b->list_result=types[result].family==F_LIST;
    if(b->list_result) {
        Type item=types[result].first;
        if(!fixed(item)||scalar_width(item)%8 ||
           b->plan.nodes[b->fn].output_input!=b->input+1) block_type();
        b->out_width=om_region_cell_bytes(result);
        b->stride=max_items*b->out_width;
        b->binding=(OmRegionCase){.input=b->input+1,.result=result};
        b->binding.arrays=b->plan.nodes[b->fn].arrays;
        b->plan.space.capacity=(unsigned)max_items;
        b->plan.space.output_bytes=sizeof(Allocation)+sizeof(ListStorage)+b->stride;
    } else {
        if(!fixed(result)) block_type();
        b->stride=sizeof(Number);
    }
}

/* All arriving indexes are immutable. A bounded FIFO holds only indexes,
   so tracing a long test never increases the space available to the device.
   Ties: all arrivals at the take tick precede removal of the oldest item. */
static uint64_t block_target(const BlockRun *b,unsigned i) {
    return b->rate?pace_boundary(i,b->frequency,b->rate):0;
}
static unsigned block_items(const BlockRun *b,unsigned i) {
    size_t remaining=b->size-(size_t)i*FOLD_CHUNK_BYTES;
    return (unsigned)((remaining<FOLD_CHUNK_BYTES?remaining:FOLD_CHUNK_BYTES)/b->width);
}
/* Inputs and outputs of one call never alias another call. The verified
   image, entry literals and clock are immutable until every worker leaves. */
static ListStorage *block_buffer(const BlockRun *b) {
    ListStorage *s=om_alloc(sizeof(*s)+FOLD_CHUNK_BYTES);
    s->packed=1;
    s->capacity=(unsigned)(FOLD_CHUNK_BYTES/b->width);
    return s;
}
static void block_call(const BlockRun *b,unsigned i,BlockClock *clock,Value *args,CoreFrame *deeper) {
    BlockSample *r=b->rows+i;
    Value *input=args+b->input;
    OmRegionPool *pool=task_run->region.pool;
    input->storage=task_run->region.input;
    input->length=input->storage->used=block_items(b,i);
    if(pool->repeat) pool->repeat->length=input->length;
    memcpy(dense_bytes(input->storage),b->source+(size_t)i*FOLD_CHUNK_BYTES,input->length*b->width);
    begin_execution_budget(0);
    r->start=block_time(clock,0);
    CoreMachine machine={.deeper=deeper,.frame_limit=pool->depth};
    Value value=core_invoke(&machine,b->fn,args,b->slots);
    task_run->root=NULL;
    r->returned=block_time(clock,0);
    r->instructions=task_run->budget.instructions;
    unsigned char *out=b->output+(size_t)i*b->stride;
    if(b->list_result) {
        r->items=value.length;
        if(value.length) memcpy(out,dense_bytes(value.storage),value.length*b->out_width);
    } else {
        core_require(value.type==functions[b->fn].result && value.number.word && value.number.d==1);
        memcpy(out,&value.number,sizeof(value.number));
        if(b->state>=0) args[b->state]=value;
    }
    r->done=block_time(clock,0);
    if(r->taken>r->start||r->start>r->returned||r->returned>r->done)
        om_fail("E_CLOCK","조각 실행 시간이 거꾸로 갔습니다.");
    r->accepted=1;
}

typedef struct {
    TaskRuntime run;
    OmRegionPool pool;
    OmRegionCase binding;
    CoreFrame *deeper;
    Value args[MAX_PARAMS];
    unsigned long ticks;
    unsigned index;
    ReviewFailure failure;
    char message[BLOCK_NOTICE_BYTES];
} BlockWorker;
typedef struct {
    const BlockRun *blocks;
    BlockWorker *workers;
    BlockClock *clock;
    _Atomic unsigned stop_at;
} BlockTeam;

/* Increasing indexes per worker make the first failure in input order
   deterministic. A later fault can never cancel an earlier block. */
static void block_worker(void *context,unsigned index) {
    BlockTeam *team=context;
    const BlockRun *b=team->blocks;
    BlockWorker *w=team->workers+index;
    TaskRuntime *host=task_run;
    w->index=index;
    w->run.failure=&w->failure;
    w->failure.message=w->message;
    task_run=&w->run;
    if(setjmp(w->failure.jump)) {
        unsigned stop=team->stop_at;
        while(w->index<stop && !atomic_compare_exchange_weak(&team->stop_at,&stop,w->index)) {}
    } else {
        for(;w->index<team->stop_at;w->index+=b->workers) {
            b->rows[w->index].taken=block_time(team->clock,0);
            block_call(b,w->index,team->clock,w->args,w->deeper);
        }
    }
    w->run.failure=NULL;
    w->run.root=w->run.head=NULL;
    task_run=host;
}
static BlockWorker *block_reserve_workers(const BlockRun *b) {
    size_t before=allocated;
    BlockWorker *group=om_alloc(sizeof(*group)*b->workers);
    const OmRegionSpace *space=&b->plan.space;
    for(unsigned k=0;k<b->workers;++k) {
        BlockWorker *w=group+k;
        w->pool.frames=om_alloc(sizeof(CoreFrame)*(size_t)space->depth);
        if(space->depth>1) w->deeper=om_alloc(sizeof(CoreFrame)*(size_t)(space->depth-1));
        om_region_prepare(&w->run,&w->pool,space);
        w->run.region.input=block_buffer(b);
        if(b->list_result) {
            w->binding=b->binding;
            w->pool.repeat=&w->binding;
        }
    }
    om_region_reserved=allocated-before;
    return group;
}
static void block_parallel(BlockRun *b,BlockWorker *group,BlockClock *clock) {
    BlockTeam team={.blocks=b,.workers=group,.clock=clock,.stop_at=b->count};
    for(unsigned k=0;k<b->workers;++k) {
        BlockWorker *w=group+k;
        w->run.budget=(ExecutionBudget){.ticks=&w->ticks,.origin=task_run->budget.origin};
        w->run.site=task_run->site;
        w->run.gc=task_run->gc;
        w->run.region.blocks=1;
        memcpy(w->args,b->args,sizeof(w->args));
    }
    if(!om_workers(b->workers,block_worker,&team,NULL))
        om_fail("E_INTERNAL","작업자 종료 확인 또는 핸들 해제에 실패했습니다.");
    if(team.stop_at<b->count) {
        BlockWorker *w=group+team.stop_at%b->workers;
        task_run->site=w->run.site;
        om_fail(w->failure.code,"%s",w->message);
    }
    for(unsigned k=0;k<b->workers;++k) {
        BlockWorker *w=group+k;
        core_require(!w->run.region.running && w->run.gc.cycles==task_run->gc.cycles);
        b->completed+=w->pool.completed;
    }
    for(unsigned i=0;i<b->count;++i) {
        core_require(b->rows[i].accepted);
        b->instructions+=b->rows[i].instructions;
    }
}

static void block_serial(BlockRun *b,BlockClock *clock,unsigned *queue,unsigned capacity) {
    unsigned head=0,pending=0,next=0,previous=0;
    uint64_t done=0;
    while(next<b->count||pending) {
        uint64_t taken=block_time(clock,pending?0:block_target(b,next));
        if(taken<done) om_fail("E_CLOCK","조각 인수 시간이 거꾸로 갔습니다.");
        while(next<b->count && block_target(b,next)<=taken) {
            if(pending<capacity) {
                queue[(head+pending)%capacity]=next;
                ++pending;
            } else ++b->lost;
            ++next;
            if(!b->rate) break; /* In offline mode, only request the next input on demand. */
        }
        core_require(pending);
        unsigned i=queue[head];
        head=(head+1)%capacity;
        --pending;
        BlockSample *r=b->rows+i;
        r->taken=taken;
        if(b->state>=0 && i!=previous) {
            b->args[b->state]=b->initial;
            ++b->resets;
            r->reset=1;
        }
        previous=i+1;
        block_call(b,i,clock,b->args,main_deeper);
        b->instructions+=r->instructions;
        done=r->done;
        if(b->rate && done>block_target(b,i+1)) ++b->late;
        if(b->share.every && (next<b->count||pending))
            om_cooperate(&b->share,(uint64_t)om_region_pool.completed,1);
    }
    b->completed=om_region_pool.completed;
}

static void block_execute(BlockRun *b) {
    if(b->count>MEMORY_LIMIT/b->stride) om_fail("E_RESOURCE","결과 기록이 준비 한도를 넘었습니다.");
    b->rows=om_alloc(sizeof(*b->rows)*b->count);
    b->output=om_alloc(b->stride*b->count);
    unsigned capacity=b->capacity<b->count?b->capacity:b->count;
    unsigned *queue=NULL;
    BlockWorker *group=NULL;
    if(b->workers>1) group=block_reserve_workers(b);
    else {
        om_region_reserve(&b->plan.space);
        if(b->list_result) om_region_pool.repeat=&b->binding;
        size_t buffers=allocated;
        queue=om_alloc((size_t)capacity*sizeof(*queue));
        task_run->region.input=block_buffer(b);
        om_region_reserved+=allocated-buffers;
    }
    /* All working storage belongs to the run, including every worker's
       private frames, arguments, input, result, arrays and failure record. */
    if(om_policy && om_policy->split && om_region_reserved>om_policy->run_limit)
        om_fail("E_RESOURCE","조각과 보관함의 예약 공간이 실행 메모리 예산을 넘었습니다 (--run-memory).");
    (void)prepare_entry(b->fn,1,b->args,b->literals);
    if(b->state>=0) b->initial=b->args[b->state];
    size_t before=allocated,cycles=task_run->gc.cycles;
    om_cooperation_begin(&b->share);
    task_run->region.blocks=1;
    BlockClock clock=block_clock(b->rate&&b->count);
    b->origin=clock.origin;
    b->frequency=clock.frequency;
    b->high_resolution=clock.high_resolution;
    if(b->rate) pace_validate(b->count,b->frequency,b->rate);
    if(group) block_parallel(b,group,&clock);
    else block_serial(b,&clock,queue,capacity);
    block_close(&clock);
    task_run->region.blocks=0;
    om_cooperation_end(&b->share);
    if(allocated!=before || task_run->gc.cycles!=cycles || task_run->region.running ||
       (unsigned)b->completed!=b->count-b->lost)
        om_fail("E_REGION_GUARD","주기 입력 도중 확보한 공간 또는 보호된 호출 수가 다릅니다.");
}

static void block_emit(const BlockRun *b,const char *hash,const char *input_hash,const char *region) {
    Type result=functions[b->fn].result;
    printf("{\"format\":\"omnis-blocks/1\",\"imageSha256\":\"%s\",\"inputSha256\":\"%s\","
           "\"fileBytes\":%zu,\"blockBytes\":%u,\"ticksPerSecond\":%llu,\"bytesPerSecond\":%llu,"
           "\"slots\":%u,\"highResolution\":%s,\"blocks\":%u,\"processed\":%u,"
           "\"lost\":%u,\"late\":%u,\"complete\":%s,\"stateful\":%s,\"stateResets\":%u,"
           "\"instructions\":%llu,\"collections\":%zu,\"inputBits\":%d,\"outputBits\":%d,"
           "\"listResult\":%s,\"region\":%s,\"guardedCalls\":%d,\"outputBytes\":%zu},\"samples\":[",
           hash,input_hash,b->size,(unsigned)FOLD_CHUNK_BYTES,b->frequency,b->rate,
           b->rate?b->capacity:0,b->high_resolution?"true":"false",b->count,b->count-b->lost,
           b->lost,b->late,b->lost?"false":"true",b->state>=0?"true":"false",b->resets,
           b->instructions,task_run->gc.cycles,scalar_key(types[b->args[b->input].type].first),
           scalar_key(b->list_result?types[result].first:result),b->list_result?"true":"false",
           region,b->completed,b->plan.space.output_bytes);
    for(unsigned i=0;i<b->count;++i) {
        const BlockSample *r=b->rows+i;
        printf("%s{\"index\":%u,\"items\":%u",i?",":"",i,block_items(b,i));
        if(b->rate) printf(",\"release\":%llu,\"deadline\":%llu",block_target(b,i),block_target(b,i+1));
        if(!r->accepted) { fputs(",\"lost\":true}",stdout); continue; }
        printf(",\"lost\":false,\"taken\":%llu,\"start\":%llu,\"returned\":%llu,\"done\":%llu,"
               "\"instructions\":%lu,\"reset\":%s",r->taken,r->start,r->returned,r->done,
               r->instructions,r->reset?"true":"false");
        const unsigned char *data=b->output+(size_t)i*b->stride;
        if(b->list_result) {
            static const char hex[]="0123456789abcdef";
            fputs(",\"hexLE\":\"",stdout);
            for(size_t k=0;k<r->items*b->out_width;++k) {
                putchar(hex[data[k]>>4]); putchar(hex[data[k]&15]);
            }
            putchar('"');
        } else {
            Number n;
            memcpy(&n,data,sizeof n);
            printf(",\"value\":\"%s%llu\"",n.sign<0?"-":"",n.n);
        }
        putchar('}');
    }
    putchar(']');
    om_cooperation_emit(&b->share);
    if(b->share.trace) printf(",\"progress\":{\"originTicks\":\"%llu\"}",b->origin);
    if(b->workers) printf(",\"workers\":%u",b->workers);
    if(puts("}")==EOF || ferror(stdout) || fflush(stdout))
        om_fail("E_IO","주기 입력 결과를 출력하지 못했습니다.");
}

static int om_run_blocks(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    atexit(cleanup);
    if(argc<6||!argv[3][0]||!wcsncmp(argv[3],L"--",2)) block_usage();
    const wchar_t *path=NULL,*expected=NULL,*params[MAX_PARAMS]={0};
    int count=0,state=-1;
    BlockRun b={0};
    for(int k=4;k<argc;) {
        const wchar_t *flag=argv[k++];
        if(!b.share.lower&&!wcscmp(flag,L"--lower-priority")) { b.share.lower=1; continue; }
        if(!b.share.trace&&!wcscmp(flag,L"--trace-progress")) { b.share.trace=1; continue; }
        if(k>=argc || !*argv[k]) block_usage();
        const wchar_t *value=argv[k++];
        if(!path&&!wcscmp(flag,L"--read-file")) path=value;
        else if(!expected&&!wcscmp(flag,L"--expect")) expected=value;
        else if(!b.workers&&!wcscmp(flag,L"--workers")) b.workers=worker_count(value);
        else if(!b.share.every&&!wcscmp(flag,L"--yield-every")) b.share.every=(unsigned)fold_byte_count(utf8(value));
        else if(!b.rate&&!wcscmp(flag,L"--pace-bytes")) b.rate=fold_byte_count(utf8(value));
        else if(!b.capacity&&!wcscmp(flag,L"--slots")) b.capacity=(unsigned)fold_byte_count(utf8(value));
        else if(count<MAX_PARAMS&&!wcscmp(flag,L"--arg")) params[count++]=value;
        else if(count<MAX_PARAMS&&state<0&&!wcscmp(flag,L"--state")) { state=count; params[count++]=value; }
        else block_usage();
    }
    if(!path||(!b.rate&&b.capacity)) block_usage();
    if(b.workers>1 && (state>=0 || b.rate || b.share.every || b.share.lower))
        om_fail("E_ARGUMENT","--workers 병렬 실행은 독립 조각 전용입니다. --state, --pace-bytes, --yield-every, --lower-priority와 함께 쓸 수 없습니다.");
    if(!b.capacity) b.capacity=b.rate?2:1;
    const char *hash=om_region_load(argv[2],expected);
    b.fn=find_callable(utf8(argv[3]));
    block_bind(&b,params,count,state);
    block_load(&b,path);
    if(b.workers>b.count) b.workers=b.count?b.count:1;
    if(b.count) om_region_size_arrays(&b.plan.space,b.binding.arrays,block_items(&b,0));
    const char *input_hash=revision_hash((const char *)b.source,b.size);
    Buffer region={0};
    om_region_summary(&region,&b.plan);
    append(&region,",\"entry\":");
    json_string(&region,functions[b.fn].name);
    block_execute(&b);
    block_emit(&b,hash,input_hash,region.data);
    return b.lost?1:0;
}
