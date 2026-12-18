/* A ticket denotes one completion, independent of the producer's reusable
   context. The producer, every parked reader and every live copy keep the
   cell. Only explicit ticket arguments grant the child access to a ticket. */
static void vw_validate_right(RvEmit *e,Type type) {
    int deny=e->boot->tasks->io->deny;
    vw_index(e);
    vc_ld(e,T0,VC_CELL,VW_TOKEN);
    RV_OVER(RV_SAME,T0,VC_ID,rv_j(e,0,deny));
    rv_ld(e,T0,VW_GRANT);
    rv_r(e,7,0,T0,T0,VC_MASK);
    RV_OVER(RV_DIFFERENT,T0,0,rv_j(e,0,deny));
    vc_ld(e,T0,VC_CELL,VW_ROOT);
    rv_ld(e,T1,VC_ROOT);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,deny));
    vc_ld(e,T0,VC_CELL,VW_TYPE);
    rv_li(e,T1,(unsigned)type);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,deny));
}

static void vw_right(RvEmit *e,int arg,Type type) {
    rv_ld(e,VC_ID,arg);
    vw_validate_right(e,type);
}

/* Reserve before slot acquisition, commit after it succeeds. No operation
   between the two may switch tasks on this single-hart target. */
static void vw_issue(RvEmit *e,Type type) {
    vc_pick(e,VW_FREE);
    vw_index(e);
    vc_ld(e,T0,VC_CHILD,VC_SERIAL);
    rv_i(e,19,T0,1,T0,6);
    rv_li(e,T1,UINT64_C(1)<<61);
    rv_r(e,6,0,T0,T0,T1);
    rv_r(e,6,0,VC_ID,VC_ID,T0);
    vr_issue(e,type);
    vc_sd(e,VC_ID,VC_CELL,VW_TOKEN);
    vc_sd(e,VC_ID,VC_CHILD,VW_OUTPUT);
    rv_ld(e,T0,VC_ROOT);
    vc_sd(e,T0,VC_CELL,VW_ROOT);
    rv_li(e,T0,(unsigned)type);
    vc_sd(e,T0,VC_CELL,VW_TYPE);
    for(int k=VW_READY;k<VW_FIELDS;k++) vc_sd(e,0,VC_CELL,k);
    if(e->boot->tasks->io->cancels) vc_sd(e,VC_CHILD,VC_CELL,VW_PRODUCER);
    rv_ld(e,T0,VW_GRANT);
    rv_r(e,6,0,T0,T0,VC_MASK);
    rv_sd(e,T0,VW_GRANT);
    vc_result(e,VC_ID,0);
}

/* vw_right has checked the full serial, root, grant and type. The owner
   address comes only from vw_issue and is removed before slot reuse.
   Close immediately, even for a blocked producer. Defer publication to
   the next scheduler turn, as the seed interpreter does. */
static void vw_cancel(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->io->cancel);
    vc_count(e,VW_REQUESTS);
    vc_ld(e,T0,VC_CELL,VW_READY);
    RV_OVER(RV_SAME,T0,0,vc_constant(e,0,0));
    vc_ld(e,VC_CHILD,VC_CELL,VW_PRODUCER);
    RV_OVER(RV_DIFFERENT,VC_CHILD,0,rv_j(e,0,v->fatal));
    vc_ld(e,T0,VC_CHILD,VW_OUTPUT);
    RV_OVER(RV_SAME,T0,VC_ID,rv_j(e,0,v->fatal));
    vc_ld(e,T0,VC_CHILD,VW_CANCEL);
    RV_OVER(RV_SAME,T0,0,vc_constant(e,0,0));
    if(v->io->scopes) {
        vs_request(e);
        return;
    }
    rv_addi(e,T0,0,1);
    vc_sd(e,T0,VC_CHILD,VW_CANCEL);
    /* Dispatch now skips this task's user code. Release its unused
       capacity here even when nobody waits for cancellation. */
    if(v->list_reserve) vb_release(e,VC_CHILD);
    vc_sd(e,0,VC_CHILD,VW_PENDING);
    vc_sd(e,0,VC_CHILD,VC_RETRY);
    vc_sd(e,0,VC_CHILD,VT_DONE);
    vc_count(e,VW_ACCEPTED);
    vc_ld(e,18,VC_CHILD,VC_SERIAL);
    rv_addi(e,17,0,CH_CANCELLED);
    vc_close_owned(e);
    vc_constant(e,1,0);
}

static void vw_monitor(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    if(v->io->cancels) vw_cancel(e);
    virt_label(e,&v->io->reserve);
    vc_ld(e,T0,VC_BASE,VC_TASKS);
    rv_addi(e,T0,T0,1);
    rv_i(e,19,T0,5,T0,55);
    RV_OVER(RV_SAME,T0,0,vc_failure(e,0));
    vc_ld(e,T0,VC_BASE,VW_FREE);
    if(v->io->issues) {
        RV_OVER(RV_DIFFERENT,T0,0,
            rv_addi(e,VI_COLLECT,0,0);
            rv_j(e,0,v->io->scan));
    } else RV_OVER(RV_DIFFERENT,T0,0,vc_reclaim(e,1));
    rv_i(e,0x67,0,0,RA,0);

    virt_label(e,&v->io->wait);
    vc_ld(e,T0,VC_CELL,VW_READY);
    RV_OVER(RV_SAME,T0,0,
        if(v->io->scopes) vs_observe(e);
        vr_ticket(e,0);
        vc_ld(e,T0,VC_CELL,VW_VALUE);
        rv_sd(e,T0,A0);
        vc_ld(e,T0,VC_CELL,VW_FLAG);
        rv_sd(e,T0,VT_FLAG);
        vc_count(e,VW_READS);
        rv_j(e,0,v->io->reply));
    rv_sd(e,VC_ID,VW_PENDING);
    rv_addi(e,T0,0,VC_SLEEP);
    rv_sd(e,T0,VT_DONE);
    vc_count(e,VW_SLEEPS);
    rv_j(e,0,v->select_next);
}

static void vw_values(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_ld(e,T0,A0);
    rv_addi(e,T1,0,0);
    if(v->io->state_workers) {
        /* Waiting only changes the error type. The success branch keeps
           its entire tag, even when the same ticket is read again. */
        rv_addi(e,T2,0,VT_OK);
        RV_OVER(RV_DIFFERENT,16,T2,rv_ld(e,T1,VT_FLAG));
    }
    rv_addi(e,T2,0,VT_FAIL);
    RV_OVER(RV_DIFFERENT,16,T2,
        /* Insert an execution_failed bit between err and its payload. */
        rv_ld(e,T1,VT_FLAG);
        rv_i(e,19,T1,1,T1,1);
        rv_addi(e,T1,T1,-1));
    rv_addi(e,T2,0,VT_ERROR);
    RV_OVER(RV_DIFFERENT,16,T2,
        rv_addi(e,T0,0,STOP_RESOURCE);
        rv_addi(e,T1,0,3)); /* err(stopped(resource)) */
    if(v->io->scopes) {
        rv_addi(e,T2,0,VS_CHILD_FAILED);
        RV_OVER(RV_DIFFERENT,16,T2,
            rv_addi(e,T0,0,STOP_CHILD);
            rv_addi(e,T1,0,3));
    }
    if(v->io->cancels||v->io->scopes) {
        rv_addi(e,T2,0,VW_CANCELLED);
        RV_OVER(RV_DIFFERENT,16,T2,
            rv_addi(e,T0,0,STOP_CANCELLED);
            rv_addi(e,T1,0,3));
    }
}

/* x16 carries VT_OK, VT_FAIL, cancellation or a checked resource stop. Faults have
   already been redirected to the root. Publish once, then wake all readers
   at WAIT itself. Like the interpreter, charge the resumed read without
   evaluating the ticket expression again. Its saved A0 is still a root. */
static void vw_complete(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_ld(e,VC_ID,VW_OUTPUT);
    RvLocal root=rv_when(e,RV_SAME,VC_ID,0);
    vw_index(e);
    vc_ld(e,T0,VC_CELL,VW_TOKEN);
    RV_OVER(RV_SAME,T0,VC_ID,rv_j(e,0,v->fatal));
    vc_ld(e,T0,VC_CELL,VW_READY);
    RV_OVER(RV_SAME,T0,0,rv_j(e,0,v->fatal));
    vw_values(e);
    if(v->io->issues) {
        rv_ld(e,T2,VS_HEAD);
        vc_sd(e,T2,VC_CELL,VW_PRODUCER); /* immutable report after ready */
    } else if(v->io->cancels||v->io->scopes) vc_sd(e,0,VC_CELL,VW_PRODUCER);
    vc_sd(e,T0,VC_CELL,VW_VALUE);
    vc_sd(e,T1,VC_CELL,VW_FLAG);
    vr_ticket(e,1);
    if(v->io->scopes) {
        if(v->io->state_workers) {
            vc_ld(e,T1,VC_CELL,VW_FLAG);
            rv_i(e,19,T1,7,T1,1); /* only outer err is an unread failure */
        }
        vc_sd(e,0,VC_CELL,VS_UNREAD);
        rv_ld(e,T0,VS_OWNER);
        RV_OVER(RV_SAME,T0,0,
            RV_OVER(RV_SAME,T1,0,vc_ld(e,T0,T0,VC_SERIAL); vc_sd(e,T0,VC_CELL,VS_UNREAD)));
    }
    rv_addi(e,T0,0,1);
    vc_sd(e,T0,VC_CELL,VW_READY);
    rv_ld(e,VC_CHILD,VT_NEXT);
    int scan=e->pc;
    vc_ld(e,T0,VC_CHILD,VW_PENDING);
    RV_OVER(RV_DIFFERENT,T0,VC_ID,
        vc_ld(e,T0,VC_CHILD,VT_DONE);
        rv_addi(e,T1,0,VC_SLEEP);
        RV_OVER(RV_DIFFERENT,T0,T1,
            vc_sd(e,0,VC_CHILD,VW_PENDING);
            vc_sd(e,VC_CHILD,VC_CHILD,VC_RETRY);
            vc_sd(e,0,VC_CHILD,VT_DONE)));
    vc_ld(e,VC_CHILD,VC_CHILD,VT_NEXT);
    RV_OVER(RV_SAME,VC_CHILD,SP,rv_j(e,0,scan));
    rv_here(e,&root);
}
