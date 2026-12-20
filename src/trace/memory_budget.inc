/* Installed in the command front end and the standalone image reader.
   Private compiler helpers never attach their heaps to the command policy.
   MEMORY_LIMIT remains the legacy shared limit and an independent bound on
   channels, individual data structures and verifier internals. */
typedef struct {
    size_t build_limit, run_limit, build_peak, run_peak, run_base;
    size_t allocations, allocated_bytes;
    unsigned runs;
    int enabled, split, executing, report;
    /* During a task or row observation the suspended program remains live.
       Charge only the additional scratch to the preparation allowance. */
    size_t suspended_bytes;
    int observing;
} OmMemory;
#ifdef OMNIS_GENERATOR_EXPORT
extern OmMemory om_memory;
#else
OmMemory om_memory;
static int om_region_running,om_blocks_active;
static size_t om_region_reserved;
#endif
static OmMemory *om_policy;

static int om_charge_run(void) {
    return om_policy->executing && !om_policy->observing;
}
static size_t om_available(size_t reserved) {
    size_t limit=MEMORY_LIMIT, used=allocated;
    if(om_policy && om_policy->split) {
        if(om_charge_run()) {
            /* The collector never reclaims pre-entry allocations. Idle
               compiler reservations stay charged to the preparation phase. */
            if(used<om_policy->run_base) return 0;
            used-=om_policy->run_base;
            reserved=0;
            limit=om_policy->run_limit;
        } else {
            used-=om_policy->suspended_bytes;
            limit=om_policy->build_limit;
        }
    }
    if(used>=limit || reserved>=limit-used) return 0;
    return limit-used-reserved;
}
static void om_memory_sample(size_t request) {
    if(!om_policy) return;
    if(request && om_policy->report) {
        ++om_policy->allocations;
        om_policy->allocated_bytes+=request;
    }
    size_t current=allocated-om_policy->suspended_bytes;
#ifdef OM_REUSE_LIBRARY
    current+=unit_reserved+readback_reserved;
#endif
    size_t *peak=&om_policy->build_peak;
    if(om_charge_run()) {
        if(current<om_policy->run_base) om_fail("E_INTERNAL","실행 메모리 기준점이 달라졌습니다.");
        current-=om_policy->run_base;
        peak=&om_policy->run_peak;
    }
    if(current>*peak) *peak=current;
}
static void om_memory_begin(void) {
    if(!om_policy) return;
    if(om_policy->executing) om_fail("E_INTERNAL","이전 실행의 메모리 정리가 끝나지 않았습니다.");
    om_policy->run_base=allocated;
    om_policy->executing=1;
    ++om_policy->runs;
#ifndef OMNIS_GENERATOR_EXPORT
    /* Reused frames live across samples. Charge the reservation once to
       the shared heap and include it in each separate run allowance. */
    if(om_region_reserved) {
        if(om_region_reserved>allocated) om_fail("E_INTERNAL","계산 구간의 예약 공간이 사라졌습니다.");
        if(om_policy->split && om_region_reserved>om_policy->run_limit)
            om_fail("E_RESOURCE","계산 구간의 예약 공간이 실행 메모리 예산을 넘었습니다 (--run-memory).");
        om_policy->run_base-=om_region_reserved;
        om_memory_sample(0);
    }
#endif
}
static const char *om_memory_reason(const char *legacy) {
    if(!om_policy || !om_policy->split) return legacy;
    if(om_policy->observing) return "검사 기록을 만들 준비 메모리가 부족합니다 (--build-memory).";
    return om_policy->executing?"프로그램 실행 메모리 예산을 넘었습니다 (--run-memory).":
                                "빌드·준비 메모리 예산을 넘었습니다 (--build-memory).";
}
#ifndef OMNIS_GENERATOR_EXPORT
/* In a batch, result copies outlive the case. Account for them before
   accepting another case, including when this was the last case. */
static void om_memory_finish_case(void) {
    if(!om_policy) return;
    om_policy->executing=0;
    om_policy->run_base=0;
    if(om_policy->split && (allocated>om_policy->build_limit ||
       retained_code_bytes+readback_reserved>om_policy->build_limit-allocated))
        om_fail("E_RESOURCE","검산 결과가 빌드·준비 메모리 예산을 넘었습니다 (--build-memory).");
    om_memory_sample(0);
}
#endif
