/* Only the checked batch path installs a pool. No alternate evaluator.
   These descriptors own no values: execution clears live slots on entry,
   writes operands before reads, and never keeps argument pointers here. */
#define OM_REGION_FRAMES 1
typedef struct {
    int depth;
    int values[MAX_DEPTH], loops[MAX_DEPTH];
    size_t bytes;
} OmRegionSpace;
static struct {
    CoreFrame frames[MAX_DEPTH];
    size_t before, collections;
    int depth, completed;
} om_region_pool;

static void om_region_reserve(const OmRegionSpace *space) {
    core_require(!om_region_reserved && space->depth>0 && space->depth<=MAX_DEPTH);
    if(om_policy && om_policy->split && space->bytes>om_policy->run_limit)
        om_fail("E_RESOURCE","계산 구간의 예약 공간이 실행 메모리 예산을 넘었습니다 (--run-memory).");
    const size_t base=allocated;
    for(int d=0;d<space->depth;++d) {
        CoreFrame *slot=&om_region_pool.frames[d];
        slot->capacity=space->values[d];
        slot->values=om_alloc(sizeof(Value)*(size_t)slot->capacity);
        slot->loop_capacity=space->loops[d];
        if(slot->loop_capacity) slot->loops=om_alloc(sizeof(CoreIterator)*(size_t)slot->loop_capacity);
    }
    om_region_reserved=allocated-base;
    core_require(om_region_reserved==space->bytes);
    om_region_pool.depth=space->depth;
}
static void om_region_enter(const Value *args,int count) {
    core_require(!om_region_running && !task_program() && !task_audit &&
                 !operand_trace && !om_visits && !om_inputs_active);
    /* Finish any pending collection while arguments are still rooted.
       The prepared frames belong to the pre-entry arena. */
    if(gc_due()) {
        GcRoot root;
        gc_push(&root,args,count);
        gc_collect();
        gc_pop(&root);
    }
    om_region_pool.before=allocated;
    om_region_pool.collections=gc_stats.cycles;
    om_region_running=1;
    for(int d=0;d<om_region_pool.depth;++d)
        *core_frame(&main_machine,d+1)=om_region_pool.frames[d];
}
static void om_region_leave(void) {
    om_region_running=0;
    if(allocated!=om_region_pool.before || gc_stats.cycles!=om_region_pool.collections ||
       main_machine.depth) om_fail("E_REGION_GUARD","계산 구간의 메모리 또는 호출 깊이가 달라졌습니다.");
    ++om_region_pool.completed;
}
