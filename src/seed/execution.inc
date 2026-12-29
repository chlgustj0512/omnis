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
/* The command owns the preparation counter. Each admitted program binds
   its own root counter before loading any code. Children and observers
   temporarily redirect only ticks, never the shared instruction count. */
typedef struct {
    unsigned long *ticks;
    unsigned long instructions;
    int precharged;
} ExecutionBudget;
typedef struct {
    struct CoreMachine *head,*root;
    ExecutionBudget budget;
    TaskStats stats;
    unsigned long dispatches;
    TaskIO io;
    unsigned count,actor,channel_serial,channel_parks;
    size_t channel_reserved;
} TaskRuntime;
static unsigned long steps;
static TaskRuntime primary_tasks={.budget.ticks=&steps,.io.channel_budget=MEMORY_LIMIT};
static TaskRuntime *task_run=&primary_tasks;
static jmp_buf *task_resource_trap;
static const char *source_name="<입력>", *current_path="-";
static const char *located_id,*located_file,*located_path;
static int current_line=1;

/* A suspended image retains a source site, never an actor's temporary
   counter or a pointer to a stack-local jump buffer. */
typedef struct {
    const char *file,*path,*id,*id_file,*id_path;
    int line;
} SavedLocation;
static SavedLocation current_location(void) {
    return (SavedLocation){source_name,current_path,located_id,located_file,located_path,current_line};
}
static void restore_location(SavedLocation site) {
    source_name=site.file; current_path=site.path; current_line=site.line;
    located_id=site.id; located_file=site.id_file; located_path=site.id_path;
}
typedef struct {
    unsigned long *counter;
    jmp_buf *trap;
    SavedLocation location;
} SavedExecution;
static SavedExecution enter_execution(unsigned long *counter,jmp_buf *trap) {
    SavedExecution outer={task_run->budget.ticks,task_resource_trap,current_location()};
    task_run->budget.ticks=counter;
    task_resource_trap=trap;
    return outer;
}
static void leave_execution(SavedExecution outer) {
    task_run->budget.ticks=outer.counter;
    task_resource_trap=outer.trap;
    restore_location(outer.location);
}
void om_tick(void) {
    if(++*task_run->budget.ticks>OM_STEP_LIMIT) om_fail("E_RESOURCE","씨앗 실행기의 계산 예산을 넘었습니다.");
}
