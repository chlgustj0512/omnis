typedef struct { Value collection; unsigned index,count; } CoreIterator;
typedef struct {
    Value *values; int capacity; CoreIterator *loops; int loop_capacity;
    int active,live,iterators,fn,pc,sp;
} CoreFrame;
static int core_frame_cells(const CoreFunction *f) {
#ifdef OM_WIDE_LOCALS
    return frame_width(f)+f->stack_size+1;
#else
    return f->slots+f->stack_size+1;
#endif
}
/* Match the two allocations in core_enter. Inactive frames may still have
   reusable storage until the next collection. Never retain those pointers. */
static size_t core_frame_bytes(const CoreFunction *f,const CoreFrame *reuse) {
    int cells=core_frame_cells(f);
    size_t bytes=0;
    if(!reuse || !reuse->values || cells>reuse->capacity)
        bytes=sizeof(Allocation)+(size_t)cells*sizeof(Value);
    if(f->iterators && (!reuse || f->iterators>reuse->loop_capacity))
        bytes+=sizeof(Allocation)+(size_t)f->iterators*sizeof(CoreIterator);
    return bytes;
}
typedef struct CoreMachine CoreMachine;
typedef struct Channel Channel;
struct Channel {
    Value item; /* First field: the GC traces exactly the buffered value. */
    CoreMachine *owner[2];
    Channel *next[2];
    Channel **previous[2];
    unsigned bound[2],serial;
    int direct,permit,end; Type element;
};
/* Only the owner updates its stack and PC. A parked operation publishes
   its verified site and operand slot. Its endpoint is replaced exactly
   once on a successful rendezvous, without retaining a pointer to a frame. */
typedef struct { CoreInst *site; int pc,slot; } ChannelRequest;
struct CoreMachine {
    CoreFrame first,*deeper;
    int depth,frame_limit;
    /* A suspended instruction cannot also have a terminal result. */
    union { Value result; Value transfer; };
    Value *ticket,*reason_cell,*waiting;
    Type wait_type;
    unsigned long ticks;
    unsigned fuel, cancel_requested,serial;
    int chunk_wait;
    CoreMachine *next,*owner,*cleanups;
    TaskIssueLink *issue_link;
    unsigned is_scope,children,unobserved,stop_reason,file_slot;
    int closing;
    Channel *channels[2];
    ChannelRequest request;
};
enum { CHUNK_RUNNING,CHUNK_PARKED,CHUNK_RETRY };
static CoreMachine main_machine;
static CoreFrame main_deeper[MAX_DEPTH-1];
/* Allocation sets the capacity, including the embedded first frame.
   Lookup and collection must agree even on a parked or closing task. */
static CoreFrame *core_frame(CoreMachine *m,int depth) {
    if(depth==1) return &m->first;
    core_require(m->deeper!=NULL&&depth>1&&depth<=m->frame_limit);
    return &m->deeper[depth-2];
}

/* While parked the cell is typed as the endpoint. Only the completed
   direct receive holds the operation's result instead. */
static int channel_delivered(const CoreMachine *m) {
    return m->request.site && m->transfer.type==m->request.site->type;
}
static int suspended_pc(const CoreMachine *m,int depth,const CoreFrame *frame) {
    return frame->pc+(depth==m->depth && channel_delivered(m));
}

/* Both engines publish the same live roots, including pending cleanup
   handlers. Each machine records its own reserved frame count. */
static void gc_machine_roots(GcScan *scan,CoreMachine *m) {
    gc_mark(scan,m,GC_RAW,0);
    gc_value(scan,m->request.site?&m->transfer:&m->result);
    gc_mark(scan,m->issue_link,GC_ISSUE_LINK,1);
    gc_mark(scan,m->ticket,GC_RECEIPT,1); gc_mark(scan,m->reason_cell,GC_VALUE,1);
    for(int d=1;d<=m->frame_limit;++d) {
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
