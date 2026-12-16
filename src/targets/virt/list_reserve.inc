/* Capacity, not handles, is reserved. At every service boundary
   sum(remaining per task) == promised <= available == popcount(free).
   A claimed physical slot still goes through the usual allocator and
   remains live through prefixes, ready receipts and partial copies. */
#define VB_BASE (VL_BASE+128+32*VC_CAP)
enum { VB_GRANTED, VB_SPENT, VB_RETURNED, VB_DENIED, VB_CREDIT };
enum { VB_STATS=11, VB_ROW=9, VB_COUNT=10 };
_Static_assert((int)VT_LIST_CAP==(int)VC_CAP && VT_STRIDE==512 &&
               VB_BASE+8*(VB_CREDIT+VT_MAX_TASKS)<=VG_BASE, "list reservation table");

static void vb_seed(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_li(e,VB_STATS,VB_BASE);
    rv_addi(e,T0,0,VC_CAP);
    vc_sd(e,T0,VL_CTRL,VL_AVAILABLE);
    rv_addi(e,T0,0,v->list_initial);
    vc_sd(e,T0,VL_CTRL,VL_PROMISED);
    if(v->trace) vc_sd(e,T0,VB_STATS,VB_GRANTED);
    rv_addi(e,T0,0,v->list_reserve);
    for(int k=0;k<v->count;k++) if(v->list_writers[v->roots[k]])
        vc_sd(e,T0,VB_STATS,VB_CREDIT+k);
}
static void vb_stat(RvEmit *e,int slot,int amount) {
    if(!e->boot->tasks->trace) return;
    vc_ld(e,T0,VB_STATS,slot);
    if(amount) rv_addi(e,T0,T0,amount);
    else rv_r(e,0,0,T0,T0,VB_COUNT);
    vc_sd(e,T0,VB_STATS,slot);
}
static void vb_row(RvEmit *e,int task) {
    rv_li(e,VB_STATS,VB_BASE);
    rv_li(e,T0,VT_CONTEXT);
    rv_r(e,0,32,T0,task,T0);
    rv_i(e,19,T0,5,T0,6); /* (task - first) / 512 * 8 */
    rv_r(e,0,0,VB_ROW,VB_STATS,T0);
    vc_ld(e,VB_COUNT,VB_ROW,VB_CREDIT);
}

/* Unlike ordinary exhaustion, an early scan can start with a nonempty
   shifted free mask. Never let a conservative match of an old serial
   take a known free slot out of the pool. Recount only on this path. */
static void vb_refresh(RvEmit *e) {
    vc_ld(e,T0,VL_CTRL,VL_FREE);
    vc_ld(e,VB_COUNT,VL_CTRL,VL_NEXT);
    rv_r(e,1,0,T0,T0,VB_COUNT);
    rv_r(e,6,0,T1,T1,T0);
    vc_sd(e,T1,VL_CTRL,VL_FREE);
    vc_sd(e,0,VL_CTRL,VL_NEXT);
    rv_addi(e,VB_COUNT,0,0);
    RvLocal empty=rv_when(e,RV_SAME,T1,0);
    int bit=e->pc;
    rv_addi(e,T0,T1,-1);
    rv_r(e,7,0,T1,T1,T0);
    rv_addi(e,VB_COUNT,VB_COUNT,1);
    RV_OVER(RV_SAME,T1,0,rv_j(e,0,bit));
    rv_here(e,&empty);
    vc_sd(e,VB_COUNT,VL_CTRL,VL_AVAILABLE);
    rv_i(e,0x67,0,0,RA,0);
}

/* Check both storage and the remaining non-wrapping serial space.
   A scan may lend user slices but cannot service another allocation or
   spawn. Preserve the caller's link across that one shared subroutine. */
static void vb_ensure(RvEmit *e,int spawn) {
    VirtTasks *v=e->boot->tasks;
    int n=spawn?v->list_reserve:1;
    vc_ld(e,T1,VL_CTRL,VL_PROMISED);
    rv_addi(e,T1,T1,n);
    /* Even a perfect collection cannot reclaim outstanding promises. */
    rv_i(e,19,T0,3,T1,VC_CAP+1);
    RvLocal over=rv_when(e,RV_SAME,T0,0);
    vc_ld(e,T0,VL_CTRL,VL_ALLOC);
    rv_r(e,0,0,T0,T0,T1);
    rv_i(e,19,T0,5,T0,29);
    RvLocal wrap=rv_when(e,RV_DIFFERENT,T0,0);
    vc_ld(e,T0,VL_CTRL,VL_AVAILABLE);
    RvLocal ready=rv_when(e,RV_AT_LEAST,T0,T1);
    vc_sd(e,RA,VL_CTRL,VL_LINK);
    rv_j(e,RA,v->io->list_refresh);
    vc_ld(e,RA,VL_CTRL,VL_LINK);
    vc_ld(e,T1,VL_CTRL,VL_PROMISED);
    rv_addi(e,T1,T1,n);
    RvLocal found=rv_when(e,RV_AT_LEAST,VB_COUNT,T1);
    rv_here(e,&wrap);
    rv_here(e,&over);
    if(spawn) {
        if(v->trace) rv_li(e,VB_STATS,VB_BASE);
        vb_stat(e,VB_DENIED,1);
        vc_failure(e,0);
    } else rv_j(e,0,v->io->list_limit);
    rv_here(e,&found);
    rv_here(e,&ready);
}

/* Commit only after ticket, endpoint and physical context checks pass.
   x27 is still the new context index, x13..15 hold grants. */
static void vb_grant(RvEmit *e) {
    int n=e->boot->tasks->list_reserve;
    rv_li(e,VB_STATS,VB_BASE);
    rv_i(e,19,VB_ROW,1,27,3);
    rv_r(e,0,0,VB_ROW,VB_ROW,VB_STATS);
    rv_addi(e,T0,0,n);
    vc_sd(e,T0,VB_ROW,VB_CREDIT);
    rv_li(e,T1,VL_BASE);
    vc_ld(e,T0,T1,VL_PROMISED);
    rv_addi(e,T0,T0,n);
    vc_sd(e,T0,T1,VL_PROMISED);
    vb_stat(e,VB_GRANTED,n);
}
static void vb_release(RvEmit *e,int task) {
    vb_row(e,task);
    RV_OVER(RV_SAME,VB_COUNT,0,
        vc_sd(e,0,VB_ROW,VB_CREDIT);
        rv_li(e,T1,VL_BASE);
        vc_ld(e,T0,T1,VL_PROMISED);
        rv_r(e,0,32,T0,T0,VB_COUNT);
        vc_sd(e,T0,T1,VL_PROMISED);
        vb_stat(e,VB_RETURNED,0));
}

static void vb_allocator(RvEmit *e) {
    VirtIO *io=e->boot->tasks->io;
    virt_label(e,&io->list_refresh);
    vl_collect(e);
    vb_refresh(e);

    virt_label(e,&io->list_admit);
    rv_li(e,VL_CTRL,VL_BASE);
    vb_ensure(e,1);
    rv_i(e,0x67,0,0,RA,0);

    virt_label(e,&io->list_take);
    rv_li(e,VL_CTRL,VL_BASE);
    vb_row(e,SP);
    RvLocal shared=rv_when(e,RV_SAME,VB_COUNT,0);
    rv_addi(e,VB_COUNT,VB_COUNT,-1);
    vc_sd(e,VB_COUNT,VB_ROW,VB_CREDIT);
    vc_ld(e,T0,VL_CTRL,VL_PROMISED);
    rv_addi(e,T0,T0,-1);
    vc_sd(e,T0,VL_CTRL,VL_PROMISED);
    vb_stat(e,VB_SPENT,1);
    RvLocal paid=rv_when(e,RV_SAME,0,0);
    rv_here(e,&shared);
    vb_ensure(e,0);
    rv_here(e,&paid);
    vc_ld(e,T0,VL_CTRL,VL_AVAILABLE);
    rv_addi(e,T0,T0,-1);
    vc_sd(e,T0,VL_CTRL,VL_AVAILABLE);
    vc_ld(e,T1,VL_CTRL,VL_FREE);
    RV_OVER(RV_DIFFERENT,T1,0,rv_j(e,0,e->boot->tasks->fatal));
}

static void vb_summary(RvEmit *e) {
    virt_string(e,"OMNIS RESERVE");
    rv_li(e,VB_STATS,VB_BASE);
    for(int k=VB_GRANTED;k<VB_CREDIT;k++) {
        virt_string(e," ");
        vc_ld(e,T0,VB_STATS,k);
        virt_hex(e,T0,16);
    }
    virt_string(e," ");
    vc_ld(e,T0,VL_CTRL,VL_PROMISED);
    virt_hex(e,T0,16);
    virt_string(e,"\n");
}
