/* The command owns its counter across parsing, execution and display.
   A scheduled child charges its machine directly, even on a resource jump.
   Observation gets a scratch counter and cannot consume either allowance. */
enum { OM_STEP_LIMIT=1000000 };
/* A queued program owns its head, even after the entry has returned.
   Selecting a different program never moves a machine or a queue link.
   Tracing options and host memory policy belong to the invoking command. */
typedef struct {
    unsigned started,denied,finished,failed,cancelled,limited,waits,peak,turns;
} TaskStats;
typedef struct {
    int enabled;
    size_t limit,used,peak;
    unsigned parks,refusals;
} ChunkPool;
typedef struct {
    struct FileTable *files;
    ChunkPool chunks;
    size_t channel_budget;
    int channel_set;
} TaskIO;
/* The command owns the preparation counter. Each admitted program takes
   its initial charge into its own root counter. Children and observers
   temporarily redirect only ticks, never the shared instruction count. */
/* All three rules survive a yield or a new document in the loader.
   Source has no OBC dispatch cap. Only a precharged image shares its
   original step allowance with display. Zero initialization is source. */
typedef enum { EXEC_SOURCE, EXEC_OBC, EXEC_PRECHARGED_OBC } ExecutionOrigin;
typedef struct {
    unsigned long *ticks;
    unsigned long instructions;
    ExecutionOrigin origin;
} ExecutionBudget;
/* Measured from this program's own heap boundary. A suspended program's
   next collection does not move when a neighbour allocates or exits. */
typedef struct {
    size_t next_bytes,cycles,reclaimed,peak;
} GcState;
/* The host retains the checked document. A dispatched image owns only
   its runtime allocations, including any separately grown list buffers. */
typedef struct {
    Allocation *head;
    size_t live;
    unsigned limit,peak;
} ImageMemory;
/* A statement ID belongs to one source site. Replacing a document or
   path clears the ID; narrowing the line inside that statement keeps it. */
typedef struct {
    const char *file,*path,*id;
    int line;
} SourceLocation;
typedef struct {
#ifdef OMNIS_GENERATOR_EXPORT
    /* Admission and execution read the same program-local type handles. */
    const struct VerifiedProgram *program;
#ifdef OMNIS_SOURCE_COMPILER
    /* Only the admitting host may extend the types of a literal. */
    struct EntryTypes *entry_types;
    /* Recursive depth queries can run concurrently on the same code. */
    unsigned char *frame_counts;
#endif
    ImageMemory memory;
#endif
#ifdef OM_REGION_CELLS
    /* Only the selected execution can see the mutable cells in its region.
       Interior array headers are traced, never separately released. */
    struct {
        struct OmRegionPool *pool;
        struct ListStorage *input,*result;
        Allocation *arrays;
        int running,blocks;
    } region;
#endif
    struct CoreMachine *head,*root;
    ExecutionBudget budget;
    GcState gc;
    struct GcRoot *temps;
    TaskStats stats;
#ifdef OMNIS_GENERATOR_EXPORT
    int private_heap;
#endif
    unsigned long dispatches;
    TaskIO io;
    SourceLocation site;
    /* Borrowed handlers must not outlive their C stack frames. */
    jmp_buf *trap;
    ReviewFailure *failure;
    unsigned count,actor,channel_serial,channel_parks;
    size_t channel_reserved;
} TaskRuntime;
static inline int uses_obc(const TaskRuntime *run) {
    return run->budget.origin!=EXEC_SOURCE;
}
static unsigned long steps;
static TaskRuntime primary_tasks={.budget.ticks=&steps,.io.channel_budget=MEMORY_LIMIT,
                                  .site={"<입력>","-",NULL,1}};
/* Independent images and protected calculations select their own runtime.
   The default command, its counters and its grants remain host-owned. */
#ifdef OMNIS_SOURCE_COMPILER
static _Thread_local TaskRuntime *task_run=&primary_tasks;
#else
static TaskRuntime *const task_run=&primary_tasks;
#endif
/* Only the image driver can suspend an entire program. Ordinary execution
   uses the document directly and needs no per-lookup branch. */
static inline const struct VerifiedProgram *run_program(void) {
#ifdef OMNIS_GENERATOR_EXPORT
    return task_run->program;
#else
    return NULL;
#endif
}
/* Only a running program uses its own heap. Preparation and terminal
   diagnostics always use the host list. */
static inline ImageMemory *image_memory_for(TaskRuntime *run) {
#ifdef OMNIS_GENERATOR_EXPORT
    if(run->private_heap) return &run->memory;
#else
    (void)run;
#endif
    return NULL;
}
static inline ImageMemory *image_memory(void) { return image_memory_for(task_run); }
static inline Allocation **allocation_head(void) {
    ImageMemory *m=image_memory();
    return m?&m->head:&allocations;
}
static inline void return_bytes(size_t bytes) {
    ImageMemory *m=image_memory();
    if(m) {
        if(bytes>m->live) om_fail("E_INTERNAL","프로그램의 메모리 반환량이 사용량을 넘었습니다.");
        m->live-=bytes;
    }
    return_shared(bytes);
}
/* Walk only the supplied list. At fatal exit it need not belong to the
   active program. A header already counts any separately grown cells. */
static inline size_t release_list(Allocation **head,Allocation *base) {
    size_t bytes=0;
    while(*head!=base) {
        Allocation *p=*head;
        *head=p->next;
        bytes+=p->bytes;
        release_allocation(p);
    }
    return bytes;
}
/* A non-collecting reservation keeps its boundary live. A different
   program may have changed the shared total since the reservation began. */
static void release_scratch(Allocation *base) {
    return_bytes(release_list(allocation_head(),base));
}
/* Compiler checkpoints own the whole preparation arena. Rewinding one
   can also detach a retained output for a later, explicit reattachment. */
static void release_since(Allocation *base,size_t base_bytes) {
    if(image_memory()) om_fail("E_INTERNAL","실행 중에 제작 메모리를 되돌릴 수 없습니다.");
    release_list(&allocations,base);
    allocated=base_bytes;
}
static void document_line(const char *file,int line) {
    task_run->site=(SourceLocation){file,"-",NULL,line};
}
static void tool_document_location(const char *path) {
    document_line(path,1);
}
static void capture_position(ReviewFailure *failure) {
    SourceLocation site=task_run->site;
    failure->file=om_copy(site.file,strlen(site.file));
    failure->path=om_copy(site.path,strlen(site.path));
    failure->line=site.line;
    failure->id=site.id?om_copy(site.id,strlen(site.id)):NULL;
}
/* A child and an observer borrow their caller's program, but own the
   counter, recovery target and source location until they return. */
typedef struct {
    unsigned long *counter;
    jmp_buf *trap;
    SourceLocation site;
} SavedExecution;
static SavedExecution enter_execution(unsigned long *counter,jmp_buf *trap) {
    SavedExecution outer={task_run->budget.ticks,task_run->trap,task_run->site};
    task_run->budget.ticks=counter;
    task_run->trap=trap;
    return outer;
}
static void leave_execution(SavedExecution outer) {
    task_run->budget.ticks=outer.counter;
    task_run->trap=outer.trap;
    task_run->site=outer.site;
}
static inline void charge_tick(ExecutionBudget *budget) {
    if(++*budget->ticks>OM_STEP_LIMIT) om_fail("E_RESOURCE","씨앗 실행기의 계산 예산을 넘었습니다.");
}
void om_tick(void) { charge_tick(&task_run->budget); }
