/* Single hart, QEMU virt's default PLIC and 16550. The board owns the
   sender of direct channel zero. Only the monitor touches these registers.
   All other channels keep the ordinary serial and grant checks. */
enum {
    VU_IRQ=10, VU_MEIE=1<<11, VU_PLIC=0x0c000000, VU_ENABLE=VU_PLIC+0x2000,
    VU_CONTEXT=VU_PLIC+0x200000, VU_CLAIM=VU_CONTEXT+4,
    VU_BYTES=VC_CELL_END, VU_INTERRUPTS, VU_IDLE, VU_ERRORS
};
_Static_assert((VU_ERRORS+1)*8<=VC_STRIDE,"device counters in reserved cell");
#define VU_INPUT (VC_GLOBAL+VC_STRIDE)

static void vu_contract(CoreFunction *f) {
    location(f->source);
    if(f->params!=1 || types[f->locals[0]].family!=F_CHANNEL_RX ||
       !virt_byte(types[f->locals[0]].first))
        om_fail("E_VIRT_UART","--uart-in 함수에는 연결.수신끝<무부호정수<8>> 입력 하나가 필요합니다.");
}
static void vu_write(RvEmit *e,int addr,int value) {
    rv_li(e,T0,(unsigned)addr);
    rv_addi(e,T1,0,value);
    rv_fields(e,FORM_S,0,0,2,T0,T1,0); /* SW */
}
static void vu_seed(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    int k=v->uart_in-1;
    Type rx=core_functions[v->roots[k]].locals[0];
    rv_li(e,SP,vt_context(k));
    rv_li(e,VC_BASE,VC_GLOBAL);
    rv_addi(e,VC_CELL,VC_BASE,VC_STRIDE);
    rv_li(e,T0,(unsigned)types[rx].first); vc_sd(e,T0,VC_CELL,VC_ELEMENT);
    vc_sd(e,SP,VC_CELL,VC_FAMILY);
    rv_addi(e,T0,0,1);
    vc_sd(e,T0,VC_CELL,VC_DIRECT);
    vc_sd(e,T0,VC_BASE,VC_USED);
    rv_sd(e,T0,VC_RX); rv_sd(e,T0,VC_TX);
    rv_li(e,T0,UINT64_C(1)<<62); /* initial token, serial zero, slot zero */
    vc_sd(e,T0,VC_CELL,VC_TOKEN); rv_sd(e,T0,A0);

    rv_li(e,T0,VIRT_UART);
    rv_fields(e,FORM_S,0,0,0,T0,0,1); /* IER off, never discard early data */
    vu_write(e,VU_PLIC+4*VU_IRQ,1);
    vu_write(e,VU_CONTEXT,0);
    vu_write(e,VU_ENABLE,1<<VU_IRQ);
    virt_fence(e);
}

/* Recompute the interrupt enable after parking, closing or cancellation.
   No waiting reader means no device read and no interrupt storm. */
static void vu_listen(RvEmit *e) {
    rv_li(e,T0,VU_INPUT);
    vc_ld(e,T1,T0,VC_RECV_WAIT);
    rv_r(e,3,0,T1,0,T1); /* unsigned 0 < waiter */
    rv_li(e,T0,VIRT_UART);
    rv_fields(e,FORM_S,0,0,0,T0,T1,1);
    virt_fence(e);
}
static void vu_count(RvEmit *e,int field) {
    vc_count(e,VC_STRIDE/8+field);
}

/* Called with global interrupts masked, from an interrupted user or WFI.
   Claim before reading, complete even a stale notification. Return the
   woken task in VC_CHILD, or zero. Never overwrite the interrupted frame. */
static void vu_claim(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->claim);
    rv_addi(e,VC_CHILD,0,0);
    rv_li(e,T0,VU_CLAIM);
    virt_fence(e);
    rv_i(e,3,T1,2,T0,0);
    RvLocal empty=rv_when(e,RV_SAME,T1,0);
    rv_addi(e,T0,0,VU_IRQ);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->fatal));
    virt_fence(e);
    rv_li(e,VC_BASE,VC_GLOBAL);
    rv_addi(e,VC_CELL,VC_BASE,VC_STRIDE);
    vc_ld(e,VC_MATCH,VC_CELL,VC_RECV_WAIT);
    RvLocal stale=rv_when(e,RV_SAME,VC_MATCH,0);
    vc_ld(e,T0,VC_MATCH,VT_DONE);
    rv_addi(e,T1,0,VC_SLEEP);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->fatal));
    vc_ld(e,T0,VC_MATCH,A0);
    vc_ld(e,T1,VC_CELL,VC_TOKEN);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->fatal));
    vc_ld(e,T0,VC_MATCH,VC_SERIAL);
    vc_ld(e,T1,VC_CELL,VC_RECEIVER);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->fatal));
    rv_li(e,T0,VIRT_UART);
    rv_i(e,3,T1,4,T0,5);
    rv_i(e,19,T2,7,T1,30);
    RvLocal error=rv_when(e,RV_DIFFERENT,T2,0);
    rv_i(e,19,T1,7,T1,1);
    RvLocal absent=rv_when(e,RV_SAME,T1,0);
    rv_fields(e,FORM_S,0,0,0,T0,0,1);
    virt_fence(e);
    rv_i(e,3,T1,4,T0,0); /* RBR. Zero and 255 are ordinary bytes. */
    rv_addi(e,VC_CHILD,VC_MATCH,0);
    vc_sd(e,T1,VC_CHILD,A0);
    vc_sd(e,0,VC_CHILD,VT_FLAG);
    vc_sd(e,0,VC_CHILD,VC_RETRY);
    vc_advance(e,VC_CHILD);
    vc_wake(e,VC_RECV_WAIT);
    vc_count(e,VC_HANDOFF);
    vc_count(e,VC_READ);
    vu_count(e,VU_BYTES);
    RvLocal ok=rv_when(e,RV_SAME,0,0);
    rv_here(e,&error);
    rv_fields(e,FORM_S,0,0,0,T0,0,1);
    rv_addi(e,VC_CHILD,VC_MATCH,0);
    rv_addi(e,T1,0,CH_FAILED);
    vc_shut(e,T1); /* retry the parked receive through the closed path */
    vu_count(e,VU_ERRORS);
    rv_here(e,&ok);
    rv_here(e,&absent);
    rv_here(e,&stale);
    virt_fence(e);
    vu_write(e,VU_CLAIM,VU_IRQ);
    virt_fence(e);
    rv_here(e,&empty);
    rv_i(e,0x67,0,0,RA,0);
}

/* Only a real external waiter can keep an otherwise quiet system alive.
   mie.MEIE stays set but mstatus.MIE stays clear, so no trap can land
   between the last check and WFI. A spurious return simply retries. */
static void vu_idle(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_li(e,VC_BASE,VC_GLOBAL);
    rv_addi(e,VC_CELL,VC_BASE,VC_STRIDE);
    vc_ld(e,T0,VC_CELL,VC_RECV_WAIT);
    RvLocal deadlock=rv_when(e,RV_SAME,T0,0);
    if(v->trace) {
        vc_ld(e,T1,VC_CELL,VU_IDLE);
        RV_OVER(RV_DIFFERENT,T1,0,virt_string(e,"OMNIS UART IDLE\n"));
    }
    vu_count(e,VU_IDLE);
    rv_li(e,T0,VU_MEIE);
    vt_write(e,VT_IE,T0);
    int wait=e->pc;
    vt_system(e,0x105);
    rv_j(e,RA,v->claim);
    RV_OVER(RV_DIFFERENT,VC_CHILD,0,rv_j(e,0,wait));
    rv_addi(e,SP,VC_CHILD,0);
    rv_j(e,0,v->dispatch);
    rv_here(e,&deadlock);
}
static void vu_summary(RvEmit *e) {
    virt_string(e,"OMNIS UART");
    for(int k=VU_BYTES;k<=VU_ERRORS;k++) {
        virt_string(e," ");
        vc_ld(e,T0,VC_BASE,VC_STRIDE/8+k);
        virt_hex(e,T0,16);
    }
    virt_string(e,"\n");
}
