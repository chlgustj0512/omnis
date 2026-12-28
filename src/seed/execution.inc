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
typedef struct {
    struct CoreMachine *head,*root;
    TaskStats stats;
    TaskIO io;
    unsigned long dispatches;
    unsigned count,actor,channel_serial,channel_parks;
    size_t channel_reserved;
} TaskRuntime;
static TaskRuntime primary_tasks={.io.channel_budget=MEMORY_LIMIT},*task_run=&primary_tasks;

static unsigned long steps;
static unsigned long *active_ticks=&steps;
static jmp_buf *task_resource_trap;
static const char *source_name="<입력>", *current_path="-";
static const char *located_id,*located_file,*located_path;
static int current_line=1;

typedef struct {
    unsigned long *counter;
    jmp_buf *trap;
    const char *file,*path,*id,*id_file,*id_path;
    int line;
} SavedExecution;

static SavedExecution current_execution(void) {
    return (SavedExecution){active_ticks,task_resource_trap,source_name,current_path,
                            located_id,located_file,located_path,current_line};
}
static SavedExecution enter_execution(unsigned long *counter,jmp_buf *trap) {
    SavedExecution outer=current_execution();
    active_ticks=counter;
    task_resource_trap=trap;
    return outer;
}
static void leave_execution(SavedExecution outer) {
    active_ticks=outer.counter;
    task_resource_trap=outer.trap;
    source_name=outer.file; current_path=outer.path; current_line=outer.line;
    located_id=outer.id; located_file=outer.id_file; located_path=outer.id_path;
}
void om_tick(void) {
    if(++*active_ticks>OM_STEP_LIMIT) om_fail("E_RESOURCE","씨앗 실행기의 계산 예산을 넘었습니다.");
}
