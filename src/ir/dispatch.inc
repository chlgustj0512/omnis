/* A yield does not attempt an instruction. Once admitted to this turn,
   the current instruction owns diagnostics, including budget and GC errors.
   The aggregate schedule and image caps do not restart with a child. */
enum { TASK_SCOPE_LIMIT=16000000, OBC_DISPATCH_LIMIT=16000000 };

/* Install the allowance of a verified image once. All ordinary calls
   against that image share the dispatch cap, including batch samples.
   Streaming and block callbacks explicitly start per-call allowances. */
static void begin_execution_budget(unsigned long initial_steps) {
    *task_run->budget.ticks=initial_steps;
    task_run->budget.instructions=0;
}
static _Noreturn void image_exhausted(void) {
    om_fail("E_RESOURCE","바이트코드 명령 실행 한도를 넘었습니다.");
}
/* The caller keeps this only until the turn event. A resource jump can
   unwind a call before the live PC has been saved into its frame. */
typedef struct { CoreInst *at; int pc,depth; } TurnPoint;
static inline int core_dispatch(TaskRuntime *run,CoreMachine *m,CoreFrame *frame,int live,
                                CoreInst *i,int pc,unsigned scheduled,TurnPoint *observed) {
    run->site=instruction_site(i);
    if(scheduled&&++run->dispatches>TASK_SCOPE_LIMIT) {
        run->trap=NULL;
        om_fail("E_RESOURCE","전체 작업 구역의 명령 예산을 넘었습니다.");
    }
    if(m->ticket) {
        if(observed) *observed=(TurnPoint){i,pc,m->depth};
        if(!m->fuel) return 0;
        --m->fuel;
    }
    /* Both engines publish the operands before collection. Observers see
       the same instruction before it is charged to the program. */
    frame->live=live;
    if(gc_due_for(run)) gc_collect();
#ifdef OM_VISIT_CAP
    if(om_visits && om_visits->sample) om_visit_record(frame->fn,i);
#endif
    if(uses_obc(run) && ++run->budget.instructions>OBC_DISPATCH_LIMIT) image_exhausted();
    return 1;
}
