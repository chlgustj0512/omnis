/* One OBC program owns its actors, channels, file authorities and heap.
   Verify every entry before opening inputs, then grant all before dispatch. */
#include "run_slots.inc"

typedef struct {
    RunSlot slot;
    VerifiedProgram program;
    const char *entry;
    int fn,argc;
    Expr *literals[MAX_PARAMS];
    struct { const wchar_t *path; Value input; } *grants;
    FileRelease release;
    CoreMachine machine;
    TaskRuntime tasks;
    int scheduled;
    unsigned limit;
    union { CallStorage storage; TaskCursor cursor; };
    Buffer value;
    ReviewFailure failure;
} ImageRun;

/* All programs remain reachable at exit, even if a fatal allocation
   failure interrupts a turn. Only the host may free preparation data. */
typedef struct {
    ImageRun *rows[RUN_IMAGES_MAX];
    unsigned count;
} ImageHeaps;
static ImageHeaps *exit_heaps;
static void release_image_heaps(void) {
    ImageHeaps *set=exit_heaps;
    if(!set) return;
    exit_heaps=NULL;
    for(unsigned i=0;i<set->count;++i) {
        ImageRun *r=set->rows[i];
        FileTable *files=r->tasks.io.files;
        if(files) {
            FileRelease errors=file_release_all(files);
            /* No result will be published. Include earlier close errors,
               even for a completed image. Only live grants and leases
               were closed above. Quarantined handles are never retried. */
            errors.lease=files->first_close_error;
            if(r->release.grant) errors.grant=r->release.grant;
            file_report_release(errors);
        }
        release_list(&r->tasks.memory.head,NULL);
    }
}
/* OBC feature levels overlap: a channel can raise the level of an image
   which also reads files. Check both the types and every verified opcode.
   New effect classes must opt in before running inside the shared host. */
typedef enum { IMAGE_NO_GRANT, IMAGE_NEEDS_GRANT, IMAGE_UNSUPPORTED } ImageEffects;
static ImageEffects image_effects(const VerifiedProgram *p) {
    ImageEffects effects=IMAGE_NO_GRANT;
    for(Type t=FIRST_COMPOUND;t<p->types;++t)
        if(file_family(p->info[t].family)||p->info[t].family==F_FILE_CHUNK) effects=IMAGE_NEEDS_GRANT;
    for(int j=0;j<p->functions;++j)
        for(int pc=0;pc<p->code[j].count;++pc)
            switch(core_features[p->code[j].code[pc].op]) {
                case IRF_BASE: case IRF_TASK: case IRF_SCOPE: case IRF_CLEANUP: case IRF_CHANNEL: break;
                case IRF_FILE: case IRF_HANDOFF: case IRF_CHUNK:
                    effects=IMAGE_NEEDS_GRANT;
                    break;
                default: return IMAGE_UNSUPPORTED;
            }
    return effects;
}
/* Slot liveness is a property of the checked code. Prepare it once if
   a reader requests chunk accounting. All workers start after admission. */
typedef struct {
    ObcSnapshot saved;
    ImageEffects effects;
    int chunk_plan;
} ImageSource;
static ImageSource *read_image(ImageRun *r,const ImageHeaps *set,ImageSource *sources,int keep_bytes) {
    Allocation *mark=allocations;
    size_t before=allocated;
    ObcInput input=read_obc_input(r->slot.path);
    for(unsigned k=0;k<set->count;++k) {
        const ImageRun *other=set->rows[k];
        ImageSource *source=&sources[k];
        if(r->tasks.io.channel_budget!=other->tasks.io.channel_budget||
           !same_obc_input(&source->saved.input,&input)) continue;
        release_since(mark,before);
        begin_obc_execution(source->saved.initial_steps);
        r->slot.digest=other->slot.digest;
        return source;
    }
    Allocation *end=allocations;
    size_t after=allocated;
    reset_image_input();
    load_obc_for(input.data,input.bytes,&r->tasks.io);
    r->slot.digest=revision_hash(input.data,input.bytes);
    if(!keep_bytes) {
        discard_between(mark,before,end,after);
        input=(ObcInput){0};
    }
    ImageSource *source=sources+set->count;
    source->saved=retain_obc(input);
    source->effects=image_effects(&source->saved.program);
    return source;
}
static void admit_image(ImageRun *r,const wchar_t **args,const ImageHeaps *set,ImageSource *sources,int keep_bytes) {
    tool_document_location(r->slot.path);
    ImageSource *source=read_image(r,set,sources,keep_bytes);
    tool_document_location(r->slot.path);
    if(source->effects==IMAGE_UNSUPPORTED || (source->effects==IMAGE_NEEDS_GRANT && !r->grants))
        om_fail("E_BATCH_EFFECT","파일 관련 기능이 있는 프로그램에는 해당 입력의 --read-file 권한이 필요합니다.");
    if(r->tasks.io.chunks.enabled&&!r->grants)
        om_fail("E_ARGUMENT","조각 보관 예산에는 파일 입력이 필요합니다.");
    /* Reuse the ordinary data parser, including its diagnostics. Only
       the host can append types while it owns this temporary builder. */
    EntryTypes entry={.program=source->saved.program,.info=types,.properties=traits,.names=record_decls};
    task_run->program=&entry.program;
    task_run->entry_types=&entry;
    r->fn=find_callable_in(entry.program.decls,entry.program.functions,r->entry);
    const Function *f=entry.program.decls+r->fn;
    if(f->params!=r->argc) om_fail("E_ENTRY","시작 함수의 입력 수와 지정한 인자 수가 다릅니다.");
    for(int i=0;i<r->argc;++i) {
        Type type=f->inputs[i]->declared;
        r->literals[i]=entry_argument(type,args[i]?utf8(args[i]):NULL);
        if(!r->literals[i]) r->grants[i].input=file_grant_value(type,i);
    }
    task_run->entry_types=NULL;
    if(r->tasks.io.chunks.enabled&&!source->chunk_plan) {
        prepare_chunk_inputs(&r->tasks.io);
        source->chunk_plan=1;
    }
    if(r->grants) r->tasks.io.files=om_alloc(sizeof(FileTable));
    r->scheduled=task_program();
    r->tasks.root=r->tasks.head=&r->machine;
    r->tasks.frame_counts=om_alloc((size_t)entry.program.functions);
    r->machine.frame_limit=task_frame_reserve(r->fn,r->tasks.frame_counts);
    if(r->machine.frame_limit>1)
        r->machine.deeper=om_alloc((size_t)(r->machine.frame_limit-1)*sizeof(CoreFrame));
    task_run->program=NULL;
    /* Only a newly interned type can require storage beyond admission.
       No worker may retain a reference into decoder scratch. */
    r->program=entry.program.info==entry.info?freeze_program(entry.program):entry.program;
    r->tasks.program=&r->program;
    /* The host checked the document and its literals. Preserve the full
       charge, including legacy prepayment, without sharing its counter. */
    r->tasks.site=task_run->site;
    r->machine.ticks=*task_run->budget.ticks;
    r->tasks.budget=task_run->budget;
    r->tasks.budget.ticks=&r->machine.ticks;
    begin_obc_execution(0);
}

/* Only the top-level argument position can confer authority. The file
   table is already registered for cleanup if a later grant fails. */
static void open_image_inputs(ImageRun *r) {
    if(!r->grants) return;
    tool_document_location(r->slot.path);
    for(int i=0;i<r->argc;++i) if(r->grants[i].path)
        file_connect_grant(r->tasks.io.files,r->grants[i].input,r->grants[i].path);
}

/* No borrowed stack root or error handler survives a yield. A terminal
   program owns either a rendered answer or a captured source diagnostic. */
static void unwind_image(ImageRun *r) {
    r->tasks.budget.ticks=&r->machine.ticks;
    r->tasks.trap=NULL;
    r->tasks.temps=NULL;
    r->tasks.failure=NULL;
}
static int image_turn(ImageRun *r,unsigned slice) {
    if(setjmp(r->failure.jump)) {
        unwind_image(r);
        return 1;
    }
    r->tasks.failure=&r->failure;
    CoreMachine *m=&r->machine;
    if(!r->tasks.budget.instructions) {
        Value args[MAX_PARAMS]={0};
        int slots[MAX_PARAMS];
        for(int i=0;i<r->argc;++i) {
            slots[i]=i;
            if(!r->literals[i]) args[i]=r->grants[i].input;
        }
        if(r->argc) evaluate_entry_inputs(r->fn,args,r->literals);
        core_enter(m,r->fn,args,slots);
        if(!r->scheduled) r->storage.after_entry=core_allocated_bytes();
    }
    unsigned left=r->limit-r->tasks.budget.instructions;
    unsigned budget=slice<left?slice:left;
    CoreMachine *pending=NULL;
    if(r->scheduled) pending=task_advance(&r->cursor,r->tasks.budget.instructions+budget);
    else {
        int status=core_advance(m,budget,NULL,0,&r->storage);
        if(status==CORE_READY) pending=m;
        else if(status!=CORE_DONE) om_fail("E_INTERNAL","독립 계산이 외부 작업을 기다리고 있습니다.");
    }
    if(pending) {
        if(r->tasks.budget.instructions<r->limit) return 0;
        /* Attribute refusal to the next instruction without executing or
           charging it, even when the slice ended exactly at the limit. */
        pending_location(pending);
        image_exhausted();
    }
    task_run->head=NULL;
    finish_entry(m->result);
    render_value(&r->value,m->result,0);
    return 1;
}
/* The final string stays in its own image until the host has joined
   every worker. No worker can splice a result into the host heap. */
static void retire_image(ImageRun *r) {
    ImageMemory *m=&r->tasks.memory;
    Allocation *answer=NULL;
    size_t freed=0;
    while(m->head) {
        Allocation *a=m->head;
        m->head=a->next;
        if(!r->failure.code && (void *)(a+1)==r->value.data) {
            answer=a;
            answer->next=NULL;
        } else {
            freed+=a->bytes;
            release_allocation(a);
        }
    }
    m->head=answer;
    /* A captured shared-budget error already switched allocation back
       to the host. Retire this explicit heap, never the diagnostic. */
    core_require(m->live==freed+(answer?answer->bytes:0));
    m->live-=freed;
    if(freed) return_shared(freed);
}
static size_t take_image_answers(RunSlot **jobs,unsigned count) {
    size_t bytes=0;
    for(unsigned i=0;i<count;++i) {
        ImageMemory *m=&((ImageRun *)jobs[i])->tasks.memory;
        if(m->head) {
            m->head->next=allocations;
            allocations=m->head;
            bytes+=m->live;
            m->head=NULL;
            m->live=0;
        }
    }
    return bytes;
}
static int image_advance(RunSlot *slot,unsigned slice) {
    ImageRun *r=(ImageRun *)slot;
    TaskRuntime *host=task_run;
    task_run=&r->tasks;
    if(!r->tasks.private_heap) {
        r->tasks.private_heap=1;
        gc_begin();
    }
    int done=image_turn(r,slice);
    r->tasks.failure=NULL;
    if(r->tasks.temps||r->tasks.trap||r->tasks.budget.ticks!=&r->machine.ticks)
        om_fail("E_INTERNAL","독립 실행의 임시 참조가 남았습니다.");
    if(done) {
        /* A fatal image fault bypasses deferred cleanups. Revoke while
           the host still owns the table, then retire the interrupted heap. */
        if(r->tasks.io.files) {
            FileTable *files=r->tasks.io.files;
            r->release=file_release_all(files);
            /* The host keeps the revoked table until publication. On
               normal return the language value owns earlier task errors. */
            if(r->failure.code) r->release.lease=files->first_close_error;
        }
        retire_image(r);
        r->tasks.private_heap=0;
    }
    task_run=host;
    return done;
}
static int image_result(Buffer *out,const RunSlot *slot,unsigned index) {
    const ImageRun *r=(const ImageRun *)slot;
    const ReviewFailure *f=&r->failure;
    char prefix[384];
    int n=snprintf(prefix,sizeof(prefix),
        "%s{\"index\":%u,\"imageSha256\":\"%s\",\"limit\":%u,\"instructions\":%lu,"
        "\"turns\":%u,\"lastTurn\":%u,\"collections\":%zu,\"entry\":",
        index>1?",":"",index,slot->digest,r->limit,r->tasks.budget.instructions,slot->turns,slot->last,r->tasks.gc.cycles);
    if(n<0||(size_t)n>=sizeof(prefix)) om_fail("E_INTERNAL","실행 정보를 표시하지 못했습니다.");
    append(out,prefix); json_string(out,r->entry);
    if(r->tasks.memory.limit) {
        n=snprintf(prefix,sizeof(prefix),",\"memoryLimitBytes\":%u,\"memoryPeakBytes\":%u",
                   r->tasks.memory.limit,r->tasks.memory.peak);
        if(n<0||(size_t)n>=sizeof(prefix)) om_fail("E_INTERNAL","프로그램별 메모리를 표시하지 못했습니다.");
        append(out,prefix);
    }
    if(!f->code) {
        append(out,",\"status\":\"returned\",\"value\":");
        json_string(out,r->value.data?r->value.data:"");
        if(r->scheduled) {
            const TaskStats *s=&r->tasks.stats;
            n=snprintf(prefix,sizeof(prefix),
                ",\"tasks\":{\"started\":%u,\"peak\":%u,\"turns\":%u,\"waits\":%u,"
                "\"dispatches\":%lu,\"channelParks\":%u,\"cancelled\":%u,\"limited\":%u",
                s->started,s->peak,s->turns,s->waits,r->tasks.dispatches,r->tasks.channel_parks,
                s->cancelled,s->limited);
            if(n<0||(size_t)n>=sizeof(prefix)) om_fail("E_INTERNAL","작업 정보를 표시하지 못했습니다.");
            append(out,prefix);
            const ChunkPool *pool=&r->tasks.io.chunks;
            if(pool->enabled) {
                n=snprintf(prefix,sizeof(prefix),
                    ",\"chunkLimitBytes\":%zu,\"chunkPeakBytes\":%zu,\"chunkParks\":%u,\"chunkRefusals\":%u",
                    pool->limit,pool->peak,pool->parks,pool->refusals);
                if(n<0||(size_t)n>=sizeof(prefix)) om_fail("E_INTERNAL","조각 정보를 표시하지 못했습니다.");
                append(out,prefix);
            }
            append(out,"}");
        }
    } else {
        append(out,",\"status\":\"fault\",\"code\":"); json_string(out,f->code);
        append(out,",\"message\":"); json_string(out,f->message);
        append(out,",\"file\":"); json_string(out,f->file);
        append(out,",\"line\":"); integer_text(out,f->line);
        append(out,",\"path\":"); json_string(out,f->path);
        if(f->id) { append(out,",\"id\":"); json_string(out,f->id); }
    }
    /* Keep the original fault and source site when closing also failed. */
    if(r->release.lease||r->release.grant) {
        n=snprintf(prefix,sizeof(prefix),",\"fileCleanup\":{\"leaseError\":%u,\"grantError\":%u}",
                   r->release.lease,r->release.grant);
        if(n<0||(size_t)n>=sizeof(prefix)) om_fail("E_INTERNAL","파일 종료 오류를 표시하지 못했습니다.");
        append(out,prefix);
    }
    append(out,"}");
    return f->code!=NULL||r->release.lease||r->release.grant;
}

static unsigned image_worker(RunSlot **jobs,unsigned count,unsigned slice,_Atomic int *stop,
                             WorkerUsage *partition) {
    TaskRuntime *host=task_run;
    ImageBoundary *outer=image_boundary;
    ImageBoundary boundary;
    boundary.stop=stop;
    boundary.partition=partition;
    image_boundary=&boundary;
    if(setjmp(boundary.jump)) {
        /* Do not resume or retire any interrupted image here. The host
           will revoke its files and free its heap after the last worker. */
        for(unsigned i=0;i<count;++i) {
            ImageRun *r=(ImageRun *)jobs[i];
            if(task_run==&r->tasks) unwind_image(r);
        }
        task_run=host;
        image_boundary=outer;
        return 0;
    }
    unsigned turns=run_schedule(jobs,count,slice,image_advance,stop);
    image_boundary=outer;
    return turns;
}
#ifdef OMNIS_TEST_FILE_READS
#include "image_worker_probe.inc"
#endif
/* Each worker owns entire programs until retirement. No program or
   borrowed jump target migrates between threads. */
typedef struct {
    RunSlot *jobs[RUN_IMAGES_MAX];
    unsigned count,slice;
    _Atomic int *stop;
    WorkerUsage usage;
    SRWLOCK *start;
    HANDLE thread;
    _Atomic int finished;
} ImageWorker;
static DWORD WINAPI image_thread(void *context) {
    ImageWorker *w=context;
    AcquireSRWLockShared(w->start);
    ReleaseSRWLockShared(w->start);
    if(!*w->stop) image_worker(w->jobs,w->count,w->slice,w->stop,&w->usage);
    atomic_store_explicit(&w->finished,1,memory_order_release);
    return 0;
}
static unsigned parallel_images(RunSlot **jobs,unsigned count,unsigned slice,unsigned workers,_Atomic int *stop) {
    ImageWorker group[RUN_IMAGES_MAX]={0};
    _Atomic size_t live=0;
    if(om_policy->report)
        for(unsigned i=0;i<workers;++i) group[i].usage.live=&live;
    for(unsigned i=0;i<count;++i) {
        ImageWorker *w=&group[i%workers];
        w->jobs[w->count++]=jobs[i];
    }
    /* No input may run if even one thread could not start. Keep every
       handle and all borrowed data alive until every worker has left. */
    SRWLOCK start=SRWLOCK_INIT;
    AcquireSRWLockExclusive(&start);
    unsigned created=1;
    for(;created<workers;++created) {
        ImageWorker *w=&group[created];
        w->slice=slice; w->stop=stop; w->start=&start;
        w->thread=CreateThread(NULL,0,image_thread,w,0,NULL);
        if(!w->thread) { *stop=3; break; }
    }
    if(created==workers) om_memory_open_run();
    ReleaseSRWLockExclusive(&start);
    if(created==workers) image_worker(group[0].jobs,group[0].count,slice,stop,&group[0].usage);
    int joined=1;
    for(unsigned i=1;i<created;++i) {
        ImageWorker *w=&group[i];
        if(WaitForSingleObject(w->thread,INFINITE)!=WAIT_OBJECT_0) {
            /* A failed wait is not evidence of termination. Wait for
               the worker's last access before unwinding the host. */
            while(!atomic_load_explicit(&w->finished,memory_order_acquire)) Sleep(1);
            joined=0;
        }
        if(!CloseHandle(w->thread)) joined=0;
    }
    /* Also retain observations from a stopped worker. Never add the
       independent image peaks, which need not have overlapped. */
    if(om_policy->report) for(unsigned i=0;i<created;++i) {
        const WorkerUsage *usage=&group[i].usage;
        if(usage->peak>om_policy->run_peak) om_policy->run_peak=usage->peak;
        om_policy->allocations+=usage->allocations;
        om_policy->allocated_bytes+=usage->bytes;
    }
    if(created!=workers) om_fail("E_RESOURCE","요청한 작업자를 모두 시작하지 못했습니다 (--workers).");
    if(!joined) om_fail("E_INTERNAL","작업자 종료 확인 또는 핸들 해제에 실패했습니다.");
    if(*stop) return 0;
    size_t answers=take_image_answers(jobs,count);
    if(om_policy->report) core_require(answers==atomic_load_explicit(&live,memory_order_relaxed));
    core_require(answers<=shared_available());
    allocated+=answers;
    /* lastTurn is the logical round-robin position, never wall-clock
       completion order. Later inputs have not run in the final round. */
    unsigned total=0;
    for(unsigned i=0;i<count;++i) {
        RunSlot *slot=jobs[i];
        core_require(slot->turns>0);
        total+=slot->turns;
        slot->last=0;
        for(unsigned j=0;j<count;++j) {
            unsigned rounds=slot->turns-(j>i);
            slot->last+=jobs[j]->turns<rounds?jobs[j]->turns:rounds;
        }
    }
    return total;
}
#ifdef OMNIS_TEST_FILE_READS
#undef CreateThread
#endif
static int run_images(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    atexit(cleanup);
    if(argc<7||wcscmp(argv[2],L"--slice-instructions")) om_fail("E_ARGUMENT",IMAGE_RUNS_USAGE);
    unsigned slice=run_quantity(argv[3],OBC_DISPATCH_LIMIT);
    int first=4;
    unsigned workers=0;
    if(!wcscmp(argv[first],L"--workers")) {
        workers=run_count(argv[first+1],RUN_IMAGES_MAX);
        if(!workers||workers>RUN_IMAGES_MAX)
            om_fail("E_ARGUMENT","작업자 수는 1부터 %u까지의 정수입니다 (--workers).",(unsigned)RUN_IMAGES_MAX);
        first+=2;
    }
    ImageHeaps *set=om_alloc(sizeof(*set));
    RunSlot *jobs[RUN_IMAGES_MAX];
    ImageSource sources[RUN_IMAGES_MAX]={0};
    for(int i=first;i<argc;) {
        tool_document_location("<run-images>");
        if(i+2>=argc||wcscmp(argv[i],L"--image")||!*argv[i+1]||!wcsncmp(argv[i+1],L"--",2)||
           !*argv[i+2]||!wcsncmp(argv[i+2],L"--",2)) om_fail("E_ARGUMENT",IMAGE_RUNS_USAGE);
        if(set->count==RUN_IMAGES_MAX) om_fail("E_COUNT","한 번에 프로그램을 %d개까지 지정하세요.",RUN_IMAGES_MAX);
        ImageRun *r=om_alloc(sizeof(*r));
        const wchar_t *path=argv[i+1];
        r->slot.path=utf8(path); r->entry=utf8(argv[i+2]);
        r->limit=OBC_DISPATCH_LIMIT;
        i+=3;
        r->tasks.io.channel_budget=MEMORY_LIMIT;
        const wchar_t *args[MAX_PARAMS]={0};
        while(i<argc&&wcscmp(argv[i],L"--image")&&wcscmp(argv[i],L"--limit")) {
            const wchar_t *key=argv[i++];
            if(i==argc) om_fail("E_ARGUMENT",IMAGE_RUNS_USAGE);
            const wchar_t *value=argv[i++];
            if(!wcscmp(key,L"--read-file")||!wcscmp(key,L"--arg")) {
                if(r->argc==MAX_PARAMS) om_fail("E_ARGUMENT",IMAGE_RUNS_USAGE);
                if(!wcscmp(key,L"--read-file")) {
                    if(!r->grants) r->grants=om_alloc(MAX_PARAMS*sizeof(*r->grants));
                    r->grants[r->argc].path=value;
                } else args[r->argc]=value;
                ++r->argc;
            } else if(!wcscmp(key,L"--image-memory")) {
                if(r->tasks.memory.limit || !(r->tasks.memory.limit=(unsigned)om_memory_size(value)))
                    om_fail("E_ARGUMENT","--image-memory는 --limit 앞에 한 번만 지정하세요. 크기는 1바이트부터 1GiB까지이며 단위는 KiB, MiB, GiB입니다.");
                /* Opting into a private cap must not split the default
                   shared preparation and execution allowance. */
                if(!om_policy) om_policy=&om_memory;
            } else if(!task_io_option(&r->tasks.io,utf8(key),utf8(value)))
                om_fail("E_ARGUMENT",IMAGE_RUNS_USAGE);
        }
        if(i<argc&&!wcscmp(argv[i],L"--limit")) {
            if(++i==argc) om_fail("E_ARGUMENT",IMAGE_RUNS_USAGE);
            r->limit=run_quantity(argv[i++],OBC_DISPATCH_LIMIT);
        }
        /* A possible later occurrence only warrants retaining bytes. Do
           not parse or open a future argument before admitting this one. */
        int keep_bytes=0;
        for(int j=i;j+1<argc;++j)
            if(!wcscmp(argv[j],L"--image")&&!wcscmp(argv[j+1],path)) { keep_bytes=1; break; }
        admit_image(r,args,set,sources,keep_bytes);
        set->rows[set->count]=r;
        jobs[set->count++]=&r->slot;
    }
    /* No input may depend on the last document, including its choice
       of instruction and display budgets. Detach before opening grants. */
    reset_image_input();
    if(workers) {
        tool_document_location("<run-images>");
        if(workers>set->count) om_fail("E_ARGUMENT","작업자 수가 프로그램 수보다 많습니다 (--workers).");
        uint64_t required=0; /* up to 16 per-image limits, even on a 32-bit host */
        for(unsigned k=0;k<set->count;++k) {
            ImageRun *r=set->rows[k];
            if(!r->tasks.memory.limit)
                om_fail("E_ARGUMENT","--workers에는 각 프로그램의 --image-memory가 필요합니다.");
            required+=r->tasks.memory.limit;
            r->failure.message=om_alloc(IMAGE_NOTICE_BYTES);
        }
        /* Opening grants uses no managed storage. A retained answer is
           already included in its image's peak, even after retirement. */
        if(required>(om_policy->split?om_policy->run_limit:shared_available()))
            om_fail("E_RESOURCE","개별 한도 합이 실행 가능한 메모리를 넘습니다 (--workers, --image-memory, --run-memory).");
    }
    if(atexit(release_image_heaps)) om_fail("E_RESOURCE","실행 메모리 해제를 준비하지 못했습니다.");
    exit_heaps=set;
    for(unsigned k=0;k<set->count;++k) open_image_inputs(set->rows[k]);
    tool_document_location("<run-images>");
    begin_task_trace();
    om_memory_check_idle();
    _Atomic int stop=0;
    unsigned turns;
    if(workers) turns=parallel_images(jobs,set->count,slice,workers,&stop);
    else {
        om_memory_open_run();
        remaining_budget=shared_available();
        sharing_budget=set->count>1;
        turns=image_worker(jobs,set->count,slice,&stop,NULL);
        sharing_budget=0;
        if(!stop) {
            take_image_answers(jobs,set->count); /* already charged on allocation */
            if(set->count>1) core_require(remaining_budget==shared_available());
        }
    }
    int fatal=stop;
    if(fatal) {
        release_image_heaps();
        return fatal;
    }
    int failed=run_report(jobs,set->count,slice,turns,"omnis-image-runs/1",image_result);
    exit_heaps=NULL; /* Every image retired and the report was delivered. */
    return failed;
}
