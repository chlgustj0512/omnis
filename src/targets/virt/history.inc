/* Nonmoving collection on admission pressure only. The single hart has
   saved all user registers. Keep the list links of a list root, but only
   the nested report of a standalone item. No insertion or expiry by age. */
enum { VI_DEPTH=28, VI_MODE=29, VI_RETAINED=VI_COLLECT }; /* after the walk */
enum { VI_ONE=2, VI_CHAIN=6 }; /* VI_KIND bit 0 always means cleanup */

static void vi_free_link(RvEmit *e) {
    vc_sd(e,VC_MATCH,VC_CELL,VI_NEXT);
    rv_addi(e,VC_MATCH,VC_ID,0);
}
static void vi_seed(RvEmit *e) {
    rv_addi(e,VC_MATCH,0,0);
    rv_addi(e,VC_ID,0,VI_MAX);
    int loop=e->pc;
    vi_index(e,VC_ID);
    vi_free_link(e);
    rv_addi(e,VC_ID,VC_ID,-1);
    RV_OVER(RV_SAME,VC_ID,0,rv_j(e,0,loop));
    vc_sd(e,VC_MATCH,VC_BASE,VI_FREE);
}

/* Leaf callable from the register and stack walker. Preserve its registers
   and return in x27. At most one pending sibling per nested scope fits in
   the same scratch space used by final reporting, never concurrently.
   Entries are visited once, plus at most one item-to-list upgrade. */
static void vi_visit(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    int resume=e->pc;
    rv_i(e,0x67,0,0,VI_LINK,0);
    virt_label(e,&v->io->retain);
    rv_i(e,19,VI_MODE,5,VC_ID,62);
    vi_decode(e,VC_FRAME,0,resume);
    rv_addi(e,T0,0,VI_ITEM_TAG);
    RvLocal single=rv_when(e,RV_SAME,VI_MODE,T0);
    virt_label(e,&v->io->chain);
    rv_addi(e,VI_MODE,0,VI_CHAIN);
    RvLocal list=rv_when(e,RV_SAME,0,0);
    rv_here(e,&single);
    rv_addi(e,VI_MODE,0,VI_ONE);
    rv_here(e,&list);
    rv_li(e,VI_DEPTH,VI_STACK);
    int next=e->pc;
    RvLocal nonempty=rv_when(e,RV_DIFFERENT,VC_ID,0);
    int pop=e->pc;
    rv_li(e,T0,VI_STACK);
    RV_OVER(RV_DIFFERENT,VI_DEPTH,T0,rv_j(e,0,resume));
    rv_addi(e,VI_DEPTH,VI_DEPTH,-8);
    vc_ld(e,VC_ID,VI_DEPTH,0);
    rv_j(e,0,next);

    rv_here(e,&nonempty);
    vi_index(e,VC_ID);
    vc_ld(e,T0,VC_CELL,VI_KIND);
    rv_r(e,7,0,T1,T0,VI_MODE);
    RV_OVER(RV_DIFFERENT,T1,VI_MODE,rv_j(e,0,pop));
    rv_r(e,6,0,T0,T0,VI_MODE);
    vc_sd(e,T0,VC_CELL,VI_KIND);
    rv_addi(e,T0,0,VI_CHAIN);
    rv_addi(e,VC_ID,0,0);
    RV_OVER(RV_DIFFERENT,VI_MODE,T0,vc_ld(e,VC_ID,VC_CELL,VI_NEXT));
    rv_addi(e,VI_MODE,0,VI_CHAIN);
    vc_ld(e,T1,VC_CELL,VI_HEAD);
    RV_OVER(RV_SAME,T1,0,
        rv_li(e,T0,VI_END);
        RV_OVER(RV_DIFFERENT,VI_DEPTH,T0,rv_j(e,0,v->fatal));
        vc_sd(e,VC_ID,VI_DEPTH,0);
        rv_addi(e,VI_DEPTH,VI_DEPTH,8);
        rv_addi(e,VC_ID,T1,0));
    rv_j(e,0,next);
}

/* A completed root may still be waiting for all other roots to finish
   before the monitor prints its report. Its user stack is already gone. */
static void vi_result_root(RvEmit *e) {
    vc_ld(e,T0,VC_FRAME,VT_DONE);
    rv_addi(e,T1,0,VT_OK);
    RvLocal other=rv_when(e,RV_DIFFERENT,T0,T1);
    vc_ld(e,T0,VC_FRAME,VT_CHECKED);
    rv_addi(e,T1,0,VC_REPORT);
    RvLocal plain=rv_when(e,RV_DIFFERENT,T0,T1);
    vc_ld(e,T0,VC_FRAME,VT_FLAG);
    RV_OVER(RV_DIFFERENT,T0,0,
        vc_ld(e,VC_ID,VC_FRAME,A0);
        RV_OVER(RV_SAME,VC_ID,0,rv_j(e,VI_LINK,e->boot->tasks->io->retain)));
    rv_here(e,&plain);
    rv_here(e,&other);
}
static void vi_task_roots(RvEmit *e) {
    /* Count still-reserved admissions, including deferred cleanups.
       A draining owner retains its unpublished chain without a user frame. */
    vc_ld(e,T0,VC_FRAME,VS_OWNER);
    RV_OVER(RV_SAME,T0,0,rv_addi(e,VI_PENDING,VI_PENDING,1));
    vc_ld(e,VC_ID,VC_FRAME,VS_HEAD);
    RV_OVER(RV_SAME,VC_ID,0,rv_j(e,VI_LINK,e->boot->tasks->io->chain));
}
static void vi_ticket_roots(RvEmit *e) {
    /* A live completed ticket is another way to obtain its entire list.
       Pending tickets carry a producer pointer, never a list index. */
    vc_ld(e,T0,VC_BASE,VW_FREE);
    rv_i(e,19,T0,4,T0,-1);
    rv_r(e,7,0,VC_LIVE,VC_LIVE,T0);
    rv_li(e,VC_OWNER,VW_BASE);
    rv_addi(e,VC_MATCH,VC_LIVE,0);
    int scan=e->pc;
    rv_i(e,19,T0,7,VC_MATCH,1);
    RV_OVER(RV_SAME,T0,0,
        vc_ld(e,T0,VC_OWNER,VW_READY);
        RV_OVER(RV_SAME,T0,0,
            vc_ld(e,VC_ID,VC_OWNER,VW_PRODUCER);
            RV_OVER(RV_SAME,VC_ID,0,rv_j(e,VI_LINK,e->boot->tasks->io->chain))));
    rv_addi(e,VC_OWNER,VC_OWNER,64);
    rv_i(e,19,VC_MATCH,5,VC_MATCH,1);
    RV_OVER(RV_SAME,VC_MATCH,0,rv_j(e,0,scan));
    vc_release(e,VC_HISTORY);
}

static void vi_sweep(RvEmit *e) {
    rv_addi(e,VI_RETAINED,0,0);
    rv_addi(e,VC_MATCH,0,0);
    rv_addi(e,VC_ID,0,VI_MAX);
    int loop=e->pc;
    vi_index(e,VC_ID);
    vc_ld(e,T0,VC_CELL,VI_KIND);
    rv_i(e,19,T1,7,T0,1);
    vc_sd(e,T1,VC_CELL,VI_KIND);
    rv_i(e,19,T0,7,T0,VI_CHAIN);
    RvLocal kept=rv_when(e,RV_DIFFERENT,T0,0);
    vc_sd(e,0,VC_CELL,VI_ROOT);
    vi_free_link(e);
    RvLocal skip=rv_when(e,RV_SAME,0,0);
    rv_here(e,&kept);
    rv_addi(e,VI_RETAINED,VI_RETAINED,1);
    rv_addi(e,T1,0,VI_ONE);
    RV_OVER(RV_DIFFERENT,T0,T1,vc_sd(e,0,VC_CELL,VI_NEXT));
    rv_here(e,&skip);
    rv_addi(e,VC_ID,VC_ID,-1);
    RV_OVER(RV_SAME,VC_ID,0,rv_j(e,0,loop));
    vc_sd(e,VC_MATCH,VC_BASE,VI_FREE);
    rv_r(e,0,0,T0,VI_RETAINED,VI_PENDING);
    vc_sd(e,T0,VC_BASE,VS_RESERVED);
}

static void vi_monitor(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    vi_visit(e);
    /* A rejected frame leaves tickets, reservations and links intact.
       Roll back only the temporary mark bits. */
    virt_label(e,&v->io->discard);
    rv_addi(e,VC_ID,0,VI_MAX);
    int reset=e->pc;
    vi_index(e,VC_ID);
    vc_ld(e,T0,VC_CELL,VI_KIND);
    rv_i(e,19,T0,7,T0,1);
    vc_sd(e,T0,VC_CELL,VI_KIND);
    rv_addi(e,VC_ID,VC_ID,-1);
    RV_OVER(RV_SAME,VC_ID,0,rv_j(e,0,reset));
    vc_failure(e,0);

    /* Share one emitted stack walker with ticket-only pressure. Only
       history collection follows problem handles or touches their links. */
    virt_label(e,&v->io->collect);
    rv_addi(e,VI_COLLECT,0,1);
    rv_addi(e,VI_PENDING,0,0);
    virt_label(e,&v->io->scan);
    vc_scan(e,VC_HISTORY);
    RV_OVER(RV_DIFFERENT,VI_COLLECT,0,
        vc_release(e,1);
        rv_i(e,0x67,0,0,RA,0));
    vi_ticket_roots(e);
    vi_sweep(e);
    if(v->trace) {
        rv_addi(e,VC_OWNER,RA,0);
        virt_string(e,"OMNIS HISTORY "); virt_hex(e,VI_RETAINED,4);
        virt_string(e," "); virt_hex(e,VI_PENDING,4);
        virt_string(e,"\n");
        rv_addi(e,RA,VC_OWNER,0);
    }
    rv_r(e,0,0,T0,VI_RETAINED,VI_PENDING);
    rv_addi(e,T1,0,VI_MAX);
    RV_OVER(RV_DIFFERENT,T0,T1,vc_failure(e,0));
    rv_i(e,0x67,0,0,RA,0);
}
