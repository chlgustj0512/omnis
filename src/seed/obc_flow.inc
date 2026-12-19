/* Verify initialization on every path. A join keeps only definitions that
   all predecessors have supplied. Store bitmaps at basic-block entries. */
/* A word may be omitted at block boundaries only if every read of
   every bit in it follows an unconditional store in that same block.
   This is a property of the decoded control flow, never of frame reuse. */
typedef struct { int block; uint32_t written; } ObcColumn;
static ObcColumn *obc_columns(const CoreFunction *f,const int *index,int blocks,int words,int *stride) {
    size_t bytes=(size_t)words*sizeof(ObcColumn);
    if(words<2 || (size_t)blocks*(words-1)*sizeof(uint32_t)<=bytes+sizeof(Allocation)) return NULL;
    Allocation *base=allocations; size_t before=allocated;
    ObcColumn *columns=om_alloc(bytes);
    int block=0;
    for(int pc=0;pc<f->count;pc++) {
        if(index[pc]>=0) block=index[pc]+1;
        const CoreInst *i=f->code+pc;
        if(i->op!=IR_LOAD && i->op!=IR_STORE) continue;
        obc_expect(i->a>=0 && i->a<f->slots);
        ObcColumn *word=columns+i->a/32;
        if(word->block<0) continue; /* some read requires an incoming bit */
        if(word->block!=block) { word->block=block; word->written=0; }
        uint32_t bit=UINT32_C(1)<<(i->a%32);
        if(i->op==IR_STORE) word->written|=bit;
        else if(!(word->written&bit)) word->block=-1;
    }
    /* Compact the scratch array in place into the list of retained word
       indices. Preserve the first word (including parameters) and all
       iterator words. ITER_NEXT writes its destination on only one edge. */
    int kept=0;
    for(int w=0;w<words;w++)
        if(!w || w*32<f->params || (f->iterators && w>=f->slots/32) || columns[w].block<0)
            columns[kept++].block=w;
    if((size_t)blocks*(words-kept)*sizeof(uint32_t)<=bytes+sizeof(Allocation)) {
        release_since(base,before);
        return NULL;
    }
    *stride=kept;
    return columns;
}
typedef struct {
    int words,stride,*index,*queue,queued;
    const ObcColumn *columns;
    uint32_t *entries;
    unsigned char *seen,*pending;
} ObcFlow;
static void obc_merge(ObcFlow *flow,int pc,const uint32_t *state) {
    int b=flow->index[pc];
    uint32_t *dst=flow->entries+(size_t)b*flow->stride;
    int changed=!flow->seen[b];
    /* Charge the full logical width even with packed entry rows. */
    obc_meter((unsigned)flow->words);
    for(int w=0;w<flow->stride;++w) {
        uint32_t incoming=state[flow->columns?flow->columns[w].block:w];
        uint32_t bits=flow->seen[b]?dst[w]&incoming:incoming;
        changed|=dst[w]!=bits; dst[w]=bits;
    }
    flow->seen[b]=1;
    if(changed&&!flow->pending[b]) { flow->pending[b]=1; flow->queue[flow->queued++]=pc; }
}
static int obc_destinations(const CoreInst *i,int to[3]) {
    switch(i->op) {
        case IR_JUMP: to[0]=i->a; return 1;
        case IR_SHORT: to[0]=i->b; return 1;
        case IR_ITER_NEXT: to[0]=i->c; return 1;
        case IR_TAG_BRANCH: to[0]=i->a; to[1]=i->b; return 2;
        case IR_BRANCH: to[0]=i->a; to[1]=i->b; to[2]=i->c; return 3;
        default: return 0;
    }
}
/* Backwards may-read proof for chunk admission. Every successor contributes,
   including loop back edges. The iteration variable is written only on the
   path that yields an item. The operand stack has its own exact live prefix. */
static int chunk_successors(CoreFunction *f,int pc,int to[3]) {
    CoreInst *i=&f->code[pc];
    int n=obc_destinations(i,to);
    if(i->op!=IR_JUMP&&i->op!=IR_BRANCH&&i->op!=IR_TAG_BRANCH&&
       i->op!=IR_RETURN&&i->op!=IR_END&&pc+1<f->count) to[n++]=pc+1;
    return n;
}
/* The optional task analysis borrows the same may-read proof, but must
   be able to give up without consuming the mandatory verifier's budget. */
static int slot_proof_charge(unsigned *remaining,unsigned amount) {
    if(!remaining) { obc_meter(amount);return 1; }
    if(amount>*remaining) { *remaining=0;return 0; }
    *remaining-=amount;
    return 1;
}
/* Optional task proof only. At each PC, 'prefix' conservatively covers
   every operand whose value may be observed. A pure, unused result does
   not need correlations between its inputs. No instruction is removed.
   Use the entire stack at effects, branch points and unknown operations. */
typedef struct { const int *depth; int *prefix; } SlotDemand;
static int slot_demand_prefix(const CoreFunction *f,int pc,const SlotDemand *d,const uint32_t *after) {
    const CoreInst *i=f->code+pc;
    int sp=d->depth[pc];
    if(sp<=0||pc+1>=f->count) return sp>0?sp:0;
    int need=d->prefix[pc+1];
    switch(i->op) {
        case IR_TICK:return need;
        case IR_LOAD: case IR_CONST:return need<sp?need:sp;
        case IR_STORE:
            if(truth_type(f->locals[i->a])&&!(after[i->a/32]&(UINT32_C(1)<<(i->a%32)))) return need;
            break;
        case IR_UNARY:
            if(i->b==EX_UNARY&&truth_type(i->a)&&equal(i->primitive,"not")) return need;
            break;
        case IR_BINARY:
            if(i->c==EX_BINARY&&truth_type(i->a)&&truth_type(i->b)&&
               (equal(i->primitive,"=")||equal(i->primitive,"!="))&&need<sp-1) return need;
            break;
        default:break;
    }
    return sp;
}
static int slot_observed(const SlotDemand *d,int pc) {
    return !d||d->prefix[pc+1]>d->depth[pc];
}
static int prepare_slot_liveness(CoreFunction *f,unsigned *remaining,SlotDemand *d) {
    int words=(f->slots+f->iterators+31)/32, count=f->count;
    if(!words) return 1;
    if(!slot_proof_charge(remaining,(unsigned)count)) return 0;
    f->needed_slots=om_alloc((size_t)count*words*sizeof(uint32_t));
    Allocation *base=allocations; size_t bytes=allocated;
    int *first=om_alloc((size_t)count*sizeof(int));
    int *work=om_alloc((size_t)count*sizeof(int));
    unsigned char *pending=om_alloc((size_t)count);
    typedef struct { int pc,next; } Pred;
    int edges=0,queued=count;
    for(int pc=0;pc<count;++pc) { int to[3]; edges+=chunk_successors(f,pc,to); }
    Pred *pred=om_alloc((size_t)edges*sizeof(Pred));
    edges=0;
    for(int pc=0;pc<count;++pc) {
        int to[3],n=chunk_successors(f,pc,to);
        for(int k=0;k<n;++k) {
            pred[edges]=(Pred){pc,first[to[k]]}; first[to[k]]=++edges;
        }
        work[pc]=pc; pending[pc]=1;
    }
    uint32_t *state=om_alloc((size_t)words*sizeof(*state));
    while(queued) {
        int pc=work[--queued],to[3],n=chunk_successors(f,pc,to);
        CoreInst *i=&f->code[pc]; pending[pc]=0;
        if(!slot_proof_charge(remaining,(unsigned)words*(unsigned)(n+1))) {
            release_since(base,bytes);
            return 0;
        }
        memset(state,0,(size_t)words*sizeof(*state));
        for(int k=0;k<n;++k) {
            const uint32_t *next=f->needed_slots+(size_t)to[k]*words;
            for(int w=0;w<words;++w) {
                uint32_t bits=next[w];
                if(i->op==IR_ITER_NEXT&&k==1&&i->b>=0&&w==i->b/32)
                    bits&=~(UINT32_C(1)<<(i->b%32));
                state[w]|=bits;
            }
        }
        int changed=0;
        if(d) {
            int height=slot_demand_prefix(f,pc,d,state);
            changed=d->prefix[pc]!=height;
            d->prefix[pc]=height;
        }
        if(i->op==IR_LOAD||i->op==IR_STORE||i->op==IR_ITER_INIT||i->op==IR_ITER_NEXT) {
            int bit=i->a+(i->op==IR_ITER_INIT||i->op==IR_ITER_NEXT?f->slots:0);
            uint32_t mask=UINT32_C(1)<<(bit%32);
            if(i->op==IR_LOAD) {
                /* An unused load must not kill a later use of this slot. */
                if(!truth_type(i->type)||pc+1>=count||slot_observed(d,pc)) state[bit/32]|=mask;
            }
            else if(i->op==IR_ITER_NEXT) state[bit/32]|=mask;
            else state[bit/32]&=~mask;
        }
        uint32_t *old=f->needed_slots+(size_t)pc*words;
        if(!changed&&!memcmp(old,state,(size_t)words*sizeof(*state))) continue;
        memcpy(old,state,(size_t)words*sizeof(*state));
        for(int link=first[pc];link;link=pred[link-1].next) {
            int before=pred[link-1].pc;
            if(!pending[before]) { pending[before]=1; work[queued++]=before; }
        }
    }
    release_since(base,bytes);
    return 1;
}
static void prepare_chunk_liveness(CoreFunction *f) {
    (void)prepare_slot_liveness(f,NULL,NULL);
}
static void verify_obc_flow(CoreFunction *f,int keep_masks) {
    Allocation *base=allocations; size_t base_bytes=allocated;
    int *index=om_alloc((size_t)f->count*sizeof(int)); index[0]=1;
    for(int pc=0;pc<f->count;++pc) {
        CoreInst *i=&f->code[pc]; int to[3],count=obc_destinations(i,to);
        for(int d=0;d<count;++d) {
            obc_expect(to[d]>pc||f->code[to[d]].op==IR_TICK);
            index[to[d]]=1;
        }
        if((count||i->op==IR_RETURN||i->op==IR_END)&&pc+1<f->count) index[pc+1]=1;
    }
    int words=(f->slots+f->iterators+31)/32;
    if(!words) { release_since(base,base_bytes); return; }
    int blocks=0;
    for(int pc=0;pc<f->count;++pc) index[pc]=index[pc]?blocks++:-1;
    /* Runtime root trimming consumes every logical bit, including those
       not read by instructions. Such masks must stay complete. */
    int stride=words;
    ObcColumn *columns=keep_masks?NULL:obc_columns(f,index,blocks,words,&stride);
    uint32_t *entries=om_alloc((size_t)blocks*stride*sizeof(uint32_t));
    if(keep_masks && blocks>1) {
        f->init_blocks=index; f->init_masks=entries;
        base=allocations; base_bytes=allocated;
    }
    Type *iter=om_alloc((size_t)f->iterators*sizeof(Type));
    for(int pc=0;pc<f->count;++pc) {
        CoreInst *i=&f->code[pc];
        if(i->op==IR_ITER_INIT||i->op==IR_ITER_NEXT) {
            obc_expect(!iter[i->a]||iter[i->a]==i->type); iter[i->a]=i->type;
        }
    }
    ObcFlow flow={.words=words,.stride=stride,.columns=columns,.index=index,
        .queue=om_alloc((size_t)blocks*sizeof(int)),.entries=entries,
        .seen=om_alloc((size_t)blocks),.pending=om_alloc((size_t)blocks)};
    uint32_t *state=om_alloc((size_t)words*sizeof(*state));
    for(int k=0;k<f->params;++k) state[k/32]|=UINT32_C(1)<<(k%32);
    obc_merge(&flow,0,state);
    while(flow.queued) {
        int pc=flow.queue[--flow.queued],b=index[pc]; flow.pending[b]=0;
        const uint32_t *row=flow.entries+(size_t)b*stride;
        if(columns) {
            /* Missing bits start uninitialized on every visit. The ordinary
               per-instruction verifier still checks every LOAD and NEXT. */
            memset(state,0,(size_t)words*sizeof(*state));
            for(int w=0;w<stride;w++) state[columns[w].block]=row[w];
        } else memcpy(state,row,(size_t)words*sizeof(*state));
        for(;;) {
            obc_meter(1);
            CoreInst *i=&f->code[pc]; int bit=i->a;
            if(i->op==IR_ITER_INIT||i->op==IR_ITER_NEXT) bit+=f->slots;
            if(i->op==IR_LOAD||i->op==IR_ITER_NEXT) obc_expect((state[bit/32]&(UINT32_C(1)<<(bit%32)))!=0);
            if(i->op==IR_STORE||i->op==IR_ITER_INIT) state[bit/32]|=UINT32_C(1)<<(bit%32);
            int to[3],count=obc_destinations(i,to);
            for(int d=0;d<count;++d) obc_merge(&flow,to[d],state);
            if(i->op==IR_ITER_NEXT && i->b>=0) state[i->b/32]|=UINT32_C(1)<<(i->b%32);
            if(i->op==IR_JUMP||i->op==IR_TAG_BRANCH||i->op==IR_BRANCH||i->op==IR_RETURN||i->op==IR_END) break;
            ++pc;
            if(index[pc]>=0) { obc_merge(&flow,pc,state); break; }
        }
    }
    release_since(base,base_bytes);
}
