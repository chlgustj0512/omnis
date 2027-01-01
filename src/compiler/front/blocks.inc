/* A read-only replay, isolated from fold-file. The original file is staged
   before timing starts. Only independent, verified region calls can observe
   this input. A lost arrival is never passed to the VM as a synthetic value. */
#include "pace_clock.inc"
#include "cooperate.inc"
#include "front/block_timer.inc"

#define OM_BLOCK_USAGE "omnis run-blocks 파일.obc 함수 --read-file 파일 [--arg 값 | --state 초깃값] ... " \
                       "[--expect 파일지문] [--pace-bytes 초당바이트 [--slots 칸수]] [--yield-every 조각수] [--lower-priority] [--trace-progress]"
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
    unsigned count, capacity, lost, late, resets;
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
    HANDLE file=file_open_grant(0,path,FILE_SHARE_READ);
    LARGE_INTEGER length;
    if(!GetFileSizeEx(file,&length)||length.QuadPart<0)
        om_fail("E_FILE_GRANT","입력 파일의 길이를 확인할 수 없습니다.");
    if((uint64_t)length.QuadPart>MEMORY_LIMIT)
        om_fail("E_RESOURCE","주기 재생용 원본이 준비 한도를 넘었습니다.");
    b->size=(size_t)length.QuadPart;
    if(b->size%b->width) om_fail("E_BLOCK_SIZE","마지막 정수의 바이트가 부족합니다.");
    b->count=(unsigned)((b->size+FOLD_CHUNK_BYTES-1)/FOLD_CHUNK_BYTES);
    b->source=om_alloc(b->size);
    for(size_t at=0;at<b->size;) {
        DWORD got=0;
        if(!ReadFile(file,b->source+at,(DWORD)(b->size-at),&got,NULL)||!got)
            om_fail("E_FILE_READ","주기 재생용 원본을 끝까지 읽을 수 없습니다.");
        at+=got;
    }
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
        om_repeated_case=&b->binding;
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
static void block_execute(BlockRun *b) {
    if(b->count>MEMORY_LIMIT/b->stride) om_fail("E_RESOURCE","결과 기록이 준비 한도를 넘었습니다.");
    b->rows=om_alloc(sizeof(*b->rows)*b->count);
    b->output=om_alloc(b->stride*b->count);
    om_region_reserve(&b->plan.space);
    size_t buffers=allocated;
    unsigned capacity=b->capacity<b->count?b->capacity:b->count;
    unsigned *queue=om_alloc((size_t)capacity*sizeof(*queue));
    om_region_input=om_alloc(sizeof(ListStorage)+FOLD_CHUNK_BYTES);
    om_region_input->packed=1;
    om_region_input->capacity=(unsigned)(FOLD_CHUNK_BYTES/b->width);
    /* Include input and FIFO in the execution allowance, even though their
       storage must outlive any collection during literal evaluation. */
    om_region_reserved+=allocated-buffers;
    if(om_policy && om_policy->split && om_region_reserved>om_policy->run_limit)
        om_fail("E_RESOURCE","조각과 보관함의 예약 공간이 실행 메모리 예산을 넘었습니다 (--run-memory).");
    (void)prepare_entry(b->fn,1,b->args,b->literals);
    if(b->state>=0) b->initial=b->args[b->state];
    Value *input=b->args+b->input;
    input->storage=om_region_input;
    size_t before=allocated,cycles=task_run->gc.cycles;
    unsigned head=0,pending=0,next=0,previous=0;
    uint64_t done=0;
    om_cooperation_begin(&b->share);
    om_blocks_active=1;
    BlockClock clock=block_clock(b->rate&&b->count);
    b->origin=clock.origin;
    b->frequency=clock.frequency;
    b->high_resolution=clock.high_resolution;
    if(b->rate) pace_validate(b->count,b->frequency,b->rate);
    while(next<b->count||pending) {
        uint64_t taken=block_time(&clock,pending?0:block_target(b,next));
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
        r->accepted=1;
        r->taken=taken;
        if(b->state>=0 && i!=previous) {
            b->args[b->state]=b->initial;
            ++b->resets;
            r->reset=1;
        }
        previous=i+1;
        input->length=om_region_input->used=b->binding.length=block_items(b,i);
        memcpy(dense_bytes(om_region_input),b->source+(size_t)i*FOLD_CHUNK_BYTES,input->length*b->width);
        begin_execution_budget(0);
        r->start=block_time(&clock,0);
        Value value=run_core_args(b->fn,b->args,b->slots);
        r->returned=block_time(&clock,0);
        r->instructions=task_run->budget.instructions;
        b->instructions+=task_run->budget.instructions;
        unsigned char *out=b->output+(size_t)i*b->stride;
        if(b->list_result) {
            r->items=value.length;
            if(value.length) memcpy(out,dense_bytes(value.storage),value.length*b->out_width);
        } else {
            core_require(value.type==functions[b->fn].result && value.number.word && value.number.d==1);
            memcpy(out,&value.number,sizeof(value.number));
            if(b->state>=0) b->args[b->state]=value;
        }
        done=r->done=block_time(&clock,0);
        if(taken>r->start||r->start>r->returned||r->returned>done)
            om_fail("E_CLOCK","조각 실행 시간이 거꾸로 갔습니다.");
        if(b->rate && done>block_target(b,i+1)) ++b->late;
        if(b->share.every && (next<b->count||pending))
            om_cooperate(&b->share,(uint64_t)om_region_pool.completed,1);
    }
    block_close(&clock);
    om_blocks_active=0;
    om_cooperation_end(&b->share);
    if(allocated!=before || task_run->gc.cycles!=cycles || om_region_running ||
       (unsigned)om_region_pool.completed!=b->count-b->lost)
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
           region,om_region_pool.completed,b->plan.space.output_bytes);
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
        else if(!b.share.every&&!wcscmp(flag,L"--yield-every")) b.share.every=(unsigned)fold_byte_count(utf8(value));
        else if(!b.rate&&!wcscmp(flag,L"--pace-bytes")) b.rate=fold_byte_count(utf8(value));
        else if(!b.capacity&&!wcscmp(flag,L"--slots")) b.capacity=(unsigned)fold_byte_count(utf8(value));
        else if(count<MAX_PARAMS&&!wcscmp(flag,L"--arg")) params[count++]=value;
        else if(count<MAX_PARAMS&&state<0&&!wcscmp(flag,L"--state")) { state=count; params[count++]=value; }
        else block_usage();
    }
    if(!path||(!b.rate&&b.capacity)) block_usage();
    if(!b.capacity) b.capacity=b.rate?2:1;
    const char *hash=om_region_load(argv[2],expected);
    b.fn=find_callable(utf8(argv[3]));
    block_bind(&b,params,count,state);
    block_load(&b,path);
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
