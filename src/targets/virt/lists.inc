/* x27 and x28 are preserved across a list-mode root map walk. Active
   stack frames, iterators, deferred arguments, a draining scope's return
   value, finished roots and reachable ready tickets can each own a prefix. */
_Static_assert(VD_BASE+VD_CONTROL+VD_CACHE<=VL_BASE,"independent disk and list storage");
static void vl_seed(RvEmit *e) {
    rv_li(e,T0,VL_BASE);
    rv_li(e,T1,VL_DATA);
    vc_zero(e,T0,T1,8);
    rv_li(e,VL_CTRL,VL_BASE);
    rv_addi(e,T0,0,-1);
    vc_sd(e,T0,VL_CTRL,VL_FREE);
}
static void vl_count(RvEmit *e,int slot) {
    vc_ld(e,T0,VL_CTRL,slot);
    rv_addi(e,T0,T0,1);
    vc_sd(e,T0,VL_CTRL,slot);
}
static void vl_address(RvEmit *e,int dest,int id) {
    rv_i(e,19,dest,7,id,63);
    rv_i(e,19,dest,1,dest,12+e->boot->tasks->io->list_shift);
    rv_li(e,T0,VL_DATA);
    rv_r(e,0,0,dest,dest,T0);
}
static void vl_collect(RvEmit *e) {
    int tickets=e->boot->tasks->io->tickets;
    vl_count(e,VL_SCANS);
    if(tickets) {
        vc_scan(e,VC_LIST_TICKETS);
        rv_addi(e,28,VC_LIVE,0);
    }
    vc_scan(e,VC_LIST);
    if(tickets) {
        rv_li(e,16,VW_BASE);
        int scan=e->pc;
        rv_i(e,19,T0,7,28,1);
        RvLocal unused=rv_when(e,RV_SAME,T0,0);
        vc_ld(e,T0,16,VW_READY);
        RV_OVER(RV_SAME,T0,0,vc_ld(e,VC_ID,16,VW_VALUE); vl_mark(e));
        rv_here(e,&unused);
        rv_i(e,19,28,5,28,1);
        rv_addi(e,16,16,64);
        RV_OVER(RV_SAME,28,0,rv_j(e,0,scan));
    }
    rv_i(e,19,T1,4,VC_LIVE,-1);
    RV_OVER(RV_DIFFERENT,T1,0,rv_j(e,0,e->boot->tasks->io->list_limit));
    vc_sd(e,T1,VL_CTRL,VL_FREE);
}
static void vl_allocator(RvEmit *e) {
    VirtIO *io=e->boot->tasks->io;
    virt_label(e,&io->list_limit);
    rv_addi(e,T0,0,RV_LIMIT);
    rv_sd(e,T0,VT_REASON);
    rv_ld(e,T0,VT_PC);
    rv_sd(e,T0,VT_AT);
    rv_addi(e,T0,0,VT_ERROR);
    rv_sd(e,T0,VT_DONE);
    rv_j(e,0,io->finish);

    virt_label(e,&io->list_take);
    rv_li(e,VL_CTRL,VL_BASE);
    vc_ld(e,T1,VL_CTRL,VL_FREE);
    RvLocal free=rv_when(e,RV_DIFFERENT,T1,0);
    vl_collect(e);
    rv_here(e,&free);
    rv_addi(e,VL_HANDLE,0,0);
    rv_addi(e,VC_MASK,0,1);
    int scan=e->pc;
    rv_r(e,7,0,T0,T1,VC_MASK);
    RV_OVER(RV_DIFFERENT,T0,0,
        rv_addi(e,VL_HANDLE,VL_HANDLE,1);
        rv_i(e,19,VC_MASK,1,VC_MASK,1);
        rv_j(e,0,scan));
    rv_r(e,4,0,T1,T1,VC_MASK);
    vc_sd(e,T1,VL_CTRL,VL_FREE);
    vl_count(e,VL_ALLOC);
    rv_i(e,19,T1,5,T0,29);
    RV_OVER(RV_SAME,T1,0,rv_j(e,0,io->list_limit));
    rv_i(e,19,T0,1,T0,19);
    rv_li(e,T1,VL_MAGIC);
    rv_r(e,6,0,T0,T0,T1);
    rv_r(e,6,0,VL_HANDLE,VL_HANDLE,T0);
    vl_meta(e,VL_CELL,VL_HANDLE);
    vl_address(e,VL_ADDR,VL_HANDLE);
    vc_sd(e,VL_HANDLE,VL_CELL,VL_KEY);
    rv_ld(e,T1,VC_ROOT);
    vc_sd(e,T1,VL_CELL,VL_ROOT);
    rv_i(e,0x67,0,0,RA,0);
}
static void vl_check(RvEmit *e,enum RvTest rel,int a,int b) {
    RV_OVER(rel,a,b,rv_j(e,0,e->boot->tasks->io->deny));
}
static void vl_lookup(RvEmit *e,Type t,int arg) {
    rv_ld(e,VL_HANDLE,arg);
    rv_addi(e,VL_SIZE,VL_HANDLE,0);
    vl_length(e,VL_SIZE);
    RvLocal empty=rv_when(e,RV_SAME,VL_HANDLE,0);
    vl_check(e,RV_DIFFERENT,VL_SIZE,0);
    vl_meta(e,VL_CELL,VL_HANDLE);
    vl_key(e,T1,VL_HANDLE);
    vc_ld(e,T0,VL_CELL,VL_KEY);
    vl_check(e,RV_SAME,T0,T1);
    vc_ld(e,T0,VL_CELL,VL_ROOT);
    rv_ld(e,T1,VC_ROOT);
    vl_check(e,RV_SAME,T0,T1);
    vc_ld(e,T0,VL_CELL,VL_TYPE);
    rv_li(e,T1,(unsigned)t);
    vl_check(e,RV_SAME,T0,T1);
    vc_ld(e,T0,VL_CELL,VL_USED);
    vl_check(e,RV_AT_LEAST,T0,VL_SIZE);
    vl_address(e,VL_ADDR,VL_HANDLE);
    rv_here(e,&empty);
}
static void vl_load(RvEmit *e,int dest,int base,Type item) {
    int shift=vl_width(item);
    int sign=fixed(item)&&!rv_unsigned(item);
    rv_i(e,3,dest,shift<3&&!sign?shift+4:shift,base,0);
}
static void vl_store(RvEmit *e,int reg,int base,Type item) {
    rv_fields(e,FORM_S,0,0,vl_width(item),base,reg,0);
}
static void vl_publish(RvEmit *e,Type t) {
    rv_li(e,T0,(unsigned)t);
    vc_sd(e,T0,VL_CELL,VL_TYPE);
    vc_sd(e,VL_SIZE,VL_CELL,VL_USED);
    vc_ld(e,VL_HANDLE,VL_CELL,VL_KEY);
    rv_i(e,19,T0,1,VL_SIZE,6);
    rv_r(e,6,0,VL_HANDLE,VL_HANDLE,T0);
    vf_value(e,VL_HANDLE,0);
}
static void vl_copy(RvEmit *e,Type item) {
    /* x29 and x30 survive the allocation and any root scan. A0 still
       contains the old prefix, so its slot cannot be collected. */
    rv_addi(e,29,VL_ADDR,0);
    rv_addi(e,30,VL_SIZE,0);
    rv_j(e,RA,e->boot->tasks->io->list_take);
    rv_addi(e,VL_SIZE,30,0);
    RvLocal empty=rv_when(e,RV_SAME,30,0);
    vl_count(e,VL_FORK);
    vc_ld(e,T0,VL_CTRL,VL_COPIED);
    rv_r(e,0,0,T0,T0,30);
    vc_sd(e,T0,VL_CTRL,VL_COPIED);
    rv_addi(e,31,VL_ADDR,0);
    int step=1<<vl_width(item);
    int copy=e->pc;
    vl_load(e,T0,29,item);
    vl_store(e,T0,31,item);
    rv_addi(e,29,29,step);
    rv_addi(e,31,31,step);
    rv_addi(e,30,30,-1);
    RV_OVER(RV_SAME,30,0,rv_j(e,0,copy));
    rv_here(e,&empty);
}
static void vl_make(RvEmit *e,VcSite *s,Type t) {
    Type item=types[t].first;
    int n=s->op->a;
    core_require(s->data>0 && n>0 && s->data+n<=254);
    rv_j(e,RA,e->boot->tasks->io->list_take);
    vr_private(e,16,SP);
    rv_ld(e,17,SP);
    vl_check(e,RV_AT_LEAST,17,16);
    rv_li(e,T0,RV_RAM_SIZE-8*(s->data+n));
    rv_r(e,0,0,16,16,T0);
    vl_check(e,RV_AT_LEAST,16,17);
    rv_i(e,19,T0,7,17,7);
    vl_check(e,RV_SAME,T0,0);
    rv_addi(e,17,17,s->data*8);
    rv_addi(e,16,VL_ADDR,0);
    rv_addi(e,VL_SIZE,0,n);
    rv_addi(e,21,0,n);
    int literal=e->pc;
    vc_ld(e,T0,17,0);
    vl_store(e,T0,16,item);
    rv_addi(e,17,17,8);
    rv_addi(e,16,16,1<<vl_width(item));
    rv_addi(e,21,21,-1);
    RV_OVER(RV_SAME,21,0,rv_j(e,0,literal));
    vl_publish(e,t);
}
static void vl_compare(RvEmit *e,CoreInst *i,Type t) {
    Type item=types[t].first;
    int step=1<<vl_width(item);
    int unknown=item==TY_LOGIC && i->c!=EX_STRUCTURE_EQUAL;
    int same=i->c==EX_STRUCTURE_EQUAL || equal(i->primitive,"=");
    rv_addi(e,22,VL_SIZE,0);
    rv_addi(e,23,VL_ADDR,0);
    vl_lookup(e,t,A1);
    rv_addi(e,24,0,same);
    RvLocal unequal=rv_when(e,RV_DIFFERENT,VL_SIZE,22);
    RvLocal end=rv_when(e,RV_SAME,VL_SIZE,0);
    int loop=e->pc;
    vl_load(e,T0,VL_ADDR,item);
    vl_load(e,T1,23,item);
    RvLocal next={0},known={0};
    if(unknown) {
        rv_r(e,6,0,21,T0,T1);
        rv_i(e,19,21,7,21,2);
        known=rv_when(e,RV_SAME,21,0);
        rv_addi(e,24,0,LOGIC_UNKNOWN);
        next=rv_when(e,RV_SAME,0,0);
        rv_here(e,&known);
    }
    RvLocal different=rv_when(e,RV_DIFFERENT,T0,T1);
    if(unknown) rv_here(e,&next);
    rv_addi(e,23,23,step);
    rv_addi(e,VL_ADDR,VL_ADDR,step);
    rv_addi(e,VL_SIZE,VL_SIZE,-1);
    RV_OVER(RV_SAME,VL_SIZE,0,rv_j(e,0,loop));
    rv_here(e,&end);
    vf_value(e,24,0);
    rv_here(e,&unequal);
    rv_here(e,&different);
    rv_addi(e,T0,0,!same);
    vf_value(e,T0,0);
}
static void vl_request(RvEmit *e,VcSite *s) {
    CoreInst *i=s->op;
    Type t=vl_type(i),item=types[t].first;
    if(i->op==IR_MAKE_LIST) { vl_make(e,s,t); return; }
    vl_lookup(e,t,A0);
    if(i->op==IR_PUT || (i->op==IR_BINARY && i->c==EX_APPEND)) {
        rv_li(e,T0,VL_MAX);
        RV_OVER(RV_DIFFERENT,T0,VL_SIZE,rv_j(e,0,e->boot->tasks->io->list_limit));
        RvLocal fresh=rv_when(e,RV_SAME,VL_HANDLE,0);
        vc_ld(e,T0,VL_CELL,VL_USED);
        RvLocal fork=rv_when(e,RV_DIFFERENT,T0,VL_SIZE);
        rv_li(e,VL_CTRL,VL_BASE);
        vl_count(e,VL_EXTEND);
        RvLocal write=rv_when(e,RV_SAME,0,0);
        rv_here(e,&fresh);
        rv_here(e,&fork);
        vl_copy(e,item);
        rv_here(e,&write);
        rv_i(e,19,T1,1,VL_SIZE,vl_width(item));
        rv_r(e,0,0,T1,T1,VL_ADDR);
        rv_ld(e,T0,A1);
        vl_store(e,T0,T1,item);
        rv_addi(e,VL_SIZE,VL_SIZE,1);
        vl_publish(e,t);
    } else if(i->op==IR_ITER_NEXT || i->op==IR_LIST_REPLACE ||
              (i->op==IR_BINARY && i->c==EX_AT)) {
        /* Lists are one-based. Zero, negatives and out-of-range indices
           all return the distinct none variant, without allocating. */
        rv_ld(e,T0,A1);
        rv_addi(e,T0,T0,-1);
        rv_r(e,3,0,T1,T0,VL_SIZE);
        if(i->op==IR_ITER_NEXT) vl_check(e,RV_DIFFERENT,T1,0);
        else RV_OVER(RV_DIFFERENT,T1,0,vf_value(e,0,1));
        if(i->op==IR_LIST_REPLACE) vl_copy(e,item);
        rv_ld(e,T0,A1);
        rv_addi(e,T0,T0,-1);
        rv_i(e,19,T0,1,T0,vl_width(item));
        rv_r(e,0,0,T1,T0,VL_ADDR);
        if(i->op==IR_LIST_REPLACE) {
            rv_ld(e,T0,A0+2);
            vl_store(e,T0,T1,item);
            vl_publish(e,t);
        } else {
            vl_load(e,T0,T1,item);
            vf_value(e,T0,0);
        }
    } else vl_compare(e,i,t);
}

static void vl_summary(RvEmit *e) {
    virt_string(e,"OMNIS LIST");
    rv_li(e,VL_CTRL,VL_BASE);
    for(int k=VL_ALLOC;k<VL_END;k++) {
        virt_string(e," ");
        vc_ld(e,T0,VL_CTRL,k);
        virt_hex(e,T0,16);
    }
    virt_string(e,"\n");
}
/* Root results are rendered as values, never as a pool reference. */
static void vl_report(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->io->list_report);
    virt_string(e," ");
    for(int k=0;k<v->count;k++) {
        Type t=core_functions[v->roots[k]].result;
        if(!vl_result(t)) continue;
        while(types[t].family==F_RESULT) t=types[t].first;
        Type item=types[t].first;
        rv_addi(e,T0,0,k+1);
        RvLocal other=rv_when(e,RV_DIFFERENT,16,T0);
        vl_lookup(e,t,A0);
        virt_hex(e,VL_SIZE,4);
        RvLocal empty=rv_when(e,RV_SAME,VL_SIZE,0);
        int loop=e->pc;
        virt_string(e," ");
        vl_load(e,T0,VL_ADDR,item);
        virt_hex(e,T0,16);
        rv_addi(e,VL_ADDR,VL_ADDR,1<<vl_width(item));
        rv_addi(e,VL_SIZE,VL_SIZE,-1);
        RV_OVER(RV_SAME,VL_SIZE,0,rv_j(e,0,loop));
        rv_here(e,&empty);
        rv_j(e,0,v->io->list_printed);
        rv_here(e,&other);
    }
    rv_j(e,0,v->fatal);
}
