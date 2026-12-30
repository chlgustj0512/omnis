/* One OBC program owns its actors, channels, file authorities and heap.
   Verify every entry before opening inputs, then grant all before dispatch. */
#include "run_slots.inc"

typedef struct {
    Function *decls;
    CoreFunction *code;
    CoreRecord *records;
    int functions,types,capacity,multiple;
    ImportLock *lock;
    TypeInfo *info;
    TypeTraits *properties;
    Node **names,*records_root;
    TaskRuntime *tasks;
} VerifiedProgram;

/* All spelling, record and function references point into the immutable
   preparation heap. Parser scratch arrays are reused by the next load.
   Freeze only their occupied prefixes, once, after checking entry data. */
static void *save_column(const void *data,size_t width) {
    size_t size=(size_t)type_count*width;
    void *copy=om_alloc(size);
    memcpy(copy,data,size);
    return copy;
}
static VerifiedProgram current_program(void) {
    return (VerifiedProgram){
        .decls=functions,.code=core_functions,.records=core_records,
        .functions=function_count,.types=type_count,.capacity=type_capacity,
        .multiple=multiple_app_files,.lock=active_lock,
        .info=types,.properties=traits,.names=record_decls,.records_root=roots,
        .tasks=task_run
    };
}
static VerifiedProgram freeze_program(void) {
    VerifiedProgram p=current_program();
    p.capacity=p.types;
    p.info=save_column(types,sizeof(*types));
    p.properties=save_column(traits,sizeof(*traits));
    p.names=save_column(record_decls,sizeof(*record_decls));
    return p;
}
static void use_program(const VerifiedProgram *p) {
    functions=p->decls; function_count=p->functions;
    core_functions=p->code; core_records=p->records;
    types=p->info; type_count=p->types; type_capacity=p->capacity;
    traits=p->properties; record_decls=p->names; roots=p->records_root;
    task_run=p->tasks;
    multiple_app_files=p->multiple; active_lock=p->lock;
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
    unsigned memory_peak;
    union { CallStorage storage; TaskCursor cursor; };
    unsigned limit,memory_limit;
    Allocation *heap,*host;
    size_t live;
    ReviewFailure failure;
    Buffer value;
} ImageRun;

/* The allocator counts the sum of all heaps. Only the active list is
   collectible. Between turns, the host owns every disconnected list, even
   on a fatal allocation failure where the CLI exits via atexit. */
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
        if(r->tasks.io.files) file_exit_table(r->tasks.io.files);
        if(r->host) { /* Fatal error in the active heap. */
            release_since(NULL,0);
            allocations=r->host;
        }
        Allocation *a=r->heap;
        while(a) { Allocation *next=a->next; release_allocation(a); a=next; }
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
} ImageSource;
static void reuse_image(const VerifiedProgram *verified,const ImageSource *source) {
    VerifiedProgram p=*verified;
    p.tasks=task_run;
    p.types=source->verified_types;
    p.capacity=type_capacity;
    p.info=memcpy(types,p.info,(size_t)p.types*sizeof(*types));
    p.properties=memcpy(traits,p.properties,(size_t)p.types*sizeof(*traits));
    p.names=memcpy(record_decls,p.names,(size_t)p.types*sizeof(*record_decls));
    /* Instructions and declarations are immutable. Frame bounds and
       chunk liveness are computed privately for each execution. */
    size_t bytes=(size_t)p.functions*sizeof(*p.code);
    p.code=memcpy(om_alloc(bytes),p.code,bytes);
    for(int j=0;j<p.functions;++j) {
        p.code[j].task_frames=0;
        p.code[j].needed_slots=NULL;
    }
    use_program(&p);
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
           task_run->io.channel_budget!=other->tasks.io.channel_budget||
           !equal(r->slot.path,other->slot.path)||memcmp(data,source->data,bytes)) continue;
        release_since(mark,before);
        reuse_image(&other->program,source);
        r->slot.digest=other->slot.digest;
        return;
    }
    load_obc(data,bytes);
    sources[set->count]=(ImageSource){data,bytes,*task_run->budget.ticks,type_count};
    r->slot.digest=revision_hash(data,bytes);
}
static void admit_image(ImageRun *r,const wchar_t **args,const ImageHeaps *set,ImageSource *sources) {
    TaskRuntime *outer=task_run;
    r->tasks.budget.ticks=&r->machine.ticks;
    task_run=&r->tasks; /* Channel limits affect verification and frame masks. */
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
    }
    prepare_chunk_inputs();
    if(r->grants) r->tasks.io.files=om_alloc(sizeof(FileTable));
    r->scheduled=task_program();
    r->program=freeze_program();
    r->tasks.root=r->tasks.head=&r->machine;
    r->machine.frame_limit=task_frame_count(r->fn);
    if(r->machine.frame_limit>1)
        r->machine.deeper=om_alloc((size_t)(r->machine.frame_limit-1)*sizeof(CoreFrame));
    task_run=outer;
}

/* Only the top-level argument position can confer authority. The file
   table is already registered for cleanup if a later grant fails. */
static void open_image_inputs(ImageRun *r) {
    if(!r->grants) return;
    use_program(&r->program);
    SourceLocation entry=task_run->site;
    tool_document_location(r->slot.path);
    Function *f=&functions[r->fn];
    for(int i=0;i<r->argc;++i) if(r->grants[i].path)
        r->grants[i].input=file_grant(f->inputs[i]->declared,i,r->grants[i].path);
    task_run->site=entry;
}

/* No borrowed stack root or error handler survives a yield. A terminal
   program owns either a rendered answer or a captured source diagnostic. */
static int image_turn(ImageRun *r,unsigned slice) {
    if(setjmp(r->failure.jump)) {
        /* A child fault can skip its local execution boundary. */
        r->tasks.budget.ticks=&r->machine.ticks;
        r->tasks.trap=NULL;
        gc_roots=NULL;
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
/* Transfer only the owned strings required by the final report.
   A trapped call may still own its entire stack. Do not trace that
   interrupted stack or allocate a second copy at the memory limit. */
static void retire_image(ImageRun *r) {
    const ReviewFailure *f=&r->failure;
    while(allocations) {
        Allocation *a=allocations;
        allocations=a->next;
        const void *data=a+1;
        if(f->code ? data==f->message||data==f->file||data==f->path||data==f->id
                   : data==r->value.data) {
            a->next=r->host;
            r->host=a;
        } else {
            allocated-=a->bytes;
            release_allocation(a);
        }
    }
}
static int image_advance(RunSlot *slot,unsigned slice) {
    ImageRun *r=(ImageRun *)slot;
    use_program(&r->program);
    r->host=allocations;
    allocations=r->heap; r->heap=NULL;
    core_require(r->live<=allocated);
    size_t outside=allocated-r->live;
    if(r->memory_limit)
        om_policy->image=(OmImageMemory){outside,r->memory_limit,r->memory_peak};
    if(!r->tasks.budget.instructions) gc_begin();
    else { gc_base=NULL; gc_base_bytes=outside; }

    int done=image_turn(r,slice);
    r->tasks.failure=NULL;
    if(r->memory_limit) {
        r->memory_peak=om_policy->image.peak;
        om_policy->image=(OmImageMemory){0};
    }
    if(gc_roots||gc_gray||gc_base||task_run->trap||r->tasks.budget.ticks!=&r->machine.ticks)
        om_fail("E_INTERNAL","독립 실행의 임시 참조가 남았습니다.");
    if(done) {
        /* A fatal image fault bypasses deferred cleanups. Revoke while
           the host still owns the table, then retire the interrupted heap. */
        if(r->tasks.io.files) {
            FileTable *files=r->tasks.io.files;
            r->release=file_release_all(files);
            /* An interrupted program cannot return its earlier task
               failures. A normal return keeps the language result alone. */
            if(r->failure.code) r->release.lease=files->first_close_error;
            r->tasks.io.files=NULL;
        }
        retire_image(r);
    } else {
        r->heap=allocations;
        r->live=gc_live_bytes();
    }
    allocations=r->host; r->host=NULL;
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
    if(r->memory_limit) {
        n=snprintf(prefix,sizeof(prefix),",\"memoryLimitBytes\":%u,\"memoryPeakBytes\":%u",
                   r->memory_limit,r->memory_peak);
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
                if(r->memory_limit || !(r->memory_limit=(unsigned)om_memory_size(value)))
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
    VerifiedProgram prepared=current_program();
    for(unsigned k=0;k<set->count;++k) open_image_inputs(set->rows[k]);
    use_program(&prepared);
    tool_document_location("<run-images>");
    begin_task_trace();
    om_memory_begin();
    unsigned turns=run_schedule(jobs,set->count,slice,image_advance);
    use_program(&prepared);
    int failed=run_report(jobs,set->count,slice,turns,"omnis-image-runs/1",image_result);
    release_image_heaps();
    return failed;
}
