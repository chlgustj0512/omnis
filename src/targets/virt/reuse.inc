/* The scheduler walks physical slots in address order. Reusing a child never
   changes this order or the root slots used for final reporting. A task's
   serial (not its slot address) owns each side of a connection. */
enum { VC_LIVE=15, VC_FRAME=16, VC_TOP=17, VC_SIZE=18, VC_POS=19, VC_STOP=20 };
_Static_assert(VC_CAP==64 && VT_TRAP==4 && VC_SLEEP==5 && VT_OK==1 &&
               VT_STRIDE%64==0 && RV_RAM_SIZE%64==0, "virt reuse layout");

static void vc_zero(RvEmit *e,int start,int end,int words) {
    int at=e->pc;
    for(int k=0;k<words;k++) vc_sd(e,0,start,k);
    rv_addi(e,start,start,words*8);
    RV_OVER(RV_SAME,start,end,rv_j(e,0,at));
}

/* Called in machine mode with validated argument masks in x14 and x15.
   Return a clean context in VC_CHILD and the physical index in x27. */
static void vc_slot(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->io->slot);
    vc_ld(e,T0,VC_BASE,VC_TASKS);
    rv_addi(e,T0,T0,1);
    RV_OVER(RV_DIFFERENT,T0,0,vc_failure(e,0)); /* never wrap a task serial */
    /* vf_lifetime distinguishes queued and running uses of the same slot. */
    if(v->io->ordered_readers) RV_OVER(RV_AT_LEAST,T0,0,vc_failure(e,0));
    vc_ld(e,27,VC_BASE,VC_SLOTS);
    rv_addi(e,T0,0,VT_MAX_TASKS);
    RvLocal full=rv_when(e,RV_SAME,27,T0);
    rv_i(e,19,VC_CHILD,1,27,9);
    rv_li(e,T0,VT_CONTEXT);
    rv_r(e,0,0,VC_CHILD,VC_CHILD,T0);
    vc_sd(e,T0,VC_CHILD,VT_NEXT);
    vc_sd(e,VC_CHILD,VC_CHILD,VT_NEXT-VT_STRIDE/8);
    vc_count(e,VC_SLOTS);
    rv_i(e,0x67,0,0,RA,0);

    rv_here(e,&full);
    if(v->count==VT_MAX_TASKS) {
        vc_failure(e,0);
        return;
    }
    rv_addi(e,27,0,v->count);
    rv_li(e,VC_CHILD,vt_context(v->count));
    int scan=e->pc;
    vc_ld(e,T0,VC_CHILD,VT_DONE);
    if(v->io->cancels||v->io->scopes) {
        rv_addi(e,T1,0,VW_CANCELLED);
        RV_OVER(RV_DIFFERENT,T0,T1,rv_addi(e,T0,0,VT_OK));
    }
    rv_addi(e,T0,T0,-1);
    rv_i(e,19,T0,3,T0,VT_TRAP); /* terminal 1..4 only, never runnable or asleep */
    RvLocal found=rv_when(e,RV_DIFFERENT,T0,0);
    rv_addi(e,27,27,1);
    rv_addi(e,VC_CHILD,VC_CHILD,VT_STRIDE);
    rv_addi(e,T0,0,VT_MAX_TASKS);
    RV_OVER(RV_SAME,27,T0,rv_j(e,0,scan));
    vc_failure(e,0);

    rv_here(e,&found);
    vc_ld(e,17,VC_CHILD,VT_NEXT);
    rv_addi(e,T0,VC_CHILD,0);
    rv_addi(e,T1,VC_CHILD,VT_STRIDE);
    vc_zero(e,T0,T1,8);
    vc_sd(e,17,VC_CHILD,VT_NEXT);
    /* Erase the entire previous user's window, including inactive frames.
       Neither bound depends on a stack pointer supplied by that task. */
    rv_i(e,19,T0,1,27,17);
    rv_li(e,T1,VIRT_STACK);
    rv_r(e,0,0,T0,T0,T1);
    rv_li(e,T1,RV_RAM_SIZE);
    rv_r(e,0,0,T1,T0,T1);
    vc_zero(e,T0,T1,8);
    rv_i(e,0x67,0,0,RA,0);
}

/* The current board ABI keeps every endpoint in one uncompressed word.
   Match the full incarnation and slot, including in suspended arguments.
   An unrelated bit pattern can retain a cell but cannot grant authority. */
enum { VC_HISTORY=2, VC_LIST=3, VI_LINK=27, VI_PENDING=30, VI_COLLECT=31 };
static void vi_task_roots(RvEmit *e);
static void vi_result_root(RvEmit *e);

#include "targets/virt/list_memory.inc"
#include "targets/virt/list_scan.inc"
static void vc_mark_value(RvEmit *e,int ticket) {
    if(ticket==VC_LIST) {
        /* A ready ticket holds a scalar list, never another ticket.
           Follow only an exact incarnation. Check the payload with the
           same key test as direct roots, in this one snapshot walk. */
        if(e->boot->tasks->io->tickets) {
            rv_i(e,19,T0,5,VC_ID,61);
            rv_addi(e,T1,0,1);
            RV_OVER(RV_DIFFERENT,T0,T1,
                vw_index(e);
                vc_ld(e,T0,VC_CELL,VW_TOKEN);
                RV_OVER(RV_DIFFERENT,T0,VC_ID,
                    vc_ld(e,T0,VC_CELL,VW_READY);
                    RV_OVER(RV_SAME,T0,0,vc_ld(e,VC_ID,VC_CELL,VW_VALUE))));
        }
        vl_mark(e);
        return;
    }
    if(ticket==VC_HISTORY) {
        /* Issue tokens use the high bit. An unrelated signed payload
           must also match the complete serial and the owning root. */
        RV_OVER(RV_SAME,VI_COLLECT,0,
            RV_OVER(RV_AT_LEAST,VC_ID,0,rv_j(e,VI_LINK,e->boot->tasks->io->retain)));
    }
    rv_i(e,19,T0,5,VC_ID,ticket?61:62);
    rv_addi(e,T1,0,1);
    RV_OVER(RV_DIFFERENT,T0,T1,
        if(ticket) vw_index(e); else vc_index(e);
        vc_ld(e,T0,VC_CELL,ticket?VW_TOKEN:VC_TOKEN);
        RV_OVER(RV_DIFFERENT,T0,VC_ID,rv_r(e,6,0,VC_LIVE,VC_LIVE,VC_MASK)));
}

/* A timer PC can lack a root map. Scan only complete words up to the
   checked end of this stack, including non-aligned block tails. Filter
   by tag before the full identity test. Only fallback can clobber the
   frame walk's x3/x4, since the entire snapshot will have been checked. */
static void vg_stack(RvEmit *e) {
    RvLocal begin=rv_when(e,RV_SAME,0,0);
    int check=e->pc;
    vc_mark_value(e,VC_LIST);
    rv_i(e,0x67,0,0,3,0);
    rv_here(e,&begin);
    int tickets=e->boot->tasks->io->tickets;
    if(!tickets) rv_li(e,4,VL_MAGIC>>48);
    int block=e->pc;
    rv_addi(e,T0,VC_POS,64);
    rv_r(e,3,0,T1,VC_TOP,T0);
    RvLocal tail=rv_when(e,RV_DIFFERENT,T1,0);
    if(e->boot->tasks->io->list_peers) vg_checkpoint(e);
    for(int k=0;k<8;k++) {
        vc_ld(e,VC_ID,VC_POS,k);
        if(tickets) {
            /* High nibbles 1 (list), 2 and 3 (ticket). */
            rv_i(e,19,T0,5,VC_ID,60);
            rv_addi(e,T0,T0,-1);
            rv_i(e,19,T0,3,T0,3);
            RV_OVER(RV_SAME,T0,0,rv_j(e,3,check));
        } else {
            rv_i(e,19,T0,5,VC_ID,48);
            RV_OVER(RV_DIFFERENT,T0,4,rv_j(e,3,check));
        }
    }
    rv_addi(e,VC_POS,VC_POS,64);
    RvLocal full_end=rv_when(e,RV_SAME,VC_POS,VC_TOP);
    rv_j(e,0,block);
    rv_here(e,&tail);
    int last=e->pc;
    vc_ld(e,VC_ID,VC_POS,0);
    rv_j(e,3,check);
    rv_addi(e,VC_POS,VC_POS,8);
    RV_OVER(RV_SAME,VC_POS,VC_TOP,rv_j(e,0,last));
    rv_here(e,&full_end);
}

static void vc_mark_words(RvEmit *e,int end,int ticket) {
    if(ticket==VC_LIST && end==VC_TOP) { vg_stack(e); return; }
    int word=e->pc;
    vc_ld(e,VC_ID,VC_POS,0);
    vc_mark_value(e,ticket);
    rv_addi(e,VC_POS,VC_POS,8);
    RV_OVER(RV_SAME,VC_POS,end,rv_j(e,0,word));
}

#include "targets/virt/roots.inc"

/* At pressure all user registers have been saved and the only hart is
   executing this monitor. Inspect only bounded, naturally aligned frames.
   Do not change the table or the grant masks until the whole scan succeeds. */
static void vc_bad_frame(RvEmit *e,int ticket) {
    if(ticket==VC_LIST) rv_j(e,0,e->boot->tasks->io->list_limit);
    else if(ticket==VC_HISTORY) rv_j(e,0,e->boot->tasks->io->discard);
    else vc_failure(e,ticket?0:CH_SPACE);
}

static void vc_scan(RvEmit *e,int ticket) {
    int interleave=ticket==VC_LIST && e->boot->tasks->io->list_peers;
    /* Device endpoints keep their slots even when all user copies die. */
    rv_addi(e,VC_LIVE,0,ticket?0:(1<<vt_wires(e->boot->tasks))-1);
    if(interleave) {
        /* Walk the physical ring after the requester, ending at SP.
           Only peers whose entire snapshot was marked may run. */
        rv_ld(e,VC_FRAME,VT_NEXT);
    } else {
        rv_li(e,VC_FRAME,VT_CONTEXT);
        rv_li(e,VC_TOP,VIRT_STACK+RV_RAM_SIZE);
    }
    rv_li(e,VC_SIZE,RV_RAM_SIZE);
    int task=e->pc;
    if(interleave) {
        vg_checkpoint(e);
        rv_li(e,T0,VT_CONTEXT);
        rv_r(e,0,32,VC_TOP,VC_FRAME,T0);
        rv_i(e,19,VC_TOP,1,VC_TOP,8);
        rv_li(e,T0,VIRT_STACK+RV_RAM_SIZE);
        rv_r(e,0,0,VC_TOP,VC_TOP,T0);
    }
    if(ticket==VC_LIST) {
        /* Root return values remain visible until final reporting. Scope
           results can also be waiting for their last deferred child. */
        rv_li(e,T0,vt_context(e->boot->tasks->count));
        RvLocal child=rv_when(e,RV_AT_LEAST,VC_FRAME,T0);
        vc_ld(e,T0,VC_FRAME,VT_DONE);
        rv_addi(e,T1,0,VT_OK);
        RV_OVER(RV_DIFFERENT,T0,T1,vc_ld(e,VC_ID,VC_FRAME,A0); vl_mark(e));
        rv_here(e,&child);
        if(e->boot->tasks->io->scopes) {
            vc_ld(e,T0,VC_FRAME,VS_EXIT);
            RV_OVER(RV_SAME,T0,0,vc_ld(e,VC_ID,VC_FRAME,A0); vl_mark(e));
        }
    }
    if(ticket==VC_HISTORY && e->boot->tasks->io->reports)
        RV_OVER(RV_SAME,VI_COLLECT,0,vi_result_root(e));
    vc_ld(e,T0,VC_FRAME,VT_DONE);
    if(e->boot->tasks->io->scopes) {
        /* A deferred call still owns its arguments. A draining body
           cannot run again but its completion cell is not yet published. */
        rv_addi(e,T1,0,VS_QUEUED);
        RV_OVER(RV_DIFFERENT,T0,T1,rv_addi(e,T0,0,0));
        rv_addi(e,T1,0,VS_DRAIN);
        RV_OVER(RV_DIFFERENT,T0,T1,rv_addi(e,T0,0,0));
    }
    rv_addi(e,T1,0,VC_SLEEP);
    RvLocal running=rv_when(e,RV_SAME,T0,0);
    RvLocal done=rv_when(e,RV_DIFFERENT,T0,T1);
    rv_here(e,&running);
    if(ticket==VC_LIST) {
        /* Retain a private copy even if its owner lost the CPU.
           A partial comparison can never carry the list tag. */
        vc_ld(e,VC_ID,VC_FRAME,VL_PENDING);
        RV_OVER(RV_SAME,VC_ID,0,vl_mark(e));
    }
    vc_ld(e,VC_POS,VC_FRAME,SP);
    rv_r(e,0,32,T0,VC_TOP,VC_SIZE);
    RV_OVER(RV_AT_LEAST,VC_POS,T0,vc_bad_frame(e,ticket));
    RV_OVER(RV_AT_LEAST,VC_TOP,VC_POS,vc_bad_frame(e,ticket));
    rv_i(e,19,T0,7,VC_POS,7);
    RV_OVER(RV_SAME,T0,0,vc_bad_frame(e,ticket));
    if(ticket==VC_HISTORY) RV_OVER(RV_SAME,VI_COLLECT,0,vi_task_roots(e));
    if(ticket && ticket!=VC_LIST) {
        /* Every producer owns its reserved result until it finishes. */
        vc_ld(e,VC_ID,VC_FRAME,VW_OUTPUT);
        vc_mark_value(e,1);
    }
    RvLocal no_lists={0};
    int separate=ticket==VC_LIST && e->boot->tasks->count>1;
    if(separate) {
        vc_ld(e,T1,VC_FRAME,VC_ROOT);
        vg_bit(e,T1,T1);
        vc_ld(e,T0,VL_CTRL,VL_OWNERS);
        rv_r(e,7,0,T0,T0,T1);
        no_lists=rv_when(e,RV_SAME,T0,0);
    }
    if(e->boot->tasks->io->scopes) {
        vc_ld(e,T0,VC_FRAME,VS_EXIT);
        RV_OVER(RV_DIFFERENT,T0,0,vc_mark_task(e,ticket));
    } else vc_mark_task(e,ticket);
    if(separate) rv_here(e,&no_lists);
    if(interleave) {
        RV_OVER(RV_SAME,VC_FRAME,SP,vg_admit(e));
        rv_here(e,&done);
        RV_OVER(RV_SAME,VC_FRAME,SP,
            vc_ld(e,VC_FRAME,VC_FRAME,VT_NEXT);
            rv_j(e,0,task));
    } else {
        rv_here(e,&done);
        rv_r(e,0,0,VC_TOP,VC_TOP,VC_SIZE);
        vc_ld(e,VC_FRAME,VC_FRAME,VT_NEXT);
        rv_li(e,T0,VT_CONTEXT);
        RV_OVER(RV_SAME,VC_FRAME,T0,rv_j(e,0,task));
    }
}

static void vc_release(RvEmit *e,int ticket) {
    rv_i(e,19,T0,4,VC_LIVE,-1);
    /* A cleanup needs a history entry even if all tickets are in use.
       It never requests a ticket itself. */
    if(ticket!=VC_HISTORY) RV_OVER(RV_DIFFERENT,T0,0,vc_bad_frame(e,ticket));
    vc_sd(e,T0,VC_BASE,ticket?VW_FREE:VC_FREE);
    int revoke=e->pc;
    for(int side=ticket?VW_GRANT:VC_RX;side<=(ticket?VW_GRANT:VC_TX);side++) {
        vc_ld(e,T0,VC_FRAME,side);
        rv_r(e,7,0,T0,T0,VC_LIVE);
        vc_sd(e,T0,VC_FRAME,side);
    }
    vc_ld(e,VC_FRAME,VC_FRAME,VT_NEXT);
    rv_li(e,T0,VT_CONTEXT);
    RV_OVER(RV_SAME,VC_FRAME,T0,rv_j(e,0,revoke));
}

static void vc_reclaim(RvEmit *e,int ticket) {
    vc_scan(e,ticket);
    vc_release(e,ticket);
}

/* Remove the lowest available slot only after capacity checks succeed. */
static void vc_pick(RvEmit *e,int key) {
    vc_ld(e,T1,VC_BASE,key);
    rv_addi(e,VC_ID,0,0);
    rv_addi(e,VC_MASK,0,1);
    int scan=e->pc;
    rv_r(e,7,0,T0,T1,VC_MASK);
    RV_OVER(RV_DIFFERENT,T0,0,
        rv_addi(e,VC_ID,VC_ID,1);
        rv_i(e,19,VC_MASK,1,VC_MASK,1);
        rv_j(e,0,scan));
    rv_r(e,4,0,T1,T1,VC_MASK);
    vc_sd(e,T1,VC_BASE,key);
}

/* Low six bits select a slot. The remaining bits include a non-wrapping
   serial and a marker outside ordinary small signed and unsigned values. */
static void vc_allocate(RvEmit *e) {
    vc_ld(e,VC_ID,VC_BASE,VC_USED);
    rv_i(e,19,T0,5,VC_ID,56);
    RV_OVER(RV_SAME,T0,0,vc_failure(e,CH_SPACE));
    rv_i(e,19,T0,3,VC_ID,VC_CAP);
    RvLocal fresh=rv_when(e,RV_DIFFERENT,T0,0);
    vc_ld(e,T0,VC_BASE,VC_FREE);
    RV_OVER(RV_DIFFERENT,T0,0,vc_reclaim(e,0));
    vc_pick(e,VC_FREE);
    rv_here(e,&fresh);
    vc_index(e);
    for(int k=0;k<VC_CELL_END;k++) vc_sd(e,0,VC_CELL,k);
    vc_ld(e,T0,VC_BASE,VC_USED);
    rv_i(e,19,T0,1,T0,6);
    rv_li(e,T1,UINT64_C(1)<<62);
    rv_r(e,6,0,T0,T0,T1);
    rv_r(e,6,0,VC_ID,VC_ID,T0);
    vc_sd(e,VC_ID,VC_CELL,VC_TOKEN);
    rv_ld(e,T0,VC_ROOT);
    vc_sd(e,T0,VC_CELL,VC_FAMILY);
}
