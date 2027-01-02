/* Both drivers own all memory and error recovery. The Windows boundary
   only releases a complete team, and joins it before any host unwind. */
#ifdef OMNIS_TEST_FILE_READS
#include "worker_start_probe.inc"
#endif
enum { OM_WORKERS_MAX=16 };
typedef struct {
    SRWLOCK gate;
    int ready;
    void (*run)(void *,unsigned);
    void *context;
} OmTeam;
typedef struct {
    OmTeam *team;
    unsigned index;
    HANDLE thread;
    _Atomic int finished;
} OmWorker;
static DWORD WINAPI om_worker_thread(void *context) {
    OmWorker *w=context;
    OmTeam *team=w->team;
    AcquireSRWLockShared(&team->gate);
    ReleaseSRWLockShared(&team->gate);
    if(team->ready) team->run(team->context,w->index);
    atomic_store_explicit(&w->finished,1,memory_order_release);
    return 0;
}
/* open, if supplied, may neither fail nor allocate while peers are parked. */
static int om_workers(unsigned count,void (*run)(void *,unsigned),void *context,void (*open)(void)) {
    core_require(count>0&&count<=OM_WORKERS_MAX);
    OmTeam team={.gate=SRWLOCK_INIT,.run=run,.context=context};
    OmWorker group[OM_WORKERS_MAX]={0};
    AcquireSRWLockExclusive(&team.gate);
    unsigned created=1;
    for(;created<count;++created) {
        OmWorker *w=group+created;
        w->team=&team; w->index=created;
        w->thread=CreateThread(NULL,0,om_worker_thread,w,0,NULL);
        if(!w->thread) break;
    }
    team.ready=created==count;
    if(team.ready&&open) open();
    ReleaseSRWLockExclusive(&team.gate);
    if(team.ready) run(context,0);
    int joined=1;
    for(unsigned i=1;i<created;++i) {
        OmWorker *w=group+i;
        if(WaitForSingleObject(w->thread,INFINITE)!=WAIT_OBJECT_0) {
            /* A failed wait is not evidence of termination. */
            while(!atomic_load_explicit(&w->finished,memory_order_acquire)) Sleep(1);
            joined=0;
        }
        if(!CloseHandle(w->thread)) joined=0;
    }
    if(!team.ready) om_fail("E_RESOURCE","요청한 작업자를 모두 시작하지 못했습니다 (--workers).");
    return joined;
}
#ifdef OMNIS_TEST_FILE_READS
#undef CreateThread
#endif
static unsigned worker_count(const wchar_t *s) {
    unsigned workers=run_count(s,OM_WORKERS_MAX);
    if(!workers||workers>OM_WORKERS_MAX)
        om_fail("E_ARGUMENT","작업자 수는 1부터 %u까지의 정수입니다 (--workers).",(unsigned)OM_WORKERS_MAX);
    return workers;
}
