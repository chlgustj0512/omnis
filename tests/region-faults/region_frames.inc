/* Build a separate negative-control runner. The ordinary executable has
   no runtime switch for these faults. Inject only after arming the guard. */
#define om_region_enter om_region_real_enter
#include "../../src/trace/region_frames.inc"
#undef om_region_enter
static void om_region_enter(const Value *args,int count) {
    /* Force the ordinary pre-entry collection, then the return collection,
       including nested values referenced only through the reserved list. */
    if(count==3 && (task_run->region.result || task_run->region.pool->capacity)) task_run->gc.next_bytes=gc_live_bytes();
    om_region_real_enter(args,count);
    /* A serial loop cannot satisfy this rendezvous. Only the first
       invocation on each of the two workers participates. */
    if(task_run!=&primary_tasks && !task_run->region.pool->completed &&
       GetEnvironmentVariableA("OMNIS_TEST_BLOCK_PAIR",NULL,0)) {
        static _Atomic unsigned entered;
        unsigned ticket=atomic_fetch_add(&entered,1)+1;
        ULONGLONG start=GetTickCount64();
        while(atomic_load(&entered)<2) {
            if(GetTickCount64()-start>5000) abort();
            Sleep(1);
        }
        if(ticket==2) fputs("paired\n",stderr);
        if(ticket>2) abort();
    }
    if(count==4 && task_run->region.result) task_run->region.pool->list_limit=0;
    if(count==4 && task_run->region.pool->capacity) --task_run->region.pool->capacity;
    /* Overflow takes the allocation refusal path before storage creation. */
    if(count==1) (void)om_alloc(task_run==&primary_tasks?1:SIZE_MAX);
    if(count==2) gc_collect();
}
