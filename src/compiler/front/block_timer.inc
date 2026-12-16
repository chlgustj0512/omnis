/* No worker owns the device clock. A wake-up at tick T accounts for every
   scheduled arrival up to T, even if Windows never ran this process between. */
typedef struct {
    uint64_t frequency, origin;
    int high_resolution;
    HANDLE timer;
} BlockClock;
static HANDLE block_timer_handle;
static void block_clock_cleanup(void) {
    if(block_timer_handle) CloseHandle(block_timer_handle);
}
static BlockClock block_clock(int timed) {
    fold_measure();
    BlockClock c={.frequency=fold_usage.frequency};
    if(timed) {
        if(atexit(block_clock_cleanup)) om_fail("E_CLOCK","입력 시계 정리를 등록할 수 없습니다.");
        block_timer_handle=c.timer=pace_timer(&c.high_resolution);
        if(!c.timer) om_fail("E_CLOCK","입력 시계를 준비하지 못했습니다.");
    }
    c.origin=fold_clock();
    return c;
}
static uint64_t block_time(BlockClock *c,uint64_t target) {
    for(;;) {
        uint64_t now=fold_elapsed(c->origin);
        if(now>=target) return now;
        if(!pace_arm(c->timer,target-now,c->frequency) ||
           WaitForSingleObject(c->timer,INFINITE)!=WAIT_OBJECT_0)
            om_fail("E_CLOCK","입력 시각까지 기다릴 수 없습니다.");
    }
}
static void block_close(BlockClock *c) {
    block_timer_handle=NULL;
    if(c->timer&&!CloseHandle(c->timer)) om_fail("E_CLOCK","입력 시계를 닫을 수 없습니다.");
}
