/* Host scheduling is advisory. The VM has already returned and committed
   the result before this helper can run. No worker, lock or sleep interval. */
typedef struct {
    unsigned every;
    int trace, lower, before, during, after;
    uint64_t requests, switches, ticks;
} OmCooperation;

/* This synchronous CLI owns its calling thread for the duration of the
   loop. Never change a process class or another thread's priority. */
static int om_priority_changed,om_priority_saved;
static int om_restore_priority(void) {
    if(!om_priority_changed) return 1;
    if(!SetThreadPriority(GetCurrentThread(),om_priority_saved) ||
       GetThreadPriority(GetCurrentThread())!=om_priority_saved) return 0;
    om_priority_changed=0;
    return 1;
}
static void om_priority_cleanup(void) {
    if(!om_restore_priority()) fputs("E_PRIORITY_RESTORE\n",stderr);
}
static void om_cooperation_begin(OmCooperation *c) {
    if(!c->lower) return;
    HANDLE self=GetCurrentThread();
    c->before=GetThreadPriority(self);
    if(c->before==THREAD_PRIORITY_ERROR_RETURN)
        om_fail("E_PRIORITY","기존 작업 우선순위를 확인하지 못했습니다.");
    int target=c->before;
    if(target>THREAD_PRIORITY_BELOW_NORMAL) {
        target=THREAD_PRIORITY_BELOW_NORMAL;
        if(atexit(om_priority_cleanup)) om_fail("E_PRIORITY","우선순위 복원을 준비하지 못했습니다.");
        om_priority_saved=c->before;
        if(!SetThreadPriority(self,target)) om_fail("E_PRIORITY","작업 우선순위를 낮추지 못했습니다.");
        om_priority_changed=1;
    }
    c->during=GetThreadPriority(self);
    if(c->during!=target) om_fail("E_PRIORITY","실제 작업 우선순위가 요청과 다릅니다.");
}
static void om_cooperation_end(OmCooperation *c) {
    if(!c->lower) return;
    if(!om_restore_priority()) om_fail("E_PRIORITY_RESTORE","작업 우선순위를 복원하지 못했습니다.");
    c->after=GetThreadPriority(GetCurrentThread());
    if(c->after!=c->before) om_fail("E_PRIORITY_RESTORE","복원한 작업 우선순위가 다릅니다.");
}

static void om_cooperate(OmCooperation *c,uint64_t completed,int measure) {
    if(!c->every || completed%c->every) return;
    uint64_t before=measure?fold_clock():0;
    int switched=SwitchToThread()!=0;
    if(measure) {
        ++c->requests;
        c->switches+=switched;
        c->ticks+=fold_elapsed(before);
    }
}

static void om_cooperation_emit(const OmCooperation *c) {
    if(c->lower)
        printf(",\"threadPriority\":{\"before\":%d,\"during\":%d,\"after\":%d}",
               c->before,c->during,c->after);
    if(c->every)
        printf(",\"cooperation\":{\"every\":%u,\"requests\":%llu,\"switches\":%llu,\"ticks\":%llu}",
               c->every,c->requests,c->switches,c->ticks);
}
