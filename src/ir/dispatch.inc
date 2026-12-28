/* A yield does not attempt an instruction. Once admitted to this turn,
   the current instruction owns diagnostics, including budget and GC errors.
   The aggregate schedule and image caps do not restart with a child. */
enum { TASK_SCOPE_LIMIT=16000000, OBC_DISPATCH_LIMIT=16000000 };
static unsigned long obc_dispatches,task_scope_dispatches;

/* Install the allowance of a verified image once. All ordinary calls
   against that image share the dispatch cap, including batch samples.
   Streaming and block callbacks explicitly start per-call allowances. */
static void begin_execution_budget(unsigned long initial_steps) {
    steps=initial_steps;
    obc_dispatches=0;
}
static _Noreturn void image_exhausted(void) {
    om_fail("E_RESOURCE","바이트코드 명령 실행 한도를 넘었습니다.");
}
static void charge_image_instruction(void) {
    if(loaded_obc && ++obc_dispatches>OBC_DISPATCH_LIMIT) image_exhausted();
}

/* The caller keeps this only until the turn event. A resource jump can
   unwind a call before the live PC has been saved into its frame. */
typedef struct { CoreInst *at; int pc,depth; } TurnPoint;
static int core_dispatch(CoreMachine *m,CoreInst *i,int pc,unsigned budget,TurnPoint *observed) {
    location(i->source); current_line=i->line;
    if(budget&&++task_scope_dispatches>TASK_SCOPE_LIMIT) {
        task_resource_trap=NULL;
        om_fail("E_RESOURCE","전체 작업 구역의 명령 예산을 넘었습니다.");
    }
    if(m->ticket) {
        if(observed) *observed=(TurnPoint){i,pc,m->depth};
        if(!m->fuel) return 0;
        --m->fuel;
    }
    return 1;
}
