/* A yield does not attempt an instruction. Once admitted to this turn,
   the current instruction owns diagnostics, including budget and GC errors.
   The aggregate schedule and image caps do not restart with a child. */
enum { TASK_SCOPE_LIMIT=16000000 };
static unsigned long obc_dispatches,task_scope_dispatches;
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
