/* x27 through x31 are preserved across a list-mode root map walk. Active
   stack frames, iterators, deferred arguments, a draining scope's return
   value, finished roots and reachable ready tickets can each own a prefix. */
_Static_assert(VD_BASE+VD_CONTROL+VD_CACHE<=VL_BASE,"independent disk and list storage");
static void vl_collect(RvEmit *e);
#include "targets/virt/list_reserve.inc"
static void vl_seed(RvEmit *e) {
    rv_li(e,T0,VL_BASE);
    rv_li(e,T1,VL_DATA);
    vc_zero(e,T0,T1,8);
    rv_li(e,VL_CTRL,VL_BASE);
    rv_addi(e,T0,0,-1);
    vc_sd(e,T0,VL_CTRL,VL_FREE);
    if(e->boot->tasks->list_reserve) vb_seed(e);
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
    vl_count(e,VL_SCANS);
    int peers=e->boot->tasks->io->list_peers;
    if(peers) {
        vc_sd(e,0,VL_CTRL,VL_PEERS);
        vc_sd(e,0,VL_CTRL,VL_DUE);
    }
    vc_scan(e,VC_LIST);
    if(peers) {
        /* A peer may have stopped at a service request, fault or return.
           Do not grant a new user slice to the allocator ahead of it.
           Finish this atomic allocation, then take the ordinary timer path. */
        vc_ld(e,T0,VL_CTRL,VL_DUE);
        RV_OVER(RV_SAME,T0,0,
            rv_li(e,T0,VT_CMP);
            virt_fence(e);
            vc_sd(e,0,T0,0);
            virt_fence(e));
    }
    rv_i(e,19,T1,4,VC_LIVE,-1);
    if(e->boot->tasks->list_reserve) return;
    RV_OVER(RV_DIFFERENT,T1,0,rv_j(e,0,e->boot->tasks->io->list_limit));
    vc_sd(e,0,VL_CTRL,VL_NEXT);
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

    if(e->boot->tasks->list_reserve) vb_allocator(e);
    else {
        virt_label(e,&io->list_take);
        rv_li(e,VL_CTRL,VL_BASE);
        vc_ld(e,T1,VL_CTRL,VL_FREE);
        RvLocal free=rv_when(e,RV_DIFFERENT,T1,0);
        vl_collect(e);
        rv_here(e,&free);
    }
    /* Slots become free only during collection. Keep the unused suffix
       of the mask so that every bit is visited at most once per scan,
       still issuing the lowest available slot. */
    vc_ld(e,VL_HANDLE,VL_CTRL,VL_NEXT);
    int scan=e->pc;
    rv_i(e,19,T0,7,T1,1);
    rv_i(e,19,T1,5,T1,1);
    RV_OVER(RV_DIFFERENT,T0,0,
        rv_addi(e,VL_HANDLE,VL_HANDLE,1);
        rv_j(e,0,scan));
    rv_addi(e,T0,VL_HANDLE,1);
    vc_sd(e,T0,VL_CTRL,VL_NEXT);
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
    /* Only tasks with the same immutable VC_ROOT may share lists.
       Track whether this family has ever acquired a list buffer. */
    if(e->boot->tasks->count>1) {
        vg_bit(e,T1,T1);
        vc_ld(e,T0,VL_CTRL,VL_OWNERS);
        rv_r(e,6,0,T0,T0,T1);
        vc_sd(e,T0,VL_CTRL,VL_OWNERS);
    }
    rv_ld(e,T2,VT_PC);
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
/* MTIP is sampled only after making progress. Saving the context's
   private x0 word leaves the user's PC and arguments at the same ECALL.
   Dispatch checks cancellation before returning to that instruction.
   No VC_RETRY, second allocation or repeated source evaluation. */
static RvLocal vl_time_left(RvEmit *e) {
    vt_read(e,T0,0x344); /* mip */
    rv_i(e,19,T0,7,T0,128);
    return rv_when(e,RV_SAME,T0,0);
}
static void vl_pause(RvEmit *e,int left,int value,int counter) {
    rv_i(e,19,T0,1,left,6);
    rv_r(e,6,0,T0,T0,value);
    rv_sd(e,T0,VL_PENDING);
    if(e->boot->tasks->trace) {
        rv_li(e,VL_CTRL,VL_BASE);
        vl_count(e,counter);
    }
    rv_j(e,0,e->boot->tasks->select_next);
}
static void vl_copied(RvEmit *e,int remaining) {
    rv_r(e,0,32,T1,22,remaining);
    vc_ld(e,T0,VL_CTRL,VL_COPIED);
    rv_r(e,0,0,T0,T0,T1);
    vc_sd(e,T0,VL_CTRL,VL_COPIED);
}
static void vl_copy_body(RvEmit *e) {
    /* One shared body for all element widths. x28 returns to the site,
       x29 points into the old prefix, x30 holds its length and x31 the
       width shift. These survive allocation, including a root scan. */
    VirtIO *io=e->boot->tasks->io;
    virt_label(e,&io->list_copy);
    rv_addi(e,29,VL_ADDR,0);
    rv_addi(e,30,VL_SIZE,0);
    rv_ld(e,VL_HANDLE,VL_PENDING);
    RvLocal resume=rv_when(e,RV_DIFFERENT,VL_HANDLE,0);
    rv_j(e,RA,io->list_take);
    rv_addi(e,VL_SIZE,30,0);
    RvLocal empty=rv_when(e,RV_SAME,30,0);
    vl_count(e,VL_FORK);
    rv_addi(e,22,30,0);
    rv_addi(e,23,VL_ADDR,0);
    RvLocal fresh=rv_when(e,RV_SAME,0,0);

    rv_here(e,&resume);
    rv_sd(e,0,VL_PENDING);
    rv_li(e,VL_CTRL,VL_BASE);
    vl_meta(e,VL_CELL,VL_HANDLE);
    vl_address(e,VL_ADDR,VL_HANDLE);
    rv_addi(e,22,VL_HANDLE,0);
    vl_length(e,22);
    vc_ld(e,VL_HANDLE,VL_CELL,VL_KEY);
    rv_r(e,0,32,T0,VL_SIZE,22);
    rv_r(e,1,0,T0,T0,31);
    rv_r(e,0,0,29,29,T0);
    rv_r(e,0,0,23,VL_ADDR,T0);
    rv_here(e,&fresh);
    rv_r(e,1,0,30,22,31); /* remaining bytes */

    /* Distinct, page-aligned buffers. Do not read beyond the visible
       prefix, even when another task has since extended its tail. */
    int block=e->pc;
    rv_i(e,19,T0,3,30,64);
    RvLocal tail=rv_when(e,RV_DIFFERENT,T0,0);
    for(int k=0;k<8;k++) {
        vc_ld(e,T0,29,k);
        vc_sd(e,T0,23,k);
    }
    rv_addi(e,29,29,64);
    rv_addi(e,23,23,64);
    rv_addi(e,30,30,-64);
    RvLocal complete=rv_when(e,RV_SAME,30,0);
    rv_i(e,19,T0,7,30,511);
    /* The length need not be a multiple of 64. Ignore the tail here. */
    rv_i(e,19,T0,5,T0,6);
    RV_OVER(RV_SAME,T0,0,rv_j(e,0,block));
    RvLocal more=vl_time_left(e);
    rv_r(e,5,0,21,30,31);
    vl_copied(e,21);
    vl_pause(e,21,VL_HANDLE,VL_COPY_PAUSES);
    rv_here(e,&more);
    rv_j(e,0,block);

    rv_here(e,&tail);
    int word=e->pc;
    rv_i(e,19,T0,3,30,8);
    RvLocal bytes=rv_when(e,RV_DIFFERENT,T0,0);
    vc_ld(e,T0,29,0);
    vc_sd(e,T0,23,0);
    rv_addi(e,29,29,8);
    rv_addi(e,23,23,8);
    rv_addi(e,30,30,-8);
    rv_j(e,0,word);
    rv_here(e,&bytes);
    RvLocal aligned=rv_when(e,RV_SAME,30,0);
    int byte=e->pc;
    rv_i(e,3,T0,4,29,0);
    rv_fields(e,FORM_S,0,0,0,23,T0,0);
    rv_addi(e,29,29,1);
    rv_addi(e,23,23,1);
    rv_addi(e,30,30,-1);
    RV_OVER(RV_SAME,30,0,rv_j(e,0,byte));
    rv_here(e,&aligned);
    rv_here(e,&complete);
    vl_copied(e,0);
    rv_here(e,&empty);
    rv_i(e,0x67,0,0,28,0);
}
static void vl_copy(RvEmit *e,Type item) {
    rv_addi(e,31,0,vl_width(item));
    rv_j(e,28,e->boot->tasks->io->list_copy);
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
    int same=vl_equal(i);
    rv_addi(e,22,VL_SIZE,0);
    rv_addi(e,23,VL_ADDR,0);
    vl_lookup(e,t,A1);
    rv_addi(e,24,0,same);
    RvLocal unequal=rv_when(e,RV_DIFFERENT,VL_SIZE,22);
    RvLocal end=rv_when(e,RV_SAME,VL_SIZE,0);
    rv_ld(e,21,VL_PENDING);
    RvLocal fresh=rv_when(e,RV_SAME,21,0);
    rv_sd(e,0,VL_PENDING);
    rv_i(e,19,24,7,21,3);
    rv_i(e,19,VL_SIZE,5,21,6);
    rv_r(e,0,32,T0,22,VL_SIZE);
    rv_i(e,19,T0,1,T0,vl_width(item));
    rv_r(e,0,0,23,23,T0);
    rv_r(e,0,0,VL_ADDR,VL_ADDR,T0);
    rv_here(e,&fresh);
    RvLocal mismatch[8],finished={0};
    if(!unknown) {
        /* Equal encodings imply equal values for these flat scalars.
           Three-valued equality still needs to inspect every item. */
        int block=e->pc;
        rv_i(e,19,T0,3,VL_SIZE,64/step);
        RvLocal tail=rv_when(e,RV_DIFFERENT,T0,0);
        for(int k=0;k<8;k++) {
            vc_ld(e,T0,VL_ADDR,k);
            vc_ld(e,T1,23,k);
            mismatch[k]=rv_when(e,RV_DIFFERENT,T0,T1);
        }
        rv_addi(e,23,23,64);
        rv_addi(e,VL_ADDR,VL_ADDR,64);
        rv_addi(e,VL_SIZE,VL_SIZE,-64/step);
        finished=rv_when(e,RV_SAME,VL_SIZE,0);
        RvLocal more=vl_time_left(e);
        vl_pause(e,VL_SIZE,24,VL_COMPARE_PAUSES);
        rv_here(e,&more);
        rv_j(e,0,block);
        rv_here(e,&tail);
    }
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
    RvLocal complete=rv_when(e,RV_SAME,VL_SIZE,0);
    if(unknown) {
        rv_i(e,19,T0,7,VL_SIZE,31);
        RV_OVER(RV_SAME,T0,0,rv_j(e,0,loop));
        RvLocal more=vl_time_left(e);
        vl_pause(e,VL_SIZE,24,VL_COMPARE_PAUSES);
        rv_here(e,&more);
    }
    rv_j(e,0,loop);
    if(!unknown) rv_here(e,&finished);
    rv_here(e,&complete);
    rv_here(e,&end);
    vf_value(e,24,0);
    rv_here(e,&unequal);
    if(!unknown) for(int k=0;k<8;k++) rv_here(e,mismatch+k);
    rv_here(e,&different);
    rv_addi(e,T0,0,!same);
    vf_value(e,T0,0);
}
static void vl_request(RvEmit *e,VcSite *s,int (*comparisons)[3]) {
    CoreInst *i=s->op;
    Type t=s->list_field?s->list_field:vl_type(i),item=types[t].first;
    if(i->op==IR_MAKE_LIST) { vl_make(e,s,t); return; }
    /* Keep a distinct request PC and root map per field. Only the scan
       body is shared: lookup checks the exact type and pause/resume uses
       the calling task's PC. Equality, inequality and identity differ. */
    if(i->op==IR_BINARY && i->c!=EX_AT && i->c!=EX_APPEND) {
        int *body=&comparisons[t][i->c==EX_STRUCTURE_EQUAL?2:vl_equal(i)];
        if(*body) { rv_j(e,0,*body); return; }
        *body=e->pc;
    }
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
    virt_string(e,"\nOMNIS PAUSE");
    for(int k=VL_COPY_PAUSES;k<VL_NEXT;k++) {
        virt_string(e," ");
        vc_ld(e,T0,VL_CTRL,k);
        virt_hex(e,T0,16);
    }
    virt_string(e,"\nOMNIS SCAN ");
    vc_ld(e,T0,VL_CTRL,VL_RUNS);
    virt_hex(e,T0,16);
    virt_string(e,"\n");
    if(e->boot->tasks->list_reserve) vb_summary(e);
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
