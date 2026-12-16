/* The collector owns the only hart. During a long scan a fully marked
   peer may run private user instructions up to its next trap. No service
   is committed until the snapshot is complete. Unscanned stacks, the
   allocator and the task currently being visited cannot run. */
#define VG_BASE (VL_BASE+3072)
_Static_assert(VL_BASE+128+32*VC_CAP<=VG_BASE && VG_BASE+32*8<=VL_DATA &&
               VT_STRIDE==512 && VT_MAX_TASKS<=64, "collector save area");
static void vt_timer(RvEmit *e);
static void vt_window(RvEmit *e);

/* Context addresses are monitor-owned, 512 bytes apart. Low six bits
   of address >> 9 distinguish every slot, including across wrap. */
static void vg_bit(RvEmit *e,int dest,int address) {
    rv_i(e,19,T0,5,address,9);
    rv_addi(e,dest,0,1);
    rv_r(e,1,0,dest,dest,T0);
}
static void vg_admit(RvEmit *e) {
    VirtIO *io=e->boot->tasks->io;
    vc_ld(e,T1,VC_FRAME,VT_DONE);
    const int checks[]={VC_RETRY,VL_PENDING,VS_EXIT,VW_CANCEL};
    for(int k=0;k<4;k++) {
        if(k==2 && !io->scopes) continue;
        if(k==3 && !io->scopes && !io->cancels) continue;
        vc_ld(e,T0,VC_FRAME,checks[k]);
        rv_r(e,6,0,T1,T1,T0);
    }
    RV_OVER(RV_DIFFERENT,T1,0,
        vg_bit(e,T1,VC_FRAME);
        vc_ld(e,T0,VL_CTRL,VL_PEERS);
        rv_r(e,6,0,T0,T0,T1);
        vc_sd(e,T0,VL_CTRL,VL_PEERS));
}

/* x7 is scratch only at these explicit boundaries. Never suspend
   while marking a value or dereferencing a ticket. */
static void vg_checkpoint(RvEmit *e) {
    vt_read(e,T0,0x344); /* mip */
    rv_i(e,19,T0,7,T0,128);
    RV_OVER(RV_SAME,T0,0,
        vc_ld(e,T0,VL_CTRL,VL_PEERS);
        RV_OVER(RV_SAME,T0,0,rv_j(e,T2,e->boot->tasks->io->list_lend)));
}

/* Executed after the common trap entry has saved every user register
   and the exact PC. A non-timer trap stays at the offending instruction
   until normal dispatch, including ECALLs, returns and checked errors. */
static void vg_intercept(RvEmit *e) {
    /* A peer is admitted only with an empty private pending word.
       Ordinary partial copies and comparisons are always nonnegative. */
    rv_ld(e,T1,VL_PENDING);
    RV_OVER(RV_AT_LEAST,T1,0,rv_j(e,0,e->boot->tasks->io->list_back));
}

static void vg_scheduler(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->io->list_lend);
    rv_li(e,T1,VG_BASE);
    for(int r=1;r<32;r++) if(r!=T0 && r!=T1) vc_sd(e,r,T1,r);
    /* Start after the requester, stop before the frame being walked.
       The marked prefix of this ring is immutable for one round. */
    RvLocal start=rv_when(e,RV_SAME,0,0);

    virt_label(e,&v->io->list_back);
    rv_sd(e,0,VL_PENDING);
    rv_li(e,VL_CTRL,VL_BASE);
    vt_read(e,T0,VT_CAUSE);
    rv_li(e,T1,UINT64_C(0x8000000000000007));
    RvLocal deferred=rv_when(e,RV_DIFFERENT,T0,T1);
    rv_ld(e,T0,VT_TICKS); rv_addi(e,T0,T0,1); rv_sd(e,T0,VT_TICKS);
    rv_ld(e,T0,VT_SWITCHES); rv_addi(e,T0,T0,1); rv_sd(e,T0,VT_SWITCHES);
    RvLocal tick=rv_when(e,RV_SAME,0,0);
    rv_here(e,&deferred);
    vc_sd(e,SP,VL_CTRL,VL_DUE);
    /* Do not retry a parked instruction on subsequent rounds. An external
       IRQ is still pending. Leave it for the ordinary interrupt path. */
    if(vt_serial(v)) {
        rv_i(e,19,T1,5,T0,63);
        RV_OVER(RV_SAME,T1,0,vc_sd(e,0,VL_CTRL,VL_PEERS));
    }
    vg_bit(e,T1,SP);
    rv_i(e,19,T1,4,T1,-1);
    vc_ld(e,T0,VL_CTRL,VL_PEERS);
    rv_r(e,7,0,T0,T0,T1);
    vc_sd(e,T0,VL_CTRL,VL_PEERS);
    rv_here(e,&tick);
    rv_li(e,T1,VG_BASE);
    vc_ld(e,VC_FRAME,T1,VC_FRAME);
    rv_here(e,&start);
    int advance=e->pc;
    rv_ld(e,SP,VT_NEXT);
    RvLocal done=rv_when(e,RV_SAME,SP,VC_FRAME);
    vg_bit(e,T1,SP);
    vc_ld(e,T0,VL_CTRL,VL_PEERS);
    rv_r(e,7,0,T0,T0,T1);
    RV_OVER(RV_DIFFERENT,T0,0,rv_j(e,0,advance));
    if(v->trace) {
        vc_ld(e,T0,VL_CTRL,VL_RUNS);
        rv_addi(e,T0,T0,1);
        vc_sd(e,T0,VL_CTRL,VL_RUNS);
    }
    rv_addi(e,T0,0,-1);
    rv_sd(e,T0,VL_PENDING);
    rv_j(e,0,v->dispatch);

    rv_here(e,&done);
    rv_li(e,T1,VG_BASE);
    vc_ld(e,SP,T1,SP);
    /* Restore the requesting task's memory window before its eventual
       direct return through vf_value. Keep traps masked in machine mode. */
    vt_window(e);
    vt_timer(e);
    rv_addi(e,T0,0,8);
    vt_write(e,VT_CAUSE,T0);
    rv_li(e,T1,VG_BASE);
    for(int r=1;r<32;r++) if(r!=T0 && r!=T1 && r!=SP) vc_ld(e,r,T1,r);
    rv_i(e,0x67,0,0,T2,0);
}
