/* Optional observations for one synchronous file fold. No per-chunk log or
   managed allocations. Collection time is a subset of callback time. */
static struct {
    int enabled,unbox,last_phase;
    size_t growth_limit; /* optional upper bound on growth before the next safe point */
    uint64_t frequency, begin, last_read, start, read, step, finish, worst, worst_chunk;
    uint64_t instructions, collection, longest_collection, prior_collection;
    uint64_t last_chunk, last_chunk_ticks;
} fold_usage;

static uint64_t fold_clock(void) {
    LARGE_INTEGER now;
    if(!QueryPerformanceCounter(&now)||now.QuadPart<0)
        om_fail("E_CLOCK","실행 시간을 읽을 수 없습니다.");
    return (uint64_t)now.QuadPart;
}
static uint64_t fold_elapsed(uint64_t begin) {
    uint64_t end=fold_clock();
    if(end<begin) om_fail("E_CLOCK","실행 시간이 거꾸로 갔습니다.");
    return end-begin;
}
static void fold_measure(void) {
    LARGE_INTEGER freq;
    if(!QueryPerformanceFrequency(&freq)||freq.QuadPart<=0)
        om_fail("E_CLOCK","시계 주파수를 읽을 수 없습니다.");
    fold_usage.enabled=1;
    fold_usage.frequency=(uint64_t)freq.QuadPart;
}
static void fold_gc_elapsed(uint64_t begin) {
    uint64_t ticks=fold_elapsed(begin);
    fold_usage.collection+=ticks;
    if(ticks>fold_usage.longest_collection) fold_usage.longest_collection=ticks;
}
