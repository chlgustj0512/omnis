/* Build a separate negative-control runner. The ordinary executable has
   no runtime switch for these faults. Inject only after arming the guard. */
#define om_region_enter om_region_real_enter
#include "../../src/trace/region_frames.inc"
#undef om_region_enter
static void om_region_enter(const Value *args,int count) {
    om_region_real_enter(args,count);
    if(count==1) (void)om_alloc(1);
    if(count==2) gc_collect();
}
