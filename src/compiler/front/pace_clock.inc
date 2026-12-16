static uint64_t fold_byte_count(const char *text) {
    uint64_t n=0;
    for(;*text;++text) {
        if(*text<'0'||*text>'9'||n>(UINT32_MAX-(unsigned)(*text-'0'))/10u)
            om_fail("E_ARGUMENT","크기는 1~4294967295 범위의 정수로 지정하세요.");
        n=n*10+(unsigned)(*text-'0');
    }
    if(!n) om_fail("E_ARGUMENT","0보다 큰 정수가 필요합니다.");
    return n;
}

/* File delivery and simulated device arrivals share the very same absolute
   boundaries. Check the largest product, including the final deadline. */
static void pace_validate(uint64_t count,uint64_t frequency,uint64_t rate) {
    if(frequency>UINT64_MAX/10000001||rate>frequency*FOLD_CHUNK_BYTES)
        om_fail("E_CLOCK","이 시계로 조각의 도착 간격을 표현할 수 없습니다.");
    if(count>UINT64_MAX/FOLD_CHUNK_BYTES/frequency)
        om_fail("E_RESOURCE","주기별 기록을 준비할 수 없습니다. 더 짧은 입력을 지정하세요.");
}
static uint64_t pace_boundary(uint64_t index,uint64_t frequency,uint64_t rate) {
    return index*FOLD_CHUNK_BYTES*frequency/rate;
}
static HANDLE pace_timer(int *high_resolution) {
    HANDLE timer=CreateWaitableTimerExW(NULL,NULL,CREATE_WAITABLE_TIMER_HIGH_RESOLUTION,TIMER_ALL_ACCESS);
    *high_resolution=timer!=NULL;
    return timer?timer:CreateWaitableTimerW(NULL,FALSE,NULL);
}
static int pace_arm(HANDLE timer,uint64_t delay,uint64_t frequency) {
    if(delay>frequency) delay=frequency;
    LARGE_INTEGER due;
    due.QuadPart=-(LONGLONG)((delay*10000000+frequency-1)/frequency);
    return SetWaitableTimer(timer,&due,0,NULL,NULL,FALSE)!=0;
}
