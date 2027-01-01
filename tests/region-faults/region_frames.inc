/* Build a separate negative-control runner. The ordinary executable has
   no runtime switch for these faults. Inject only after arming the guard. */
#define om_region_enter om_region_real_enter
#include "../../src/trace/region_frames.inc"
#undef om_region_enter
static void om_region_enter(const Value *args,int count) {
    /* Force the ordinary pre-entry collection, then the return collection,
       including nested values referenced only through the reserved list. */
    if(count==3 && (om_region_result || om_region_pool.capacity)) task_run->gc.next_bytes=gc_live_bytes();
    om_region_real_enter(args,count);
    if(count==4 && om_region_result) om_region_limit=0;
    if(count==4 && om_region_pool.capacity) --om_region_pool.capacity;
    if(count==1) (void)om_alloc(1);
    if(count==2) gc_collect();
}
