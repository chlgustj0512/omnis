/* One UART, two independent direct channels. Monitor code alone sees
   the registers. The RX channel, if present, always precedes TX. */
enum {
    VU_IRQ=10, VU_MEIE=1<<11, VU_PLIC=0x0c000000, VU_ENABLE=VU_PLIC+0x2000,
    VU_CONTEXT=VU_PLIC+0x200000, VU_CLAIM=VU_CONTEXT+4,
    VU_BYTES=VC_CELL_END, VU_INTERRUPTS, VU_IDLE, VU_ERRORS
};
_Static_assert((VU_ERRORS+1)*8<=VC_STRIDE,"device counters in reserved cell");
#define VU_INPUT (VC_GLOBAL+VC_STRIDE)
#define VU_LOG_SIZE (1u<<16)
#define VU_LOG (VIRT_STACK-VU_LOG_SIZE-8)
static int vu_tx_slot(const VirtTasks *v) { return !!v->uart_in; }
static int vu_tx_word(const VirtTasks *v,int field) { return vu_tx_slot(v)*(VC_STRIDE/8)+field; }

static void vu_contract(CoreFunction *f,int input,int output) {
    location(f->source);
    /* A count mismatch concerns the whole entry. For a matching count
       choose the first incompatible endpoint in the declared order. */
    if(f->params==input+output) {
        int slot=0;
        for(;slot<f->params;slot++) {
            Type type=f->locals[slot];
            if(types[type].family!=(slot<input?F_CHANNEL_RX:F_CHANNEL_TX) ||
               !virt_byte(types[type].first)) break;
        }
        if(slot==f->params) return;
        rv_input_location(f,slot);
    }
    if(input && output)
        om_fail("E_VIRT_UART","--uart-io 함수에는 무부호정수<8>의 수신끝과 송신끝을 순서대로 지정하세요.");
    if(output) om_fail("E_VIRT_UART","--uart-out 함수에는 연결.송신끝<무부호정수<8>> 입력 하나가 필요합니다.");
    om_fail("E_VIRT_UART","--uart-in 함수에는 연결.수신끝<무부호정수<8>> 입력 하나가 필요합니다.");
}
static void vu_write(RvEmit *e,int addr,int value) {
    rv_li(e,T0,(unsigned)addr);
    rv_addi(e,T1,0,value);
    rv_fields(e,FORM_S,0,0,2,T0,T1,0); /* SW */
}
static void vu_seed(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    for(int index=0;index<vt_wires(v);index++) {
        int rx=v->uart_in && !index;
        int k=(rx?v->uart_in:v->uart_out)-1;
        int arg=!rx && v->uart_in==v->uart_out;
        Type t=core_functions[v->roots[k]].locals[arg];
        rv_li(e,SP,vt_context(k));
        rv_li(e,VC_BASE,VC_GLOBAL);
        rv_addi(e,VC_CELL,VC_BASE,(index+1)*VC_STRIDE);
        rv_li(e,T0,(unsigned)types[t].first); vc_sd(e,T0,VC_CELL,VC_ELEMENT);
        vc_sd(e,SP,VC_CELL,VC_FAMILY);
        rv_addi(e,T0,0,1);
        vc_sd(e,T0,VC_CELL,VC_DIRECT);
        if(index) rv_addi(e,T0,0,2);
        vc_sd(e,T0,VC_BASE,VC_USED);
        if(rx) rv_sd(e,T0,VC_RX);
        /* Receivers may derive senders. The device owns the input sender.
           A transmit-only grant never gives receive rights on either wire. */
        if(arg) rv_addi(e,T0,0,3);
        rv_sd(e,T0,VC_TX);
        rv_li(e,T0,(UINT64_C(1)<<62) | (unsigned)index*65);
        vc_sd(e,T0,VC_CELL,VC_TOKEN); rv_sd(e,T0,A0+arg);
    }
    if(v->uart_out) {
        rv_li(e,T0,VU_LOG);
        vc_sd(e,0,T0,0);
    }
    rv_li(e,T0,VIRT_UART);
    rv_fields(e,FORM_S,0,0,0,T0,0,1); /* IER off, never discard early data */
    vu_write(e,VU_PLIC+4*VU_IRQ,1);
    vu_write(e,VU_CONTEXT,0);
    vu_write(e,VU_ENABLE,1<<VU_IRQ);
    virt_fence(e);
}

/* Recompute the interrupt enable after parking, closing or cancellation.
   Arm each direction only for a real waiter. */
static void vu_listen(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_li(e,T0,VU_INPUT);
    if(v->uart_in) {
        vc_ld(e,T1,T0,VC_RECV_WAIT);
        rv_r(e,3,0,T1,0,T1); /* unsigned 0 < waiter */
    } else rv_addi(e,T1,0,0);
    if(v->uart_out) {
        vc_ld(e,T2,T0,vu_tx_word(v,VC_SEND_WAIT));
        RV_OVER(RV_SAME,T2,0,rv_addi(e,T1,T1,2));
    }
    rv_li(e,T0,VIRT_UART);
    rv_fields(e,FORM_S,0,0,0,T0,T1,1);
    virt_fence(e);
}
static void vu_count(RvEmit *e,int field) {
    vc_count(e,VC_STRIDE/8+field);
}

static void vu_waiter(RvEmit *e,int owner) {
    VirtTasks *v=e->boot->tasks;
    vc_ld(e,T0,VC_MATCH,VT_DONE);
    rv_addi(e,T1,0,VC_SLEEP);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->fatal));
    vc_ld(e,T0,VC_MATCH,A0);
    vc_ld(e,T1,VC_CELL,VC_TOKEN);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->fatal));
    vc_ld(e,T0,VC_MATCH,VC_SERIAL);
    vc_ld(e,T1,VC_CELL,owner);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->fatal));
}
static void vu_accept(RvEmit *e,int side) {
    rv_addi(e,VC_CHILD,VC_MATCH,0);
    vc_sd(e,T1,VC_CHILD,A0);
    vc_sd(e,0,VC_CHILD,VT_FLAG);
    vc_sd(e,0,VC_CHILD,VC_RETRY);
    vc_advance(e,VC_CHILD);
    vc_wake(e,side);
    vc_count(e,VC_HANDOFF);
    vc_count(e,VC_READ);
    vu_count(e,side==VC_RECV_WAIT?VU_BYTES:vu_tx_word(e->boot->tasks,VU_BYTES));
}
static void vu_receive(RvEmit *e) {
    vc_ld(e,VC_MATCH,VC_CELL,VC_RECV_WAIT);
    RvLocal stale=rv_when(e,RV_SAME,VC_MATCH,0);
    vu_waiter(e,VC_RECEIVER);
    rv_li(e,T0,VIRT_UART);
    rv_i(e,3,T1,4,T0,5);
    rv_i(e,19,T2,7,T1,30);
    RvLocal error=rv_when(e,RV_DIFFERENT,T2,0);
    rv_i(e,19,T1,7,T1,1);
    RvLocal absent=rv_when(e,RV_SAME,T1,0);
    rv_fields(e,FORM_S,0,0,0,T0,0,1);
    virt_fence(e);
    rv_i(e,3,T1,4,T0,0); /* RBR. Zero and 255 are ordinary bytes. */
    vu_accept(e,VC_RECV_WAIT);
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
}

#include "targets/virt/output.inc"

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
    if(v->uart_out) vu_transfer(e);
    else vu_receive(e);
    virt_fence(e);
    vu_write(e,VU_CLAIM,VU_IRQ);
    virt_fence(e);
    if(v->uart_out) vu_listen(e);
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
    if(v->uart_in) vc_ld(e,T0,VC_CELL,VC_RECV_WAIT);
    else rv_addi(e,T0,0,0);
    if(v->uart_out) {
        vc_ld(e,T1,VC_CELL,vu_tx_word(v,VC_SEND_WAIT));
        rv_r(e,6,0,T0,T0,T1);
    }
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
