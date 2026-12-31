/* Both engines publish the same live roots, including pending cleanup
   handlers. Each frame layout supplies its own capacity and slot lookup. */
static void gc_machine_roots(GcScan *scan,CoreMachine *m) {
    gc_mark(scan,m->channel_wait,GC_CHANNEL,1);
    gc_mark(scan,m,GC_RAW,0);
    gc_value(scan,&m->result);
    gc_mark(scan,m->issue_link,GC_ISSUE_LINK,1);
    gc_mark(scan,m->ticket,GC_RECEIPT,1); gc_mark(scan,m->reason_cell,GC_VALUE,1);
    int capacity=core_frame_capacity(m);
    for(int d=1;d<=capacity;++d) {
        CoreFrame *frame=core_frame(m,d);
        if(!frame->active) { *frame=(CoreFrame){0}; continue; }
        gc_mark(scan,frame->values,GC_RAW,0); gc_mark(scan,frame->loops,GC_RAW,0);
        for(int k=0;k<frame->live;++k) gc_value(scan,frame->values+k);
        for(int k=0;k<frame->iterators;++k) gc_value(scan,&frame->loops[k].collection);
    }
}
static void gc_core_roots(GcScan *scan) {
    /* A root may return a heap value while its children still run. */
    if(task_run->head&&!task_run->root->depth) gc_value(scan,&task_run->root->result);
    for(CoreMachine *m=task_run->head;m;m=m->next) {
        gc_machine_roots(scan,m);
        for(CoreMachine *pending=m->cleanups;pending;pending=pending->next) gc_machine_roots(scan,pending);
    }
}
