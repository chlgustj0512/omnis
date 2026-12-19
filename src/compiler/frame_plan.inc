/* An instruction names a logical declaration, including in OBC and traces.
   Reuse a cell only when every access is in one basic block, starting with
   a store. Thus even a jump back into that block must overwrite the cell
   before reading it. Inputs, iterator destinations and values crossing a
   block boundary retain private cells. Never delete or reorder an effect. */
static int obc_destinations(const CoreInst *i,int to[3]);
static int frame_operand(const CoreInst *i) {
    if(i->op==IR_LOAD||i->op==IR_STORE) return i->a;
    if(i->op==IR_ITER_NEXT) return i->b;
    return -1;
}
/* A channel endpoint, receipt or file capability can affect another actor
   even without a subsequent LOAD. Do not shorten those roots, including
   handles nested in user records. Recursive/unknown shapes stay private. */
static int ordinary_value(Type t,signed char *memo,int depth) {
    if(memo[t]) return memo[t]>0;
    if(depth>128) return 0; /* Same expansion bound as value rendering. */
    memo[t]=-1;
    TypeInfo info=types[t];
    switch(info.family) {
        case F_PLAIN: break;
        case F_RESULT:
            if(!ordinary_value(info.second,memo,depth+1)) return 0;
            /* fall through */
        case F_OPTION: case F_OBSERVATION: case F_LIST: case F_ARRAY:
            if(!ordinary_value(info.first,memo,depth+1)) return 0;
            break;
        case F_RECORD:
            for(int i=0;i<core_records[t].count;i++)
                if(!ordinary_value(core_records[t].fields[i],memo,depth+1)) return 0;
            break;
        default: return 0;
    }
    memo[t]=1;
    return 1;
}
static void plan_frame(CoreFunction *f) {
    /* Skip the pass for small frames unless even a doubled (tagged)
       device frame could exceed its 254-cell envelope. */
    if(f->slots<=f->params+1 ||
       (f->slots<=MAX_PARAMS && 1+f->slots+f->iterators+f->stack_size<=127)) return;
    Allocation *start=allocations; size_t initial=allocated;
    FramePlan *plan=om_alloc(frame_plan_bytes(f));
    Allocation *base=allocations; size_t bytes=allocated;
    unsigned char *entry=om_alloc((size_t)f->count);
    for(int pc=0;pc<f->count;pc++) {
        CoreInst *i=&f->code[pc];
        int to[3],count=obc_destinations(i,to);
        for(int j=0;j<count;j++) {
            core_require(to[j]>=0 && to[j]<f->count);
            entry[to[j]]=1;
        }
        if((count||i->op==IR_RETURN||i->op==IR_END)&&pc+1<f->count) entry[pc+1]=1;
    }
    typedef struct { int block,first,last; } Span;
    Span *span=om_alloc((size_t)f->slots*sizeof(*span));
    int block=1;
    for(int pc=0;pc<f->count;pc++) {
        if(entry[pc]) ++block;
        CoreInst *i=&f->code[pc];
        int k=frame_operand(i);
        if(k<0) continue;
        core_require(k<f->slots);
        Span *s=span+k;
        if(!s->block && k>=f->params && i->op==IR_STORE) {
            s->block=block; s->first=pc;
        }
        if(s->block!=block || i->op==IR_ITER_NEXT) s->block=-1;
        s->last=pc;
    }
    int *map=plan->cells,*head=map+f->slots,*next=head+f->slots;
    signed char *memo=om_alloc((size_t)type_count);
    for(int k=0;k<f->slots;k++) {
        if(span[k].block>0 && !ordinary_value(f->locals[k],memo,0)) span[k].block=-1;
        if(span[k].block<=0) map[k]=plan->width++;
    }
    /* The free lists are indexed by exact type. Head and next contain
       one-based indices so a zero-initialized entry means empty. */
    int *available=om_alloc((size_t)type_count*sizeof(*available));
    for(int pc=0;pc<f->count;pc++) {
        int k=frame_operand(&f->code[pc]);
        if(k<0 || span[k].block<=0) continue;
        int *pool=available+f->locals[k];
        if(pc==span[k].first) {
            if(*pool) { map[k]=*pool-1; *pool=head[map[k]]; }
            else map[k]=plan->width++;
        }
        if(pc==span[k].last) { head[map[k]]=*pool; *pool=map[k]+1; }
    }
    if(plan->width==f->slots) { release_since(start,initial); return; }
    release_since(base,bytes);
    /* Reverse map for logical initialization and chunk liveness bitmaps. */
    memset(head,0,(size_t)plan->width*sizeof(*head));
    for(int k=0;k<f->slots;k++) {
        next[k]=head[map[k]]; head[map[k]]=k+1;
    }
    f->plan=plan;
}
static int frame_keep(const CoreFunction *f,const uint32_t *mask,int cell) {
    if(!f->plan) return !!(mask[cell/32]&(UINT32_C(1)<<(cell%32)));
    const int *head=f->plan->cells+f->slots,*next=head+f->slots;
    for(int k=head[cell]-1;k>=0;k=next[k]-1)
        if(mask[k/32]&(UINT32_C(1)<<(k%32))) return 1;
    return 0;
}
