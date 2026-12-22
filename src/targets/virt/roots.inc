/* Private, immutable table in the monitor image. Sorted 16-byte records:
   [PC, register mask, frame bytes | slot count << 16, slot list address].
   A low bit of one denotes a caller's return PC, never a timer PC. ECALL
   and ECALL+4 share local slots but have different argument/result roots. */
static void vc_table(RvEmit *e) {
    VirtIO *io=e->boot->tasks->io;
    virt_label(e,&io->table);
    int data=io->table+16*io->entries;
    unsigned previous=0;
    for(VcRoots *r=io->roots;r;r=r->next) {
        int call=r->op->op==IR_CALL;
        for(int k=0;k<(call?1:2);k++) {
            unsigned key=VIRT_BASE+(unsigned)r->pc+call+4*k;
            if(e->code) core_require(key>previous);
            previous=key;
            rv_word(e,key);
            rv_word(e,k?r->after:r->before);
            rv_word(e,(unsigned)r->frame|((unsigned)(k?r->after_count:r->count)<<16));
            rv_word(e,VIRT_BASE+(unsigned)data);
        }
        data+=(r->count+3)&~3;
    }
    core_require(e->pc==io->table+16*io->entries);
    for(VcRoots *r=io->roots;r;r=r->next) {
        for(int j=0;j<r->count;j+=4) {
            uint32_t word=0;
            for(int k=0;k<4 && j+k<r->count;k++) {
                unsigned slot=r->slots[j+k];
                core_require(slot>0 && slot*8<(unsigned)r->frame);
                word|=slot<<(8*k);
            }
            rv_word(e,word);
        }
    }
    core_require(e->pc==data);
    io->table_bytes=data-io->table;
}

/* Only table addresses originate in the monitor. User PCs and saved
   return addresses are lookup keys, never dereferenced. The stack window
   was checked before entry. Each matched frame must fit before any read. */
static void vc_mark_task(RvEmit *e,int ticket) {
    VirtTasks *v=e->boot->tasks;
    enum { KEY=3, TABLE=4, LO=8, HI=9, MID=10, ROW=11, NEXT=12, LIST=13, LEFT=14 };
    vt_address(e,TABLE,v->io->table);
    vc_ld(e,KEY,VC_FRAME,VT_PC);
    int frame=e->pc;
    rv_addi(e,LO,0,0);
    rv_li(e,HI,(unsigned)v->io->entries);
    int search=e->pc;
    RvLocal missing=rv_when(e,RV_SAME,LO,HI);
    rv_r(e,0,0,MID,LO,HI);
    rv_i(e,19,MID,5,MID,1);
    rv_i(e,19,ROW,1,MID,4);
    rv_r(e,0,0,ROW,ROW,TABLE);
    rv_i(e,3,T0,6,ROW,0); /* lwu */
    RvLocal hit=rv_when(e,RV_SAME,T0,KEY);
    RV_OVER(RV_AT_LEAST,T0,KEY,rv_addi(e,LO,MID,1); rv_j(e,0,search));
    rv_addi(e,HI,MID,0);
    rv_j(e,0,search);

    rv_here(e,&hit);
    int matched=e->pc;
    rv_i(e,3,NEXT,5,ROW,8); /* lhu */
    rv_r(e,0,0,NEXT,NEXT,VC_POS);
    RvLocal fits=rv_when(e,RV_AT_LEAST,VC_TOP,NEXT);
    rv_here(e,&missing);
    int fallback=e->pc;
    /* A timer may stop in the middle of any instruction sequence. Rescan
       the original snapshot, including argument registers of unstarted tasks. */
    rv_addi(e,VC_POS,VC_FRAME,8);
    rv_addi(e,VC_STOP,VC_FRAME,8*VT_PC);
    vc_mark_words(e,VC_STOP,ticket);
    /* A timer may interrupt between popping the callee and restoring
       its high return words. The outgoing arguments still have a live
       caller frame. Only the return can be solely in private scratch. */
    if(ticket==VC_LIST && v->io->list_peers && v->io->return_refs) {
        rv_r(e,0,32,VC_POS,VC_TOP,VC_SIZE);
        rv_li(e,LEFT,v->io->return_refs);
        int lane=e->pc;
        rv_i(e,19,T0,7,LEFT,1);
        RV_OVER(RV_SAME,T0,0,vc_ld(e,VC_ID,VC_POS,0); vl_mark(e));
        rv_addi(e,VC_POS,VC_POS,8);
        rv_i(e,19,LEFT,5,LEFT,1);
        RV_OVER(RV_SAME,LEFT,0,rv_j(e,0,lane));
    }
    vc_ld(e,VC_POS,VC_FRAME,SP);
    RV_OVER(RV_SAME,VC_POS,VC_TOP,vc_mark_words(e,VC_TOP,ticket));
    RvLocal scanned=rv_when(e,RV_SAME,0,0);

    rv_here(e,&fits);
    rv_i(e,3,LEFT,6,ROW,4);
    rv_addi(e,LIST,VC_FRAME,0);
    RvLocal no_regs=rv_when(e,RV_SAME,LEFT,0);
    int reg=e->pc;
    rv_i(e,19,T0,7,LEFT,1);
    RV_OVER(RV_SAME,T0,0,vc_ld(e,VC_ID,LIST,0); vc_mark_value(e,ticket));
    rv_addi(e,LIST,LIST,8);
    rv_i(e,19,LEFT,5,LEFT,1);
    RV_OVER(RV_SAME,LEFT,0,rv_j(e,0,reg));
    rv_here(e,&no_regs);

    rv_i(e,3,LEFT,5,ROW,10);
    rv_i(e,3,LIST,6,ROW,12);
    RvLocal no_slots=rv_when(e,RV_SAME,LEFT,0);
    int slot=e->pc;
    if(ticket==VC_LIST && v->io->list_peers) {
        rv_i(e,19,T0,7,LEFT,7);
        RV_OVER(RV_DIFFERENT,T0,0,vg_checkpoint(e));
    }
    rv_i(e,3,T0,4,LIST,0); /* lbu */
    rv_i(e,19,T0,1,T0,3);
    rv_r(e,0,0,T0,T0,VC_POS);
    vc_ld(e,VC_ID,T0,0);
    vc_mark_value(e,ticket);
    rv_addi(e,LIST,LIST,1);
    rv_addi(e,LEFT,LEFT,-1);
    RV_OVER(RV_SAME,LEFT,0,rv_j(e,0,slot));
    rv_here(e,&no_slots);

    vc_ld(e,KEY,VC_POS,0);
    rv_addi(e,VC_POS,NEXT,0);
    RV_OVER(RV_SAME,VC_POS,VC_TOP,
        if(ticket==VC_LIST && v->io->list_peers) vg_checkpoint(e);
        rv_i(e,19,KEY,6,KEY,1);
        if(ticket==VC_LIST) {
            /* Consecutive recursive frames can share a return PC,
               but must each pass bounds checks and mark their slots. */
            rv_i(e,3,T0,6,ROW,0);
            RV_OVER(RV_DIFFERENT,T0,KEY,rv_j(e,0,matched));
        }
        rv_j(e,0,frame));
    vt_address(e,T0,v->complete);
    RV_OVER(RV_SAME,KEY,T0,rv_j(e,0,fallback));
    rv_here(e,&scanned);
}
