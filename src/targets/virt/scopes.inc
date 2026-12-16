/* A scope is an ordinary scheduled task that owns its direct members.
   The owner cannot leave its physical slot until every member publishes.
   Receipts can outlive this slot, so observation uses the owner's serial. */
enum { VS_TARGET=27, VS_MEMBER=28, VS_EVENT=29, VS_PTR=30, VS_RETURN=31 };
enum { VS_ADMIT=1, VS_REGISTER, VS_CLOSE, VS_RUN, VS_PUBLISH };

static void vw_complete(RvEmit *e);
static void vs_owner(RvEmit *e,int reg) {
    rv_ld(e,T0,VS_KIND);
    rv_ld(e,reg,VS_OWNER);
    RV_OVER(RV_SAME,T0,0,rv_addi(e,reg,SP,0));
}

static void vs_log(RvEmit *e,int task,int event) {
    if(!e->boot->tasks->trace) return;
    rv_addi(e,VS_PTR,task,0);
    rv_addi(e,VS_EVENT,0,event);
    rv_j(e,RA,e->boot->tasks->io->events);
}

static void vs_events(RvEmit *e) {
    if(!e->boot->tasks->trace) return;
    virt_label(e,&e->boot->tasks->io->events);
    rv_addi(e,VS_RETURN,RA,0);
    virt_string(e,"OMNIS GROUP ");
    virt_hex(e,VS_EVENT,2);
    int fields[]={VC_SERIAL,VS_OWNER,VS_KIND,VT_DONE,VS_COUNT,VS_ERRORS};
    for(unsigned i=0;i<sizeof(fields)/sizeof(*fields);i++) {
        virt_string(e," ");
        vc_ld(e,T0,VS_PTR,fields[i]);
        if(fields[i]==VS_OWNER) RV_OVER(RV_SAME,T0,0,vc_ld(e,T0,T0,VC_SERIAL));
        virt_hex(e,T0,fields[i]==VS_KIND||fields[i]==VT_DONE||fields[i]==VS_COUNT?2:16);
    }
    virt_string(e,"\n");
    rv_i(e,0x67,0,0,VS_RETURN,0);
}

static void vs_check(RvEmit *e,CoreInst *i) {
    if(e->boot->tasks->io->issues) {
        /* A report token has 54 bits of non-wrapping root-local serial. */
        rv_ld(e,T0,VC_ROOT);
        vc_ld(e,T0,T0,VI_SEQUENCE);
        rv_addi(e,T0,T0,1);
        rv_i(e,19,T0,5,T0,54);
        RV_OVER(RV_SAME,T0,0,vc_failure(e,0));
        vs_owner(e,VC_OWNER);
        RV_OVER(RV_SAME,VC_OWNER,0,
            vc_ld(e,T0,VC_BASE,VS_RESERVED);
            rv_addi(e,T1,0,VI_MAX);
            RV_OVER(RV_DIFFERENT,T0,T1,rv_j(e,RA,e->boot->tasks->io->collect)));
    }
    if(i->op==IR_CLEANUP) {
        vs_owner(e,T1);
        RV_OVER(RV_DIFFERENT,T1,0,vc_failure(e,2));
    }
}

static void vs_attach(RvEmit *e,CoreInst *i,Type result) {
    vs_owner(e,VC_OWNER);
    vc_sd(e,VC_OWNER,VC_CHILD,VS_OWNER);
    if(e->boot->tasks->io->issues) {
        rv_ld(e,T1,VC_ROOT);
        vc_ld(e,T0,T1,VI_SEQUENCE);
        rv_addi(e,T0,T0,1);
        vc_sd(e,T0,T1,VI_SEQUENCE);
        vc_sd(e,T0,VC_CHILD,VI_SERIAL);
        RV_OVER(RV_SAME,VC_OWNER,0,vc_count(e,VS_RESERVED));
        rv_li(e,T0,(unsigned)types[result].second);
        vc_sd(e,T0,VC_CHILD,VS_TYPE);
    }
    if(i->op!=IR_START) {
        rv_addi(e,T0,0,i->op==IR_SCOPE?VS_SCOPE:VS_CLEANUP);
        vc_sd(e,T0,VC_CHILD,VS_KIND);
    }
    if(i->op==IR_CLEANUP) {
        /* The context, argument copies and window have already been
           reserved. Its owner starts it exactly once, in reverse order. */
        vc_ld(e,T0,VC_OWNER,VS_DEFER);
        vc_sd(e,T0,VC_CHILD,VS_LINK);
        vc_sd(e,VC_CHILD,VC_OWNER,VS_DEFER);
        rv_addi(e,T0,0,VS_QUEUED);
        vc_sd(e,T0,VC_CHILD,VT_DONE);
        vs_log(e,VC_CHILD,VS_REGISTER);
    } else {
        RV_OVER(RV_SAME,VC_OWNER,0,
            vc_ld(e,T0,VC_OWNER,VS_COUNT);
            rv_addi(e,T0,T0,1);
            vc_sd(e,T0,VC_OWNER,VS_COUNT));
        vs_log(e,VC_CHILD,VS_ADMIT);
    }
}

static void vs_observe(RvEmit *e) {
    vc_ld(e,T2,VC_CELL,VS_UNREAD);
    RvLocal clear=rv_when(e,RV_SAME,T2,0);
    vs_owner(e,VC_OWNER);
    RvLocal outside=rv_when(e,RV_SAME,VC_OWNER,0);
    vc_ld(e,T0,VC_OWNER,VC_SERIAL);
    RvLocal other=rv_when(e,RV_DIFFERENT,T0,T2);
    vc_ld(e,T0,VC_OWNER,VS_ERRORS);
    RV_OVER(RV_DIFFERENT,T0,0,rv_j(e,0,e->boot->tasks->fatal));
    rv_addi(e,T0,T0,-1);
    vc_sd(e,T0,VC_OWNER,VS_ERRORS);
    vc_sd(e,0,VC_CELL,VS_UNREAD);
    rv_here(e,&other);
    rv_here(e,&outside);
    rv_here(e,&clear);
}

/* The first close wins. A successful body can still be cancelled while
   draining. A failed or exhausted body retains its original reason. */
static void vs_mark(RvEmit *e,int source) {
    rv_addi(e,T0,0,source);
    vc_sd(e,T0,VS_MEMBER,VW_CANCEL);
    if(e->boot->tasks->list_reserve) vb_release(e,VS_MEMBER);
    vc_ld(e,T0,VS_MEMBER,VS_EXIT);
    RvLocal running=rv_when(e,RV_SAME,T0,0);
    rv_addi(e,T0,0,VW_CANCELLED);
    vc_sd(e,T0,VS_MEMBER,VS_EXIT);
    RvLocal finished=rv_when(e,RV_SAME,0,0);
    rv_here(e,&running);
    vc_sd(e,0,VS_MEMBER,VW_PENDING);
    vc_sd(e,0,VS_MEMBER,VC_RETRY);
    vc_sd(e,0,VS_MEMBER,VT_DONE);
    vc_ld(e,18,VS_MEMBER,VC_SERIAL);
    rv_addi(e,17,0,CH_CANCELLED);
    vc_close_owned(e);
    rv_here(e,&finished);
}

/* The slot ring and each ownership path contain at most 16 contexts.
   Cleanup is a cancellation boundary for its entire subtree. */
static void vs_monitor(RvEmit *e) {
    vs_events(e);
    virt_label(e,&e->boot->tasks->io->signal);
    vc_ld(e,VS_MEMBER,VS_TARGET,VT_NEXT);
    int scan=e->pc;
    RV_OVER(RV_DIFFERENT,VS_MEMBER,VS_TARGET,rv_i(e,0x67,0,0,RA,0));
    vc_ld(e,T0,VS_MEMBER,VT_DONE);
    rv_addi(e,T1,0,VC_SLEEP);
    RvLocal live=rv_when(e,RV_SAME,T0,0);
    RvLocal parked=rv_when(e,RV_SAME,T0,T1);
    rv_addi(e,T1,0,VS_DRAIN);
    RvLocal ended=rv_when(e,RV_DIFFERENT,T0,T1);
    rv_here(e,&live);
    rv_here(e,&parked);
    vc_ld(e,T0,VS_MEMBER,VW_CANCEL);
    RvLocal requested=rv_when(e,RV_DIFFERENT,T0,0);
    vc_ld(e,T0,VS_MEMBER,VS_EXIT);
    rv_addi(e,T1,0,VT_OK+1);
    RvLocal failed=rv_when(e,RV_AT_LEAST,T0,T1);
    rv_addi(e,T2,VS_MEMBER,0);
    int climb=e->pc;
    vc_ld(e,T0,T2,VS_KIND);
    rv_addi(e,T1,0,VS_CLEANUP);
    RvLocal protected=rv_when(e,RV_SAME,T0,T1);
    vc_ld(e,T2,T2,VS_OWNER);
    RvLocal mine=rv_when(e,RV_SAME,T2,VS_TARGET);
    RV_OVER(RV_SAME,T2,0,rv_j(e,0,climb));
    vc_ld(e,T0,VS_MEMBER,VC_ROOT);
    RvLocal foreign=rv_when(e,RV_DIFFERENT,T0,VS_TARGET);
    rv_here(e,&mine);
    vs_mark(e,2);
    rv_here(e,&foreign);
    rv_here(e,&protected);
    rv_here(e,&failed);
    rv_here(e,&requested);
    rv_here(e,&ended);
    vc_ld(e,VS_MEMBER,VS_MEMBER,VT_NEXT);
    rv_j(e,0,scan);
}

static void vs_request(RvEmit *e) {
    vc_ld(e,T0,VC_CHILD,VS_EXIT);
    rv_addi(e,T1,0,VT_OK);
    RV_OVER(RV_AT_LEAST,T1,T0,vc_constant(e,0,0));
    rv_addi(e,VS_TARGET,VC_CHILD,0);
    rv_addi(e,VS_MEMBER,VC_CHILD,0);
    vs_mark(e,1);
    vc_count(e,VW_ACCEPTED);
    vc_ld(e,T0,VS_TARGET,VS_KIND);
    RV_OVER(RV_SAME,T0,0,rv_j(e,RA,e->boot->tasks->io->signal));
    vc_constant(e,1,0);
}

/* Only the last child can wake a draining owner. Its context is still
   private and stable when we publish the failure and update the count. */
static void vs_depart(RvEmit *e) {
    rv_ld(e,VC_OWNER,VS_OWNER);
    RvLocal detached=rv_when(e,RV_SAME,VC_OWNER,0);
    if(e->boot->tasks->io->issues) vi_record(e);
    rv_addi(e,T0,0,VT_OK);
    RV_OVER(RV_SAME,T0,16,
        vc_ld(e,T0,VC_OWNER,VS_ERRORS);
        rv_addi(e,T0,T0,1);
        vc_sd(e,T0,VC_OWNER,VS_ERRORS));
    vc_ld(e,T0,VC_OWNER,VS_COUNT);
    RV_OVER(RV_DIFFERENT,T0,0,rv_j(e,0,e->boot->tasks->fatal));
    rv_addi(e,T0,T0,-1);
    vc_sd(e,T0,VC_OWNER,VS_COUNT);
    RV_OVER(RV_DIFFERENT,T0,0,
        vc_ld(e,T0,VC_OWNER,VT_DONE);
        rv_addi(e,T1,0,VS_DRAIN);
        RV_OVER(RV_DIFFERENT,T0,T1,vc_sd(e,0,VC_OWNER,VT_DONE)));
    rv_here(e,&detached);
}

/* Entry after hardware faults have been routed to the root. Such faults
   still use the board's fatal path. Checked limits close the scope. */
static void vs_finish(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_ld(e,T0,VC_ROOT);
    RvLocal member=rv_when(e,RV_DIFFERENT,T0,SP);
    rv_addi(e,T0,0,VT_FAIL);
    rv_addi(e,T1,0,VT_FAIL+1);
    RvLocal fault=rv_when(e,RV_AT_LEAST,16,T1);
    RV_OVER(RV_DIFFERENT,16,T0,
        rv_ld(e,T0,VT_FLAG);
        rv_i(e,19,T0,7,T0,1);
        RV_OVER(RV_DIFFERENT,T0,0,rv_addi(e,16,0,VT_OK)));
    rv_here(e,&member);
    rv_addi(e,T0,0,VW_CANCELLED);
    RvLocal cancelled=rv_when(e,RV_SAME,16,T0);
    rv_addi(e,17,0,CH_LIMITED);
    rv_addi(e,T0,0,VT_OK);
    RV_OVER(RV_DIFFERENT,16,T0,rv_addi(e,17,0,CH_CLOSED));
    rv_addi(e,T0,0,VT_FAIL);
    RV_OVER(RV_DIFFERENT,16,T0,rv_addi(e,17,0,CH_FAILED));
    rv_ld(e,18,VC_SERIAL);
    vc_close_owned(e);
    rv_ld(e,T0,VS_KIND);
    rv_ld(e,T1,VC_ROOT);
    RvLocal ordinary=rv_when(e,RV_DIFFERENT,SP,T1);
    rv_addi(e,T0,0,VT_OK);
    RV_OVER(RV_DIFFERENT,16,T0,rv_j(e,0,v->select_next));
    rv_addi(e,VS_TARGET,SP,0);
    rv_j(e,RA,v->io->signal);
    rv_j(e,0,v->select_next);
    rv_here(e,&ordinary);
    RvLocal worker=rv_when(e,RV_SAME,T0,0);
    rv_addi(e,T0,0,VT_OK);
    RV_OVER(RV_SAME,16,T0,
        rv_addi(e,VS_TARGET,SP,0);
        rv_j(e,RA,v->io->signal));
    rv_here(e,&cancelled);
    rv_ld(e,T0,VS_KIND);
    RvLocal stopped_worker=rv_when(e,RV_SAME,T0,0);
    rv_sd(e,16,VS_EXIT);
    vs_log(e,SP,VS_CLOSE);

    virt_label(e,&v->io->drain);
    rv_li(e,VC_BASE,VC_GLOBAL);
    rv_ld(e,T0,VS_COUNT);
    RvLocal busy=rv_when(e,RV_DIFFERENT,T0,0);
    rv_ld(e,VC_CHILD,VS_DEFER);
    RvLocal empty=rv_when(e,RV_SAME,VC_CHILD,0);
    vc_ld(e,T0,VC_CHILD,VS_LINK);
    rv_sd(e,T0,VS_DEFER);
    rv_addi(e,T0,0,1);
    rv_sd(e,T0,VS_COUNT);
    vc_sd(e,0,VC_CHILD,VT_DONE);
    vs_log(e,VC_CHILD,VS_RUN);
    rv_here(e,&busy);
    rv_addi(e,T0,0,VS_DRAIN);
    rv_sd(e,T0,VT_DONE);
    rv_j(e,0,v->select_next);

    rv_here(e,&empty);
    rv_ld(e,16,VS_EXIT);
    rv_addi(e,T0,0,VT_OK);
    RV_OVER(RV_DIFFERENT,16,T0,
        rv_ld(e,T0,VS_ERRORS);
        RV_OVER(RV_SAME,T0,0,rv_addi(e,16,0,VS_CHILD_FAILED)));
    rv_sd(e,16,VT_DONE);
    rv_here(e,&worker);
    rv_here(e,&stopped_worker);
    rv_ld(e,T0,VW_CANCEL);
    rv_addi(e,T1,0,1);
    RV_OVER(RV_DIFFERENT,T0,T1,vc_count(e,VW_STOPPED));
    vs_depart(e);
    vs_log(e,SP,VS_PUBLISH);
    vw_complete(e);
    /* A child failure is now in the immutable ticket. Release its slot. */
    rv_addi(e,T0,0,VS_CHILD_FAILED);
    RV_OVER(RV_DIFFERENT,16,T0,rv_addi(e,T0,0,VT_FAIL); rv_sd(e,T0,VT_DONE));
    rv_j(e,0,v->select_next);
    rv_here(e,&fault);
}
