/* One OBC program owns its actors, channels, file authorities and heap.
   Verify every entry before opening inputs, then grant all before dispatch. */
#include "run_slots.inc"

/* All spelling, record and function references point into the immutable
   preparation heap. Parser scratch arrays are reused by the next load.
   Freeze only their occupied prefixes, once, after checking entry data. */
static void *save_column(const void *data,size_t width) {
    size_t size=(size_t)type_count*width;
    void *copy=om_alloc(size);
    memcpy(copy,data,size);
    return copy;
}
static VerifiedProgram freeze_program(void) {
    return (VerifiedProgram){
        .decls=functions,.code=core_functions,.records=core_records,
        .functions=function_count,.types=type_count,.multiple=multiple_app_files,
        .info=save_column(types,sizeof(*types)),
        .properties=save_column(traits,sizeof(*traits)),
        .names=save_column(record_decls,sizeof(*record_decls))
    };
}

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
static int image_effects_allowed(int grants) {
    for(Type t=FIRST_COMPOUND;t<type_count;++t)
        if(!grants&&(file_family(types[t].family)||types[t].family==F_FILE_CHUNK)) return 0;
    for(int j=0;j<function_count;++j)
        for(int pc=0;pc<core_functions[j].count;++pc)
            switch(core_features[core_functions[j].code[pc].op]) {
                case IRF_BASE: case IRF_TASK: case IRF_SCOPE: case IRF_CLEANUP: case IRF_CHANNEL: break;
                case IRF_FILE: case IRF_HANDOFF: case IRF_CHUNK:
                    if(!grants) return 0;
                    break;
                default: return 0;
            }
    return 1;
}
/* Batch-local evidence, never a path cache. Only the verified prefix
   precedes entry literals. The latter may intern additional types.
   Channel verification depends on the selected resource policy. */
typedef struct {
    const char *data;
    size_t bytes;
    unsigned long initial_steps;
    int verified_types;
    Node *records_root;
    ImportLock *lock;
} ImageSource;
static void reuse_image(const VerifiedProgram *verified,const ImageSource *source) {
    /* Only the loader writes the document. Never expose a frozen image
       as a mutable parser buffer, even when rechecking the same input. */
    type_count=source->verified_types;
    memcpy(types,verified->info,(size_t)type_count*sizeof(*types));
    memcpy(traits,verified->properties,(size_t)type_count*sizeof(*traits));
    memcpy(record_decls,verified->names,(size_t)type_count*sizeof(*record_decls));
    functions=verified->decls; function_count=verified->functions;
    roots=source->records_root; active_lock=source->lock;
    multiple_app_files=verified->multiple;
    core_records=verified->records;
    /* Instructions and declarations are immutable. Frame bounds and
       chunk liveness are computed privately for each execution. */
    size_t bytes=(size_t)function_count*sizeof(*core_functions);
    core_functions=memcpy(om_alloc(bytes),verified->code,bytes);
    for(int j=0;j<function_count;++j) {
        core_functions[j].task_frames=0;
        core_functions[j].needed_slots=NULL;
    }
    loaded_obc=portable_core=1;
    begin_obc_execution(source->initial_steps);
}
static void read_image(ImageRun *r,const ImageHeaps *set,ImageSource *sources) {
    Allocation *mark=allocations;
    size_t before=allocated,bytes;
    const char *data=read_file_bytes(r->slot.path,ONS_LIMIT,&bytes);
    for(unsigned k=0;k<set->count;++k) {
        const ImageRun *other=set->rows[k];
        const ImageSource *source=&sources[k];
        if(!source->data||bytes!=source->bytes||
           r->tasks.io.channel_budget!=other->tasks.io.channel_budget||
           !equal(r->slot.path,other->slot.path)||memcmp(data,source->data,bytes)) continue;
        release_since(mark,before);
        reuse_image(&other->program,source);
        r->slot.digest=other->slot.digest;
        return;
    }
    load_obc_for(data,bytes,&r->tasks.io);
    sources[set->count]=(ImageSource){data,bytes,*task_run->budget.ticks,type_count,roots,active_lock};
    r->slot.digest=revision_hash(data,bytes);
}
static void admit_image(ImageRun *r,const wchar_t **args,const ImageHeaps *set,ImageSource *sources) {
    tool_document_location(r->slot.path);
    reset_image_input();
    read_image(r,set,sources);
    tool_document_location(r->slot.path);
    if(!image_effects_allowed(r->grants!=NULL))
        om_fail("E_BATCH_EFFECT","파일 관련 기능이 있는 프로그램에는 해당 입력의 --read-file 권한이 필요합니다.");
    if(r->tasks.io.chunks.enabled&&!r->grants)
        om_fail("E_ARGUMENT","조각 보관 예산에는 파일 입력이 필요합니다.");
    r->fn=find_callable(r->entry);
    Function *f=&functions[r->fn];
    if(f->params!=r->argc) om_fail("E_ENTRY","시작 함수의 입력 수와 지정한 인자 수가 다릅니다.");
    for(int i=0;i<r->argc;++i) {
        Type type=f->inputs[i]->declared;
        r->literals[i]=entry_argument(type,args[i]?utf8(args[i]):NULL);
        if(!r->literals[i]) r->grants[i].input=file_grant_value(type,i);
    }
    prepare_chunk_inputs(&r->tasks.io);
    if(r->grants) r->tasks.io.files=om_alloc(sizeof(FileTable));
    r->scheduled=task_program();
    r->tasks.root=r->tasks.head=&r->machine;
    r->machine.frame_limit=task_frame_count(r->fn);
    if(r->machine.frame_limit>1)
        r->machine.deeper=om_alloc((size_t)(r->machine.frame_limit-1)*sizeof(CoreFrame));
    r->program=freeze_program();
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
/* Diagnostics go directly to the host. Transfer the rendered answer
   without copying it or walking an interrupted stack. Its bytes remain
   charged to the command until the report has been emitted. */
static void retire_image(ImageRun *r) {
    ImageMemory *m=&r->tasks.memory;
    size_t freed=0;
    while(m->head) {
        Allocation *a=m->head;
        core_require(a->bytes<=m->live);
        m->head=a->next;
        m->live-=a->bytes;
        if(!r->failure.code && (void *)(a+1)==r->value.data) {
            budget_enter();
            a->next=allocations;
            allocations=a;
            budget_leave();
        } else {
            freed+=a->bytes;
            release_allocation(a);
        }
    }
    if(freed) return_shared(freed);
    core_require(!m->live);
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
        n=snprintf(prefix,sizeof(prefix),",\"fileCleanup\":{\"leaseError\":%u,\"grantError\":%lu}",
                   r->release.lease,r->release.grant);
        if(n<0||(size_t)n>=sizeof(prefix)) om_fail("E_INTERNAL","파일 종료 오류를 표시하지 못했습니다.");
        append(out,prefix);
    }
    append(out,"}");
    return f->code!=NULL||r->release.lease||r->release.grant;
}

static unsigned image_worker(RunSlot **jobs,unsigned count,unsigned slice,_Atomic int *stop) {
    TaskRuntime *host=task_run;
    ImageBoundary *outer=image_boundary;
    ImageBoundary boundary;
    boundary.stop=stop;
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
static int run_images(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    atexit(cleanup);
    if(argc<7||wcscmp(argv[2],L"--slice-instructions")) om_fail("E_ARGUMENT",IMAGE_RUNS_USAGE);
    unsigned slice=run_quantity(argv[3],OBC_DISPATCH_LIMIT);
    ImageHeaps *set=om_alloc(sizeof(*set));
    RunSlot *jobs[RUN_IMAGES_MAX];
    ImageSource sources[RUN_IMAGES_MAX]={0};
    for(int i=4;i<argc;) {
        tool_document_location("<run-images>");
        if(i+2>=argc||wcscmp(argv[i],L"--image")||!*argv[i+1]||!wcsncmp(argv[i+1],L"--",2)||
           !*argv[i+2]||!wcsncmp(argv[i+2],L"--",2)) om_fail("E_ARGUMENT",IMAGE_RUNS_USAGE);
        if(set->count==RUN_IMAGES_MAX) om_fail("E_COUNT","한 번에 프로그램을 %d개까지 지정하세요.",RUN_IMAGES_MAX);
        ImageRun *r=om_alloc(sizeof(*r));
        r->slot.path=utf8(argv[i+1]); r->entry=utf8(argv[i+2]);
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
        admit_image(r,args,set,sources);
        set->rows[set->count]=r;
        jobs[set->count++]=&r->slot;
    }
    if(atexit(release_image_heaps)) om_fail("E_RESOURCE","실행 메모리 해제를 준비하지 못했습니다.");
    exit_heaps=set;
    for(unsigned k=0;k<set->count;++k) open_image_inputs(set->rows[k]);
    tool_document_location("<run-images>");
    begin_task_trace();
    om_memory_begin();
    remaining_budget=shared_available();
    sharing_budget=set->count>1;
    _Atomic int stop=0;
    unsigned turns=image_worker(jobs,set->count,slice,&stop);
    sharing_budget=0;
    int fatal=stop;
    if(fatal) {
        release_image_heaps();
        return fatal;
    }
    if(set->count>1) core_require(remaining_budget==shared_available());
    int failed=run_report(jobs,set->count,slice,turns,"omnis-image-runs/1",image_result);
    exit_heaps=NULL; /* Every image retired and the report was delivered. */
    return failed;
}
