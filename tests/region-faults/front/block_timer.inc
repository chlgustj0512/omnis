/* Only the separate fault runner sees this include. Elapse five 100-tick
   periods in the first callback, then resume immediately at every release. */
#define block_time real_block_time
#include "../../../src/compiler/front/block_timer.inc"
#undef block_time
static uint64_t block_time(BlockClock *clock,uint64_t target) {
    if(!clock->timer) {
        /* Before any call frame exists, exercise the broader block guard. */
        if(task_run->region.pool->repeat) {
            if(task_run->region.pool->repeat->input==1) (void)om_alloc(1);
            else gc_collect();
        }
        return real_block_time(clock,target);
    }
    static unsigned calls;
    static uint64_t tick;
    if(++calls==3) tick=500;
    if(target>tick) tick=target;
    return tick;
}
