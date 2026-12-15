static void vu_rx_failure(RvEmit *e) {
    /* Keep the first close reason. No receiver yet is not permission
       to drop the error: a later receive must fail too. */
    vc_ld(e,T0,VC_CELL,VC_CLOSED);
    RV_OVER(RV_DIFFERENT,T0,0,
        rv_addi(e,VC_CHILD,VC_MATCH,0);
        rv_addi(e,T1,0,CH_FAILED);
        vc_shut(e,T1);
        vu_count(e,VU_ERRORS));
}

static void vu_emit_byte(RvEmit *e,int frame) {
    vc_ld(e,T1,frame,A1);
    rv_li(e,T0,VIRT_UART);
    virt_fence(e);
    rv_fields(e,FORM_S,0,0,0,T0,T1,0);
    virt_fence(e);
}

/* A ready transmitter accepts the byte within this send. If it is busy,
   park at the original request and let the shared interrupt finish it.
   Only one status read per attempt; no polling in the scheduler. */
static void vu_offer(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_addi(e,T0,VC_BASE,(vu_tx_slot(v)+1)*VC_STRIDE);
    RvLocal local=rv_when(e,RV_DIFFERENT,VC_CELL,T0);
    rv_li(e,T0,VIRT_UART);
    virt_fence(e);
    rv_i(e,3,VC_OWNER,4,T0,5);
    if(v->uart_in) {
        rv_i(e,19,T1,7,VC_OWNER,30);
        RV_OVER(RV_SAME,T1,0,
            rv_addi(e,VC_CELL,VC_CELL,-VC_STRIDE);
            vc_ld(e,VC_MATCH,VC_CELL,VC_RECV_WAIT);
            vu_rx_failure(e);
            rv_addi(e,VC_CELL,VC_CELL,VC_STRIDE));
    }
    rv_i(e,19,T1,7,VC_OWNER,32);
    RV_OVER(RV_DIFFERENT,T1,0,vc_park(e,VC_SEND_WAIT));
    vu_emit_byte(e,SP);
    vc_count(e,VC_HANDOFF);
    vc_count(e,VC_READ);
    vu_count(e,vu_tx_word(v,VU_BYTES));
    vc_constant(e,1,0);
    rv_here(e,&local);
}

/* Full-duplex UART. IRQ 10 is shared. Snapshot line status once: reading it
   can clear receive errors even when it was the transmitter that woke us. */
static void vu_transfer(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_li(e,T0,VIRT_UART);
    rv_fields(e,FORM_S,0,0,0,T0,0,1);
    virt_fence(e);
    rv_i(e,3,VC_OWNER,4,T0,5);
    if(v->uart_in) {
        vc_ld(e,VC_MATCH,VC_CELL,VC_RECV_WAIT);
        RV_OVER(RV_SAME,VC_MATCH,0,vu_waiter(e,VC_RECEIVER));
        rv_i(e,19,T2,7,VC_OWNER,30);
        RvLocal error=rv_when(e,RV_DIFFERENT,T2,0);
        RvLocal no_reader=rv_when(e,RV_SAME,VC_MATCH,0);
        rv_i(e,19,T1,7,VC_OWNER,1);
        RvLocal absent=rv_when(e,RV_SAME,T1,0);
        rv_li(e,T0,VIRT_UART);
        virt_fence(e);
        rv_i(e,3,T1,4,T0,0);
        vu_accept(e,VC_RECV_WAIT);
        RvLocal ok=rv_when(e,RV_SAME,0,0);
        rv_here(e,&error);
        vu_rx_failure(e);
        rv_here(e,&no_reader);
        rv_here(e,&absent);
        rv_here(e,&ok);
        rv_addi(e,VC_CELL,VC_CELL,VC_STRIDE);
    }
    /* Keep an already woken reader runnable if both directions complete.
       A sender is acknowledged only once its saved byte is in THR. */
    vc_ld(e,VC_MATCH,VC_CELL,VC_SEND_WAIT);
    RvLocal no_writer=rv_when(e,RV_SAME,VC_MATCH,0);
    vu_waiter(e,VC_SENDER);
    rv_i(e,19,T1,7,VC_OWNER,32);
    RvLocal busy=rv_when(e,RV_SAME,T1,0);
    vu_emit_byte(e,VC_MATCH);
    rv_addi(e,T1,0,1);
    vu_accept(e,VC_SEND_WAIT);
    rv_here(e,&busy);
    rv_here(e,&no_writer);
}

/* The raw wire is never a console. Use the ordinary formatter, but put
   diagnostics in monitor-owned RAM. Publish byte count after the data.
   Clobber only t0 and t1, like virt_tx. The newest 64 KiB survive wrap. */
static void vu_diagnostic(RvEmit *e) {
    virt_label(e,&e->boot->tx);
    rv_li(e,T0,VU_LOG);
    vc_ld(e,T1,T0,0);
    rv_i(e,19,T1,1,T1,48);
    rv_i(e,19,T1,5,T1,48);
    rv_r(e,0,0,T1,T1,T0);
    rv_fields(e,FORM_S,0,0,0,T1,VT_BYTE,8);
    vc_ld(e,T1,T0,0);
    rv_addi(e,T1,T1,1);
    vc_sd(e,T1,T0,0);
    rv_i(e,0x67,0,0,RA,0);
}
static void vu_sent(RvEmit *e) {
    virt_string(e,"OMNIS TX ");
    vc_ld(e,T0,VC_BASE,VC_STRIDE/8+vu_tx_word(e->boot->tasks,VU_BYTES));
    virt_hex(e,T0,16);
    virt_string(e,"\n");
}
