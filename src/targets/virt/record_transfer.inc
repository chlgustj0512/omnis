/* Only the single-hart monitor publishes data. Copy the high words before
   setting FULL / READY or waking a receiver. Scratch addresses come from
   monitor-owned task contexts. Table indexes come from checked tokens. */
enum { VR_SRC=28, VR_DST=29, VR_COUNT=30 };
_Static_assert(VT_STRIDE==512 && RV_RAM_SIZE==(1u<<17) &&
               VI_END+VC_CAP*8*(2*VR_EXTRA+1)<=VU_LOG,"record storage");
static unsigned vr_tickets(const VirtIO *io) { return VI_END+8u*VC_CAP*io->channel_extra; }
static unsigned vr_ticket_stride(const VirtIO *io) { return io->ticket_extra?8u*(1+io->ticket_extra):0; }

static void vr_private(RvEmit *e,int dest,int ctx) {
    rv_li(e,T0,VT_CONTEXT);
    rv_r(e,0,32,dest,ctx,T0);
    rv_i(e,19,dest,1,dest,17-9);
    rv_li(e,T0,VIRT_STACK);
    rv_r(e,0,0,dest,dest,T0);
}
static void vr_cell(RvEmit *e,int dest,int ticket) {
    VirtIO *io=e->boot->tasks->io;
    unsigned stride=ticket?vr_ticket_stride(io):8u*io->channel_extra;
    core_require(stride>0);
    rv_i(e,19,dest,7,VC_ID,VC_CAP-1);
    rv_addi(e,T0,0,(int)stride);
    rv_r(e,0,1,dest,dest,T0);
    rv_li(e,T0,ticket?vr_tickets(io):VI_END);
    rv_r(e,0,0,dest,dest,T0);
}
static void vr_copy_words(RvEmit *e) {
    int loop=e->pc;
    vc_ld(e,T0,VR_SRC,0);
    vc_sd(e,T0,VR_DST,0);
    rv_addi(e,VR_SRC,VR_SRC,8);
    rv_addi(e,VR_DST,VR_DST,8);
    rv_addi(e,VR_COUNT,VR_COUNT,-1);
    RV_OVER(RV_SAME,VR_COUNT,0,rv_j(e,0,loop));
}
static void vr_spawn(RvEmit *e,CoreFunction *child) {
    int n=vr_arguments(e->boot->tasks->io,child,NULL);
    if(!n) return;
    vr_private(e,VR_SRC,SP);
    vr_private(e,VR_DST,VC_CHILD);
    rv_addi(e,VR_COUNT,0,n);
    vr_copy_words(e);
}
enum { VR_SEND,VR_DIRECT,VR_TAKE };
static void vr_channel(RvEmit *e,int op) {
    VirtIO *io=e->boot->tasks->io;
    if(!(op==VR_DIRECT?io->direct_extra:io->channel_extra)) return;
    RvLocal single=rv_when(e,RV_SAME,VR_COUNT,0);
    rv_addi(e,T0,0,op==VR_DIRECT?io->direct_extra:io->channel_extra);
    RV_OVER(RV_AT_LEAST,T0,VR_COUNT,rv_j(e,0,e->boot->tasks->fatal));
    if(op==VR_TAKE) vr_cell(e,VR_SRC,0);
    else vr_private(e,VR_SRC,SP);
    if(op==VR_SEND) vr_cell(e,VR_DST,0);
    else vr_private(e,VR_DST,op==VR_DIRECT?VC_CHILD:SP);
    vr_copy_words(e);
    rv_here(e,&single);
}
static void vr_issue(RvEmit *e,Type t) {
    VirtIO *io=e->boot->tasks->io;
    if(!io->ticket_extra) return;
    int extra=vr_extra(io,types[t].first);
    core_require(extra<=io->ticket_extra);
    vr_cell(e,VR_DST,1);
    rv_addi(e,T0,0,extra);
    vc_sd(e,T0,VR_DST,0);
}
static void vr_ticket(RvEmit *e,int publish) {
    if(!e->boot->tasks->io->ticket_extra) return;
    /* Do not inspect an absent result or overwrite the caller's scratch
       with obsolete bytes after cancellation, failure or a limit. */
    vc_ld(e,T0,VC_CELL,VW_FLAG);
    RvLocal failed=rv_when(e,RV_DIFFERENT,T0,0);
    int cell=publish?VR_DST:VR_SRC;
    vr_cell(e,cell,1);
    vc_ld(e,VR_COUNT,cell,0);
    RvLocal single=rv_when(e,RV_SAME,VR_COUNT,0);
    rv_addi(e,cell,cell,8);
    vr_private(e,publish?VR_SRC:VR_DST,SP);
    vr_copy_words(e);
    rv_here(e,&single);
    rv_here(e,&failed);
}
/* Leading words in descending order, then the original low 16 hex digits.
   Only successful roots with a wide return type reach their own range. */
static void vr_prefix(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    if(!v->io || v->io->max_bits<=64) return;
    for(int k=0;k<v->count;k++) {
        int n=vr_extra(v->io,core_functions[v->roots[k]].result);
        if(!n) continue;
        rv_addi(e,T0,0,k+1);
        RvLocal other=rv_when(e,RV_DIFFERENT,16,T0);
        rv_li(e,VR_SRC,vt_stack(k));
        rv_addi(e,VR_DST,VR_SRC,n*8);
        int loop=e->pc;
        rv_addi(e,VR_DST,VR_DST,-8);
        vc_ld(e,T0,VR_DST,0);
        virt_hex(e,T0,16);
        RV_OVER(RV_SAME,VR_DST,VR_SRC,rv_j(e,0,loop));
        rv_here(e,&other);
    }
}
