static void vl_length(RvEmit *e,int reg) { vr_slice(e,reg,6,VL_COUNT,0); }

static void vl_ecall(RvEmit *e,CoreInst *i) {
    VirtIO *io=e->boot->tasks->io;
    VcSite *site=io->cursor;
    core_require(site && site->op==i);
    if(e->code) core_require(site->address==e->pc);
    else site->address=e->pc;
    io->cursor=site->next;
    vc_record(e,i,e->pc);
    rv_i(e,115,0,0,0,0);
}

/* Compare presence after both operands have run. Two present values
   still need their payloads checked, including two empty lists. */
static RvLocal vl_presence(RvEmit *e,CoreInst *i,int base) {
    RvLocal done={0};
    int flag=e->layout->shadow+e->operands+base;
    rv_ld(e,T0,flag);
    rv_ld(e,T1,flag+1);
    rv_r(e,6,0,A0,T0,T1);
    RV_OVER(RV_SAME,A0,0,
        rv_r(e,4,0,A0,T0,T1);
        if(types[types[i->a].first].family==F_OPTION) rv_r(e,3,0,A0,0,A0);
        if(vl_equal(i)) rv_i(e,19,A0,4,A0,1);
        done=rv_when(e,RV_SAME,0,0));
    return done;
}

/* The packed scalar comparison includes every embedded presence bit.
   A definite difference settles the whole expression. Otherwise keep
   the partial truth in x13, preserved by a list ECALL and task switches. */
static void vl_record_compare(RvEmit *e,CoreInst *i,VrWord *w,int base) {
    enum { PARTIAL=13 };
    VirtIO *io=e->boot->tasks->io;
    int same=vl_equal(i),n=0;
    RvLocal done[VR_WORDS+2];
    if(w->options) done[n++]=vl_presence(e,i,base);
    vr_compare_many(e,io->words+w->leaf,base,same);
    rv_addi(e,A0,T0,0);
    /* Without a list producer every handle is zero. Options can still
       differ, which the scalar pass has already accounted for. */
    if(io->lists) {
        rv_addi(e,T1,0,!same);
        done[n++]=rv_when(e,RV_SAME,A0,T1);
        rv_addi(e,PARTIAL,A0,0);
        for(int lane=0;lane<VR_WORDS;lane++) if(w->refs&(1u<<lane)) {
            core_require(io->cursor && io->cursor->list_field==w->lists[lane]);
            vr_get(e,A0,base,lane);
            vr_get(e,A1,base+1,lane);
            vl_ecall(e,i);
            rv_addi(e,T1,0,!same);
            done[n++]=rv_when(e,RV_SAME,A0,T1);
            if(i->type==TY_LOGIC) {
                rv_addi(e,T1,0,LOGIC_UNKNOWN);
                RV_OVER(RV_DIFFERENT,A0,T1,rv_addi(e,PARTIAL,A0,0));
            }
        }
        rv_addi(e,A0,PARTIAL,0);
    }
    while(n) rv_here(e,&done[--n]);
    rv_set(e,base,A0);
}

/* ECALL returns at the original timer deadline. No expression, including
   an element of a literal, is evaluated a second time. */
static int vl_instruction(RvEmit *e,CoreInst *i,int h) {
    VirtIO *io=e->boot->tasks->io;
    CoreFunction *f=core_functions+(e->layout-e->functions);
    if((i->op==IR_LIST||i->op==IR_MAKE_LIST) && vl_list(i->type) &&
       (i->op==IR_LIST||!i->a)) {
        rv_set(e,h,0);
        return 1;
    }
    if(i->op==IR_UNARY && i->b==EX_LENGTH && vl_list(i->a)) {
        rv_get(e,T0,h-1);
        vl_length(e,T0);
        rv_set(e,h-1,T0);
        return 1;
    }
    if(i->op==IR_ITER_INIT && vl_list(i->type)) {
        rv_get(e,T0,h-1);
        rv_sd(e,T0,1+f->slots+i->a);
        rv_sd(e,0,vl_position(e,f,i->a));
        return 1;
    }
    if(!vl_site(i)) return 0;
    VcSite *site=io->cursor;
    int base=h-vl_arguments(i);
    core_require(site && site->op==i && base>=0);
    int optional=i->op==IR_BINARY && types[i->a].family==F_OPTION;
    RvLocal done={0};
    if(optional) done=vl_presence(e,i,base);
    if(i->op==IR_MAKE_LIST) {
        /* The verifier knows the exact offsets and element count. Spill
           only the register prefix. The monitor checks the stack window. */
        core_require(site->data==e->operands+base);
        for(int j=base;j<h && j<4;j++) rv_sd(e,VREG+j,e->operands+j);
    } else if(i->op==IR_ITER_NEXT) {
        int slot=1+f->slots+i->a,idx=vl_position(e,f,i->a);
        rv_ld(e,A0,slot);
        rv_ld(e,A1,idx);
        rv_addi(e,T0,A0,0);
        vl_length(e,T0);
        RV_OVER(RV_DIFFERENT,T0,A1,rv_sd(e,0,slot); rv_goto(e,i->c));
        rv_addi(e,A1,A1,1);
        rv_sd(e,A1,idx);
    } else {
        for(int j=0;j<h-base;j++) rv_get(e,A0+j,base+j);
    }
    vl_ecall(e,i);
    if(optional) rv_here(e,&done);
    if(i->op==IR_ITER_NEXT) rv_sd(e,A0,1+i->b);
    else {
        rv_set(e,base,A0);
        if(rv_checked(i->type)) rv_sd(e,12,e->layout->shadow+e->operands+base);
    }
    return 1;
}
