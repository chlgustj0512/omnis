/* Each synchronous callback is an ordinary bounded computation. Only progress
   through one open, write-excluded disk file can trigger another update. */
enum { FOLD_CHUNK_BYTES=512 };
#if defined(OMNIS_FOLD_BUDGET) && defined(OMNIS_GENERATOR_EXPORT)
#define OMNIS_FOLD_PACE
#include "front/fold_pace.inc"
#endif

static void fold_require_pure(const int *entries,int entry_count) {
    unsigned char *seen=om_alloc((size_t)function_count);
    int *queue=om_alloc((size_t)function_count*sizeof(*queue));
    int count=0;
    for(int k=0;k<entry_count;++k) if(!seen[entries[k]]) {
        seen[entries[k]]=1; queue[count++]=entries[k];
    }
    for(int n=0;n<count;++n) {
        CoreFunction *f=&core_functions[queue[n]];
        for(int pc=0;pc<f->count;++pc) {
            CoreInst *i=&f->code[pc];
            if(i->op==IR_CALL&&!seen[i->a]) { seen[i->a]=1; queue[count++]=i->a; }
            if(core_features[i->op]!=IRF_BASE&&i->op!=IR_CHUNK_LENGTH&&i->op!=IR_CHUNK_AT&&
               i->op!=IR_FILE_CODE&&i->op!=IR_FILE_OS_CODE)
                om_fail("E_FOLD_EFFECT","누적 함수는 전달받은 값과 조각만 처리할 수 있습니다.");
        }
    }
}

/* Each callback gets fresh computation counters. The job's memory budget,
   carried state and file ownership continue across callback boundaries. */
static Value fold_call_slots(int entry,const Value *values,const int *slots) {
    begin_execution_budget(0);
    return run_core_args(entry,values,slots);
}
static Value fold_call(int entry,const Value *values) {
    static const int slots[]={0,1};
    return fold_call_slots(entry,values,slots);
}

typedef enum { FOLD_BEGIN, FOLD_START, FOLD_READ, FOLD_STEP, FOLD_FINISH } FoldPhase;
static void fold_begin(void) {
#ifdef OMNIS_FOLD_BUDGET
    om_memory_begin(); /* One execution budget, even for multiple inputs. */
#endif
    gc_begin();
}
#ifdef OMNIS_FOLD_BUDGET
static void fold_chunk_time(uint64_t chunks,uint64_t ticks) {
    if(chunks==1||ticks>fold_usage.worst) {
        fold_usage.worst=ticks; fold_usage.worst_chunk=chunks;
    }
}
#endif
static void fold_collect_result(Value result) {
#ifdef OMNIS_FOLD_BUDGET
    if(!core_limited_run()) return;
    uint64_t before=fold_usage.collection;
    collect_returned(result);
    if(!fold_usage.enabled) return;
    /* Input roots are gone. Charge just this collection to the last
       callback, excluding I/O and teardown. A row fold may fail in start. */
    uint64_t tail=fold_usage.collection-before;
    if(fold_usage.last_phase==FOLD_START) fold_usage.start+=tail;
    else if(fold_usage.last_phase==FOLD_FINISH) fold_usage.finish+=tail;
    else if(fold_usage.last_phase==FOLD_STEP) {
        fold_usage.step+=tail;
        fold_chunk_time(fold_usage.last_chunk,fold_usage.last_chunk_ticks+tail);
    }
#else
    (void)result;
#endif
}
/* The previous callback's frames are dead, but the next entry must allocate
   its first frame before the interpreter reaches a collection point. Only
   call here with the carried value rooted and no unrooted chunk or result. */
static void fold_entry_buffers(int entry,DWORD chunk,int buffers) {
#ifdef OMNIS_FOLD_BUDGET
    if(!core_limited_run()) return;
    /* A failure before the first instruction belongs to this entry, not
       to the last statement executed by the preceding callback. */
    location(functions[entry].node);
    size_t bytes=core_frame_bytes(&core_functions[entry],NULL);
    if(chunk) bytes+=(sizeof(Allocation)+chunk)*(size_t)buffers;
    if(bytes>available_bytes()) gc_room(bytes);
#else
    (void)entry; (void)chunk; (void)buffers;
#endif
}
static void fold_entry_room(int entry,DWORD chunk) {
    fold_entry_buffers(entry,chunk,1);
}
#ifdef OMNIS_FOLD_BUDGET
static void fold_observe(FoldPhase phase,uint64_t chunks) {
    if(!fold_usage.enabled) return;
    if(phase==FOLD_BEGIN) {
        fold_usage.begin=fold_clock();
        fold_usage.prior_collection=fold_usage.collection;
        return;
    }
    uint64_t ticks=fold_elapsed(fold_usage.begin);
    if(phase==FOLD_READ) {
        /* Pre-entry collection belongs to the callback, not file I/O. */
        uint64_t preparation=fold_usage.collection-fold_usage.prior_collection;
        if(preparation>ticks) om_fail("E_CLOCK","조각 준비 시간이 전체 시간을 넘었습니다.");
        ticks-=preparation;
        fold_usage.read+=ticks;
        fold_usage.last_read=ticks;
        return;
    }
    fold_usage.last_phase=phase;
    if(phase==FOLD_STEP) {
        if(ticks<fold_usage.last_read) om_fail("E_CLOCK","조각 실행 시간이 거꾸로 갔습니다.");
        fold_usage.step+=ticks-fold_usage.last_read;
        fold_usage.last_chunk=chunks;
        fold_usage.last_chunk_ticks=ticks;
        fold_chunk_time(chunks,ticks);
    } else if(phase==FOLD_START) fold_usage.start=ticks;
    else fold_usage.finish=ticks;
    if(UINT64_MAX-fold_usage.instructions<task_run->budget.instructions)
        om_fail("E_RESOURCE","누적 명령 수가 측정 범위를 넘었습니다.");
    fold_usage.instructions+=task_run->budget.instructions;
    gc_peak();
}
static void fold_usage_emit(int completed) {
    printf(",\"usage\":{\"ticksPerSecond\":%llu,\"startTicks\":%llu,\"readTicks\":%llu,"
           "\"stepTicks\":%llu,\"finishTicks\":",fold_usage.frequency,fold_usage.start,
           fold_usage.read,fold_usage.step);
    if(completed) printf("%llu",fold_usage.finish); else fputs("null",stdout);
    printf(",\"maxChunkTicks\":%llu,\"maxChunk\":",fold_usage.worst);
    if(fold_usage.worst_chunk) printf("%llu",fold_usage.worst_chunk); else fputs("null",stdout);
    printf(",\"collections\":%zu,\"collectionTicks\":%llu,\"maxCollectionTicks\":%llu,"
           "\"gcPeakBytes\":%zu,\"reclaimedBytes\":%zu,\"instructions\":",
           task_run->gc.cycles,fold_usage.collection,fold_usage.longest_collection,
           task_run->gc.peak,task_run->gc.reclaimed);
    if(loaded_obc) printf("%llu",fold_usage.instructions); else fputs("null",stdout);
#ifdef OM_VALUE_INPUTS
    if(om_inputs_active) printf(",\"unboxedInputs\":%llu",om_inputs_count);
#endif
    if(fold_usage.growth_limit) printf(",\"gcGrowthBytes\":%zu",fold_usage.growth_limit);
    putchar('}');
}
#else
static void fold_observe(FoldPhase phase,uint64_t chunks) { (void)phase; (void)chunks; }
#endif

static void fold_file_signature(const int *entries) {
    Function *step=&functions[entries[1]],*end=&functions[entries[2]];
    Type state=functions[entries[0]].result;
    if(step->params!=2||end->params!=1||step->inputs[0]->declared!=state||end->inputs[0]->declared!=state||
       types[step->inputs[1]->declared].family!=F_FILE_CHUNK||types[step->result].family!=F_RESULT||
       types[step->result].first!=state||types[end->result].family!=F_RESULT||types[end->result].second!=types[step->result].second)
        om_fail("E_FOLD_TYPE","시작(입력…) → 상태, 누적(상태,파일.바이트조각) → 결과<상태,오류>, 완료(상태) → 결과<값,오류>가 필요합니다.");
}

/* Byte and row folds have the same user inputs. In row folds only, the
   driver owns slot zero and supplies the header after opening the file. */
typedef struct {
    int require_ok,count,positions[MAX_PARAMS],slots[MAX_PARAMS];
    Expr *literals[MAX_PARAMS];
} FoldInputs;

static int fold_option(FoldInputs *in,char **argv,int argc,int *at) {
    if(equal(argv[*at],"--require-ok")&&!in->require_ok) in->require_ok=1;
    else if(equal(argv[*at],"--arg")&&*at+1<argc&&in->count<MAX_PARAMS)
        in->positions[in->count++]=++*at;
    else return 0;
    return 1;
}
static void fold_literals(FoldInputs *in,char **argv,int entry,int first) {
    for(int j=first;j<in->count;++j) {
        in->slots[j]=j;
        in->literals[j]=entry_data(argv[in->positions[j]],functions[entry].inputs[j]->declared);
    }
}
static int fold_file_entry(const char *name,int count) {
    if(!count) return find_entry(name);
    /* Like run, retain the image debit and charge input evaluation to
       the start call. Source checking has its own allowance. */
    if(!loaded_obc) begin_execution_budget(0);
    int entry=find_callable(name);
    if(functions[entry].params!=count) {
        location(functions[entry].node);
        om_fail("E_ENTRY","시작 함수의 입력 수와 지정한 인자 수가 다릅니다.");
    }
    return entry;
}
static Value fold_initial_state(int entry,FoldInputs *in) {
    if(!in->count) {
        fold_begin();
        fold_observe(FOLD_BEGIN,0);
        return fold_call(entry,NULL);
    }
    Value values[MAX_PARAMS]={0};
    fold_observe(FOLD_BEGIN,0);
    prepare_entry(entry,1,values,in->literals);
    GcRoot pending;
    gc_push(&pending,values,in->count);
    fold_entry_room(entry,0);
    Value state=run_core_args(entry,values,in->slots);
    gc_pop(&pending);
    return state;
}

static int fold_file(char **argv,const wchar_t *path,FoldInputs *inputs) {
    int package=0;
    tool_document_location(argv[2]);
    size_t size; char *program=read_file_bytes(argv[2],ONS_LIMIT,&size);
    if(obc_input(argv[2],program,size)) load_obc(program,size);
    else { check_text_document(source_text(program,size),&package); compile_core(-1); }
    int entries[]={fold_file_entry(argv[3],inputs->count),find_callable(argv[4]),find_callable(argv[5])};
    Function *step=&functions[entries[1]],*end=&functions[entries[2]];
    fold_file_signature(entries);
    fold_require_pure(entries,3);
    fold_literals(inputs,argv,entries[0],0);
#ifdef OM_VALUE_INPUTS
    if(fold_usage.unbox) {
        if(!loaded_obc) om_fail("E_ARGUMENT","--unbox-inputs에는 검증할 실행 명령 파일(.obc)이 필요합니다.");
        om_input_prepare();
    }
#endif
    /* Normal file grants permit writers. This operation needs a single stable
       byte sequence and therefore acquires its own read-only share. */
    if(atexit(file_exit_grants)) om_fail("E_FILE_GRANT","파일 종료 처리를 준비할 수 없습니다.");
    HANDLE file=file_open_grant(0,path,FILE_SHARE_READ);
    LARGE_INTEGER length;
    if(!GetFileSizeEx(file,&length)||length.QuadPart<0)
        om_fail("E_FILE_GRANT","누적 입력에는 크기가 있는 일반 파일을 지정하세요.");
    uint64_t total=(uint64_t)length.QuadPart,offset=0,chunks=0;
#ifdef OMNIS_FOLD_PACE
    fold_progress_prepare(total);
    pace_prepare(file,total);
#endif
    Value args[2]={0},answer={0};
    args[0]=fold_initial_state(entries[0],inputs);
    GcRoot keep;
    gc_push(&keep,args,2);
    fold_observe(FOLD_START,0);
#ifdef OMNIS_FOLD_PACE
    om_cooperation_begin(&fold_share);
    if(fold_share.trace) fold_progress.origin=fold_clock();
    pace_start();
#endif
    while(offset<total) {
#ifdef OMNIS_FOLD_PACE
        if(pace) pace_take(chunks);
#endif
        fold_observe(FOLD_BEGIN,chunks);
        DWORD wanted=(DWORD)(total-offset<FOLD_CHUNK_BYTES?total-offset:FOLD_CHUNK_BYTES);
        fold_entry_room(entries[1],wanted);
        char *data=om_alloc(wanted);
        DWORD used=0;
#ifdef OMNIS_FOLD_PACE
        if(pace) {
            pace_copy(chunks,data,wanted);
            used=wanted;
        }
#endif
        while(used<wanted) {
            DWORD got=0;
            if(!ReadFile(file,data+used,wanted-used,&got,NULL))
                om_fail("E_FILE_READ","누적 입력을 읽지 못했습니다 (Win32 %lu).",GetLastError());
            if(!got) om_fail("E_FILE_READ","검사한 파일 크기보다 먼저 끝에 도달했습니다.");
            used+=got;
        }
        args[1]=(Value){.type=step->inputs[1]->declared,.text=data,.length=wanted};
        fold_observe(FOLD_READ,chunks);
        answer=fold_call(entries[1],args);
        offset+=wanted; ++chunks;
        fold_observe(FOLD_STEP,chunks);
#ifdef OMNIS_FOLD_PACE
        if(pace) pace_done(chunks-1);
#endif
        if(answer.tag==V_ERR) {
            answer.type=end->result; /* The error payload has the identical type. */
            break;
        }
        core_require(answer.tag==V_OK);
        args[0]=unwrap(answer);
        args[1]=(Value){0};
#ifdef OMNIS_FOLD_PACE
        if(fold_share.trace)
            fold_progress.commits[fold_progress.count++]=fold_elapsed(fold_progress.origin);
        if(offset<total && fold_share.every) om_cooperate(&fold_share,chunks,fold_usage.enabled);
#endif
    }
#ifdef OMNIS_FOLD_PACE
    if(fold_share.trace) fold_progress.elapsed=fold_elapsed(fold_progress.origin);
    om_cooperation_end(&fold_share);
    if(!pace_release()) om_fail("E_PACE_CLOSE","주기 입력 작업을 정리하지 못했습니다.");
#endif
    int completed=answer.tag!=V_ERR;
    if(completed) {
        fold_observe(FOLD_BEGIN,chunks);
        fold_entry_room(entries[2],0);
        answer=fold_call(entries[2],args);
        fold_observe(FOLD_FINISH,chunks);
    }
    gc_pop(&keep);
    fold_collect_result(answer);
    DWORD error=file_release_grants();
    if(error) om_fail("E_FILE_GRANT_CLOSE","누적 입력을 닫지 못했습니다 (Win32 %lu).",error);
    Buffer out={0},scalar={0};
    result_tree_node(&out,&scalar,answer,package,0);
    /* Preserve the original format and single write in the bootstrap. */
#define FOLD_REPORT "{\"format\":\"omnis-fold-file/1\",\"phase\":\"%s\",\"bytesRead\":%llu,\"chunks\":%llu,\"root\":%s"
#ifdef OMNIS_FOLD_BUDGET
    if(fold_usage.enabled) {
        printf(FOLD_REPORT,completed?"finish":"step",(unsigned long long)offset,(unsigned long long)chunks,out.data);
        fold_usage_emit(completed);
#ifdef OMNIS_FOLD_PACE
        pace_emit(chunks);
        fold_progress_emit();
#endif
        puts("}");
    } else
#endif
    {
        printf(FOLD_REPORT "}\n",completed?"finish":"step",(unsigned long long)offset,(unsigned long long)chunks,out.data);
    }
#undef FOLD_REPORT
    return inputs->require_ok&&answer.tag==V_ERR;
}
