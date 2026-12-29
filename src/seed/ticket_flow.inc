/* Conditional on successful admission at one start/scope instruction.
   Follow that single identity through the already type-checked instructions.
   A syntactic wait is not proof that a task finished or that its result was
   handled. Never execute a guest instruction or infer a scheduling order. */
/* The first pass retains the state before each feasible offer. The second
   pass marks exactly one issue, keeping its caller stack and loop cursors. */
typedef struct TfState TfState;
typedef struct { TfState *seeds; int refused,partial; } TfOrigin;
typedef struct { int *depth; TfOrigin *origins; unsigned char *pending,*reread; } TfGraph;
typedef struct { int fn,pc; } TfPoint;
enum { TF_WAIT,TF_DROP,TF_RETURN,TF_HANDOFF,TF_REVIEW,TF_CANCEL,TF_CALL,TF_FORWARD,TF_SHARE,TF_MARKS };
static const char *const tf_marks[]={"wait","drop","returned","handoff","review","cancel","call","forward","share"};
static const char *const tf_classes[]={"wait","drop","returned","handoff","mixed","review","refused"};
typedef struct {
    TfPoint sample[TF_MARKS];
    unsigned marks;
    const char *reason;
    int states,rounds,adjusted,splits,merged;
} TfFinding;
typedef struct TfValue *TfRef;
struct TfValue { int kind,has; TfRef next; union { int count; int64_t integer; }; TfRef parts[]; };
enum { TF_HANDLE,TF_TRUTH,TF_FIRST,TF_SECOND,TF_CONTAINER,TF_LIST,TF_CURSOR,TF_NEGATIVE,TF_OVER,TF_NUMBER };
enum { TF_EXACT=128 };
static struct TfValue tf_handle={.kind=TF_HANDLE,.has=1};
enum { TF_AND,TF_OR,TF_EQ,TF_NE,TF_NOT,TF_OPERATORS };
enum { TF_NO=1<<LOGIC_FALSE,TF_YES=1<<LOGIC_TRUE,TF_UNDECIDED=1<<LOGIC_UNKNOWN };
/* Intern the seven nonempty subsets. A definite language value "unknown"
   has one bit. An unobserved input can have two or three bits. */
#define TF_SET(bits) &(struct TfValue){.kind=TF_TRUTH,.count=(bits)}
static TfRef const tf_sets[]={NULL,TF_SET(1),TF_SET(2),TF_SET(3),TF_SET(4),TF_SET(5),TF_SET(6),TF_SET(7)};
#undef TF_SET
static int tf_mask(TfRef v,Type t) {
    int domain=t==TY_LOGIC?7:3;
    int mask=v&&v->kind==TF_TRUTH?(v->count&domain):0;
    return mask?mask:domain;
}
/* Caller points at the immutable state just before a synchronous call.
   Keeping it in the key prevents returning to an unrelated call site. */
struct TfState {
    int fn,pc,depth,shared,worker;
    TfState *caller,*next,*pending,*origin;
    TfRef cells[];
};
enum { TF_BUCKETS=1024,TF_LIMIT=32768,TF_TOTAL=2000000,TF_SPACE=8388608 };
enum { TF_SPLIT_LIMIT=64,TF_EMPTY=0,TF_LAST,TF_KNOWN,TF_SPLIT,TF_MERGED };
enum { TF_LAST_USE=0,TF_USED_AGAIN,TF_UNOBSERVED };
enum { TF_COPY_WIDTH=32,TF_COPY_PLANS=128,TF_COPY_WORK=500000 };
typedef struct { int fn,pc,left,math,from[TF_COPY_WIDTH]; uint32_t needs,truth; int64_t shift[TF_COPY_WIDTH]; } TfCopy;
typedef struct {
    TfCopy *copies;
    int used,rounds,adjusted,splits,merged;
    TfGraph *graph;
    int entry,width,work,starts,scanned,all_partial;
    const char *incomplete;
    unsigned char rules[64],truth[TF_OPERATORS][3][3],reads[32];
    TfRef *scratch,*resume;
} TfPlan;
typedef struct {
    TfPlan *plan;
    TfState *queue,*unfinished,*seen[TF_BUCKETS];
    TfRef values[TF_BUCKETS];
    TfFinding result;
    size_t base;
    int covered,stopped,interrupted,fn,pc,scanning,worker;
} TfSearch;
static void tf_mark(TfSearch *s,int mark,const char *reason) {
    if(s->scanning&&mark==TF_REVIEW) s->interrupted=1;
    unsigned flag=1u<<mark;
    if(!(s->result.marks&flag)) s->result.sample[mark]=(TfPoint){s->fn,s->pc};
    s->result.marks|=flag;
    if(reason&&!s->result.reason) s->result.reason=reason;
}
static int tf_room(TfSearch *s,size_t bytes) {
    if(s->stopped) return 0;
    if(bytes+sizeof(Allocation)>available_bytes()||allocated-s->base+bytes+sizeof(Allocation)>TF_SPACE||
       s->result.states>=TF_LIMIT||s->plan->work>=TF_TOTAL) {
        tf_mark(s,TF_REVIEW,"analysis-limit"); s->stopped=1; return 0;
    }
    return 1;
}
static unsigned tf_hash(unsigned h,TfRef const *items,int n) {
    for(int k=0;k<n;++k) h=(h^(unsigned)((uintptr_t)items[k]>>3))*16777619u;
    return (h^(h>>16))&(TF_BUCKETS-1);
}
static int tf_has(TfRef v) { return v&&v->has; }
static int tf_any(TfRef const *items,int n) {
    for(int k=0;k<n;++k) if(tf_has(items[k])) return 1;
    return 0;
}
static TfRef tf_pack(TfSearch *s,int kind,TfRef *items,int n) {
    int has=tf_any(items,n);
    if(kind==TF_CONTAINER&&!has) return NULL;
    if(kind==TF_LIST&&n>TF_EXACT) {
        if(has) tf_mark(s,TF_REVIEW,"sequence-limit");
        return NULL;
    }
    unsigned h=tf_hash((unsigned)kind,items,n);
    size_t bytes=(size_t)n*sizeof(TfRef);
    for(TfRef v=s->values[h];v;v=v->next)
        if(v->kind==kind&&v->count==n&&!memcmp(v->parts,items,bytes)) return v;
    if(!tf_room(s,sizeof(struct TfValue)+bytes)) return NULL;
    TfRef v=om_alloc(sizeof(*v)+bytes);
    v->kind=kind; v->has=has; v->count=n;
    memcpy(v->parts,items,bytes); v->next=s->values[h]; s->values[h]=v; return v;
}
static TfRef tf_variant(TfSearch *s,int side,TfRef payload) {
    return tf_pack(s,side?TF_SECOND:TF_FIRST,&payload,1);
}
/* Integer facts are exact while they fit the bounded analysis. A value
   outside this range keeps its budget class, never a wrapped integer. */
#define TF_INTEGER_LIMIT (INT64_MAX/4)
#define TF_SHIFT_LIMIT (INT64_C(1)<<45)
static int tf_known(TfRef value) { return value&&value->kind==TF_NUMBER; }
static int tf_small(TfRef v) {
    return tf_known(v)&&v->integer>=0&&v->integer<=TF_EXACT?(int)v->integer:-1;
}
static int tf_budget_denied(TfRef v) {
    return v&&(v->kind==TF_NEGATIVE||v->kind==TF_OVER||
               (tf_known(v)&&(v->integer<0||v->integer>UINT_MAX)));
}
static int tf_signed(Number v,int64_t *value) {
    uint64_t mag;
    if(!num_nonnegative_i64(v.sign<0?num_neg(v):v,&mag)||mag>(uint64_t)TF_INTEGER_LIMIT) return 0;
    *value=v.sign<0?-(int64_t)mag:(int64_t)mag;
    return 1;
}
static TfRef tf_number(TfSearch *s,int64_t n) {
    if(n < -TF_INTEGER_LIMIT||n>TF_INTEGER_LIMIT)
        return tf_pack(s,n<0?TF_NEGATIVE:TF_OVER,s->plan->scratch,0);
    uint64_t bits=(uint64_t)n;
    unsigned h=(unsigned)((bits^(bits>>32))*2654435761u)&(TF_BUCKETS-1);
    for(TfRef v=s->values[h];v;v=v->next)
        if(tf_known(v)&&v->integer==n) return v;
    if(!tf_room(s,sizeof(struct TfValue))) return NULL;
    TfRef v=om_alloc(sizeof(*v));
    v->kind=TF_NUMBER;v->integer=n;v->next=s->values[h];s->values[h]=v;
    return v;
}
static TfRef tf_constant(TfSearch *s,Number v) {
    int64_t n;
    if(tf_signed(v,&n)) return tf_number(s,n);
    return tf_pack(s,v.sign<0?TF_NEGATIVE:TF_OVER,s->plan->scratch,0);
}
static TfRef tf_binary_integer(TfSearch *s,CoreInst *i,TfRef left,TfRef right) {
    const char *op=i->primitive;
    if((equal(op,"/")||equal(op,"%"))&&tf_known(right)&&!right->integer) {
        tf_mark(s,TF_REVIEW,"zero-divisor");return NULL;
    }
    if(!tf_known(left)||!tf_known(right)) {
        /* Combining an out-of-range magnitude with another operand can
           change both its sign and admission class. Keep this path open. */
        if(i->type==TY_INTEGER&&(equal(op,"+")||equal(op,"-"))&&
           ((left&&!tf_known(left))||(right&&!tf_known(right)))) tf_mark(s,TF_REVIEW,"integer-range");
        return NULL;
    }
    int64_t a=left->integer,b=right->integer;
    if(i->type==TY_INTEGER) {
        /* Each operand is bounded to one quarter of INT64_MAX. */
        if(equal(op,"+")) return tf_number(s,a+b);
        if(equal(op,"-")) return tf_number(s,a-b);
        /* Zero was rejected above and a cannot be INT64_MIN. */
        if(equal(op,"%")) return tf_number(s,a%b);
    }
    if(i->type==TY_BOOLEAN) {
        int test;
        if(equal(op,"=")) test=a==b;
        else if(equal(op,"!=")) test=a!=b;
        else if(equal(op,"<")) test=a<b;
        else if(equal(op,"<=")) test=a<=b;
        else if(equal(op,">")) test=a>b;
        else if(equal(op,">=")) test=a>=b;
        else return NULL;
        return tf_sets[test?TF_YES:TF_NO];
    }
    return NULL;
}
static TfRef tf_literal(TfSearch *s,CoreInst *i) {
    return i->type==TY_INTEGER?tf_constant(s,i->literal->number):!truth_type(i->type)?NULL:
           tf_sets[1<<i->literal->boolean];
}
/* Each supported expression has at most one incoming slot and one
   exact signed offset. The index above the last literal means constant
   zero. It is private to the proof and never serialized into bytecode. */
typedef struct { int from; int64_t shift; } TfTerm;
static int tf_shift_fits(int64_t v) { return v>=-TF_SHIFT_LIMIT&&v<=TF_SHIFT_LIMIT; }
static int tf_term_constant(CoreFunction *f,TfTerm t,int64_t *value) {
    if(t.from<=f->slots) return 0;
    int pc=t.from-f->slots-1;
    int64_t number=0;
    if(pc!=f->count) {
        CoreInst *i=f->code+pc;
        if(i->op!=IR_CONST||i->type!=TY_INTEGER||!tf_signed(i->literal->number,&number)) return 0;
    }
    *value=number+t.shift;
    return tf_shift_fits(*value);
}
static int tf_linear(CoreFunction *f,CoreInst *op,TfTerm *left,TfTerm right) {
    if(op->a!=TY_INTEGER||op->b!=TY_INTEGER||op->type!=TY_INTEGER||op->c!=EX_BINARY) return 0;
    int add=equal(op->primitive,"+");
    if(!add&&!equal(op->primitive,"-")) return 0;
    int64_t a,b;
    if(tf_term_constant(f,right,&b)) {
        if(tf_term_constant(f,*left,&a)) *left=(TfTerm){f->slots+f->count+1,a};
        else if(left->from>f->slots) return 0;
        left->shift+=add?b:-b;
    } else if(add&&right.from<=f->slots&&tf_term_constant(f,*left,&a)) {
        *left=right;left->shift+=a;
    } else return 0;
    return tf_shift_fits(left->shift);
}
/* Reject unknown control flow and side effects. Build the one-pass
   mapping in assignment order, including overwritten and swapped slots. */
static int tf_build_transfer(CoreFunction *f,int pc,int exit,int left,TfCopy *memo) {
    int n=f->slots,sp=0,math=0,wide=0,links[TF_COPY_WIDTH];
    int64_t shifts[TF_COPY_WIDTH];
    TfTerm locals[TF_COPY_WIDTH],stack[128];
    uint32_t needs=0,truth=0;
    for(int k=0;k<n;++k) locals[k]=(TfTerm){k+1,0};
    for(int j=pc+1;j<exit-1;++j) {
        CoreInst *op=f->code+j;
        int64_t literal;
        switch(op->op) {
            case IR_TICK:break;
            case IR_LOAD:
                stack[sp]=locals[op->a];
                if(truth_type(op->type)&&stack[sp].from<=n) truth|=UINT32_C(1)<<(stack[sp].from-1);
                if(op->type==TY_INTEGER&&stack[sp].from<=n) needs|=UINT32_C(1)<<(stack[sp].from-1);
                ++sp;break;
            case IR_CONST:
                if(op->type==TY_INTEGER&&(!tf_signed(op->literal->number,&literal)||!tf_shift_fits(literal))) wide=1;
                stack[sp++]=(TfTerm){n+j+1,0};break;
            case IR_UNARY:
                if(sp<1||op->type!=TY_INTEGER||op->a!=TY_INTEGER||op->b!=EX_UNARY||
                   !equal(op->primitive,"-")||!tf_term_constant(f,stack[sp-1],&literal)) return 0;
                stack[sp-1]=(TfTerm){n+f->count+1,-literal};math=1;break;
            case IR_BINARY:
                if(sp<2||!tf_linear(f,op,stack+sp-2,stack[sp-1])) return 0;
                --sp;math=1;break;
            case IR_STORE:
                if(!sp) return 0;
                locals[op->a]=stack[--sp];break;
            default:return 0;
        }
    }
    if(sp||(math&&wide)) return 0;
    for(int k=0;k<n;++k) { links[k]=locals[k].from;shifts[k]=locals[k].shift; }
    memo->math=math;memo->needs=math?needs:0;memo->truth=truth;
    int guest=0,adjusted=0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    guest=om_repeat_links(links,n,left,n+f->count+1,memo->from);
    if(math) adjusted=om_repeat_shifts(links,shifts,n,left,memo->shift);
#endif
    for(int k=0;k<n;++k) {
        int at=k+1;
        int64_t total=0;
        /* At most 128 terms of magnitude 2^45 fit exactly in int64_t. */
        for(int j=0;j<left&&at<=n;++j) { total+=shifts[at-1];at=links[at-1]; }
        if(!guest) memo->from[k]=at;
        else if(memo->from[k]!=at) om_fail("E_BIND_PROFILE","반복 뒤의 값 전달 경로가 일치하지 않습니다.");
        if(!adjusted) memo->shift[k]=total;
        else if(memo->shift[k]!=total) om_fail("E_BIND_PROFILE","반복 뒤의 정수 증감량이 일치하지 않습니다.");
    }
    return 1;
}
static int tf_transfer(TfSearch *s,TfState *a,CoreInst *i,int left) {
    TfPlan *p=s->plan;
    CoreFunction *f=core_functions+a->fn;
    int pc=a->pc,n=f->slots,exit=i->c;
    if(!p->copies||left<2||left>TF_EXACT||n<1||n>TF_COPY_WIDTH||
       pc<1||exit<=pc+1||exit-pc>128||p->graph[a->fn].depth[pc]!=0||
       f->code[pc-1].op!=IR_TICK||f->code[exit-1].op!=IR_JUMP||f->code[exit-1].a!=pc-1) return 0;
    TfCopy *memo=NULL;
    for(int j=0;j<p->used;++j) {
        TfCopy *m=p->copies+j;
        if(m->fn==a->fn&&m->pc==pc&&m->left==left) { memo=m;break; }
    }
    if(!memo) {
        if(p->used==TF_COPY_PLANS) return 0;
        memo=p->copies+p->used;
        if(!tf_build_transfer(f,pc,exit,left,memo)) return 0;
        ++p->used;
        memo->fn=a->fn;memo->pc=pc;memo->left=left;
    }
    /* Only reuse a plan when this particular invocation has the needed
       exact input values. Keep 128 increments of headroom for all prefixes. */
    for(int k=0;k<n;++k) if(memo->needs&(UINT32_C(1)<<k)) {
        TfRef v=a->cells[k];
        if(!tf_known(v)||v->integer< -TF_INTEGER_LIMIT/2||v->integer>TF_INTEGER_LIMIT/2) return 0;
    }
    /* Give an unresolved copy source its first real load. After that,
       the repeated transfer may safely copy the chosen value to aliases. */
    if(memo->truth&&s->result.splits<TF_SPLIT_LIMIT&&p->graph[a->fn].reread)
        for(int k=0;k<n;++k) if(memo->truth&(UINT32_C(1)<<k)) {
            int mask=tf_mask(a->cells[k],f->locals[k]);
            if(mask&(mask-1)) return 0;
        }
    /* Bound even the logical work represented by collapsed states. The
       runtime retains its own tick, dispatch, cancellation and fuel checks. */
    int instructions=(exit-pc+1)*left;
    if(instructions>TF_COPY_WORK-s->covered) {
        tf_mark(s,TF_REVIEW,"analysis-limit");s->stopped=1;
        return 1;
    }
    s->covered+=instructions;
    if(memo->math) s->result.adjusted+=left;
    else s->result.rounds+=left;
    for(int k=0;k<n;++k) {
        int at=memo->from[k]-1;
        TfRef value=at<n?a->cells[at]:at==n+f->count?tf_number(s,0):tf_literal(s,f->code+(at-n));
        if(s->stopped) return 1;
        if(memo->shift[k]) {
            core_require(tf_known(value));
            value=tf_number(s,value->integer+memo->shift[k]);
            if(s->stopped) return 1;
        }
        p->scratch[k]=value;
    }
    return 1;
}
static int tf_locals(CoreFunction *f) { return f->slots+f->iterators; }
static void tf_push(TfSearch *s,int fn,int pc,TfRef *cells,TfState *caller,int shared) {
    if(s->stopped) return;
    TfGraph *g=s->plan->graph+fn;
    core_require(pc>=0&&pc<core_functions[fn].count&&g->depth[pc]>=0);
    int n=tf_locals(core_functions+fn)+g->depth[pc];
    size_t bytes=(size_t)n*sizeof(TfRef);
    unsigned h=tf_hash((unsigned)fn*8191u+(unsigned)pc*31u+(unsigned)shared+(unsigned)((uintptr_t)caller>>3),cells,n);
    for(TfState *a=s->seen[h];a;a=a->next)
        if(fn==a->fn&&pc==a->pc&&caller==a->caller&&a->shared==shared&&a->worker==s->worker&&!memcmp(a->cells,cells,bytes)) return;
    if(!tf_room(s,sizeof(TfState)+bytes)) return;
    TfState *a=om_alloc(sizeof(*a)+bytes);
    a->fn=fn; a->pc=pc; a->caller=caller; a->depth=caller?caller->depth+1:0; a->shared=shared; a->worker=s->worker;
    memcpy(a->cells,cells,bytes);
    a->next=s->seen[h]; s->seen[h]=a; a->pending=s->queue; s->queue=a;
    ++s->result.states; ++s->plan->work;
}
static void tf_resume(TfSearch *s,int fn,int pc,TfState *before,TfRef value,int shared) {
    TfRef *cells=s->plan->resume;
    int slot=tf_locals(core_functions+fn)+s->plan->graph[fn].depth[pc+1]-1;
    core_require(before&&slot>=tf_locals(core_functions+fn));
    memcpy(cells,before->cells,(size_t)slot*sizeof(TfRef));
    cells[slot]=value;
    tf_push(s,fn,pc+1,cells,before->caller,shared);
}
static void tf_exit(TfSearch *s,TfState *a,TfRef value) {
    if(a->caller) {
        if(tf_has(value)) tf_mark(s,TF_FORWARD,NULL);
        tf_resume(s,a->caller->fn,a->caller->pc,a->caller,value,a->shared);
    } else if(!s->scanning) {
        if(tf_has(value)) tf_mark(s,a->worker?TF_HANDOFF:TF_RETURN,NULL);
        else tf_mark(s,a->shared?TF_HANDOFF:TF_DROP,NULL);
    }
}
static void tf_invoke(TfSearch *s,CoreInst *i,TfRef *stack,TfState *caller,int shared) {
    TfRef *args=s->plan->resume;
    memset(args,0,(size_t)tf_locals(core_functions+i->a)*sizeof(TfRef));
    for(int k=0;k<i->b;++k) args[i->arg_slots[k]]=stack[k];
    int saved=s->worker;
    if(!caller) s->worker=1;
    tf_push(s,i->a,0,args,caller,shared);
    s->worker=saved;
}
static TfRef tf_cursor(TfSearch *s,TfRef list,int position) {
    TfRef items[]={list,tf_number(s,position)};
    return tf_pack(s,TF_CURSOR,items,2);
}
static TfRef tf_combine(TfSearch *s,CoreInst *i,TfRef left,TfRef right) {
    int op=equal(i->primitive,"and")?TF_AND:equal(i->primitive,"or")?TF_OR:
           equal(i->primitive,"=")?TF_EQ:equal(i->primitive,"!=")?TF_NE:TF_NOT;
    int a=tf_mask(left,i->a),b=op==TF_NOT?TF_NO:tf_mask(right,i->b);
    /* In compiled programs IR_SHORT already consumed the decisive case.
       Never use this assumption for a standalone binary instruction. */
    if((op==TF_AND&&(a&TF_NO))||(op==TF_OR&&(a&TF_YES))) {
        tf_mark(s,TF_REVIEW,"short-circuit");return NULL;
    }
    int out=0;
    for(int x=0;x<3;++x) if(a&(1<<x))
        for(int y=0;y<3;++y) if(b&(1<<y)) out|=1<<s->plan->truth[op][x][y];
    return tf_sets[out];
}
static void tf_step(TfSearch *s,TfState *a) {
    int fn=s->fn=a->fn,pc=s->pc=a->pc;
    CoreFunction *f=core_functions+fn;
    CoreInst *i=f->code+pc;
    int sp=s->plan->graph[fn].depth[pc],next=pc+1,shared=a->shared;
    s->worker=a->worker;
    TfRef *cells=s->plan->scratch,*loops=cells+f->slots,*stack=loops+f->iterators;
    memcpy(cells,a->cells,(size_t)(tf_locals(f)+sp)*sizeof(TfRef));
    TfRef v=sp?stack[sp-1]:NULL;
    switch(i->op) {
        case IR_TICK: case IR_DROP:break;
        case IR_LOAD: {
            int slot=i->a;
            TfRef value=cells[slot];
            stack[sp]=value;
            unsigned char *reads=s->plan->graph[fn].reread;
            if(!reads||!truth_type(i->type)||reads[pc]==TF_UNOBSERVED) break;
            int mask=tf_mask(value,i->type);
            int key=mask|(reads[pc]==TF_USED_AGAIN?8:0)|(s->result.splits<TF_SPLIT_LIMIT?16:0);
            switch(s->plan->reads[key]) {
                case TF_LAST:
                    /* The stack still owns this read, but no path can see
                       the old slot again before another store. */
                    cells[slot]=NULL;
                    break;
                case TF_KNOWN:break;
                case TF_SPLIT:
                    ++s->result.splits;
                    for(int bit=1;bit<=TF_UNDECIDED;bit<<=1) if(mask&bit) {
                        cells[slot]=stack[sp]=tf_sets[bit];
                        tf_push(s,fn,next,cells,a->caller,shared);
                    }
                    return;
                case TF_MERGED:
                    /* Retain the entire set, never choose an arbitrary bit. */
                    ++s->result.merged;break;
                default:core_require(0);
            }
            break;
        }
        case IR_STORE:cells[i->a]=v;break;
        case IR_CONST:
            stack[sp]=tf_literal(s,i);
            break;
        case IR_JUMP:next=i->a;break;
        case IR_BRANCH: {
            int mask=tf_mask(v,i->type);
            if(mask&TF_NO) tf_push(s,fn,i->a,cells,a->caller,shared);
            if(mask&TF_YES) tf_push(s,fn,i->b,cells,a->caller,shared);
            if(mask&TF_UNDECIDED) tf_push(s,fn,i->c,cells,a->caller,shared);
            return;
        }
        case IR_SHORT: {
            int mask=tf_mask(v,i->type),stop=1<<i->a;
            if(mask&stop) {
                stack[sp-1]=tf_sets[stop];
                tf_push(s,fn,i->b,cells,a->caller,shared);
                if(mask==stop) return;
            }
            /* The right operand, including its effects and failures, is
               evaluated only on this edge. Do not refine unrelated locals. */
            stack[sp-1]=tf_sets[mask&~stop];
            break;
        }
        case IR_TAG_BRANCH:
            if(v&&v->kind!=TF_FIRST&&v->kind!=TF_SECOND) { tf_mark(s,TF_REVIEW,"variant");return; }
            stack[sp-1]=v?v->parts[0]:NULL;
            if(!v||v->kind==TF_FIRST) tf_push(s,fn,i->a,cells,a->caller,shared);
            if(!v||v->kind==TF_SECOND) tf_push(s,fn,i->b,cells,a->caller,shared);
            return;
        case IR_PROPAGATE:
            if(!v||v->kind==TF_SECOND) tf_exit(s,a,v);
            if(v&&v->kind==TF_SECOND) return;
            if(v&&v->kind!=TF_FIRST) { tf_mark(s,TF_REVIEW,"propagate");return; }
            stack[sp-1]=v?v->parts[0]:NULL;
            break;
        case IR_MAKE_VARIANT: {
            int has=payload_type(i->type,(Variant)i->a)!=0;
            stack[sp-has]=tf_variant(s,variants[i->a].side,has?v:NULL);
            break;
        }
        case IR_MAKE_LIST:stack[sp-i->a]=tf_pack(s,TF_LIST,stack+sp-i->a,i->a);break;
        case IR_MAKE_RECORD: case IR_MAKE_COPY: {
            int copy=i->op==IR_MAKE_COPY,base=sp-i->b-copy,n=core_records[i->type].count;
            TfRef original=copy?stack[base]:NULL;
            size_t bytes=(size_t)n*sizeof(TfRef);
            if(!tf_room(s,bytes)) return;
            TfRef *fields=om_alloc(bytes);
            if(original) {
                if(original->kind!=TF_CONTAINER||original->count!=n) { tf_mark(s,TF_REVIEW,"record");return; }
                memcpy(fields,original->parts,bytes);
            }
            for(int k=0;k<i->b;++k) fields[i->arg_slots[k]]=stack[sp-i->b+k];
            stack[base]=tf_pack(s,TF_CONTAINER,fields,n);
            break;
        }
        case IR_FIELD:
            if(v) {
                if(v->kind!=TF_CONTAINER||v->count<=i->b) { tf_mark(s,TF_REVIEW,"field");return; }
                stack[sp-1]=v->parts[i->b];
            }
            break;
        case IR_WAIT:
            if(v==&tf_handle) { tf_mark(s,TF_WAIT,NULL);return; }
            if(tf_has(v)) { tf_mark(s,TF_REVIEW,"wait");return; }
            stack[sp-1]=NULL; break;
        case IR_CANCEL:
            if(v==&tf_handle) tf_mark(s,TF_CANCEL,NULL);
            stack[sp-1]=NULL;break;
        case IR_CALL: case IR_START: case IR_SCOPE: case IR_CLEANUP: {
            int sync=i->op==IR_CALL,base=sp-i->b-(sync?0:i->c);
            if(sync) {
                if(tf_any(stack+base,i->b)) tf_mark(s,TF_CALL,NULL);
                if(a->depth>=MAX_DEPTH) { tf_mark(s,TF_REVIEW,"call-depth");return; }
                tf_invoke(s,i,stack+base,a,shared);
                return;
            }
            TfOrigin *origin=&s->plan->graph[fn].origins[pc];
            if(i->c&&tf_budget_denied(v)) {
                if(s->scanning) origin->refused=1;
                stack[base]=tf_variant(s,1,NULL); break;
            }
            if(s->scanning) {
                if(i->op!=IR_CLEANUP) { a->origin=origin->seeds;origin->seeds=a; }
                tf_invoke(s,i,stack+base,NULL,0);
            }
            if(!tf_any(stack+base,i->b)) { stack[base]=NULL; break; }
            tf_mark(s,TF_SHARE,NULL);
            stack[base]=tf_variant(s,1,NULL);
            tf_push(s,fn,next,cells,a->caller,shared);
            stack[base]=tf_variant(s,0,NULL);
            shared=1; break;
        }
        case IR_ITER_INIT:
            if(i->type==TY_INTEGER) {
                if(v&&(v->kind==TF_NEGATIVE||(tf_known(v)&&v->integer<0))) {
                    tf_mark(s,TF_REVIEW,"negative-count");return;
                }
                loops[i->a]=tf_small(v)>=0?v:NULL;
            }
            else if(v&&v->kind==TF_LIST) loops[i->a]=tf_cursor(s,v,0);
            else if(tf_has(v)) { tf_mark(s,TF_REVIEW,"iteration");return; }
            else loops[i->a]=NULL;
            break;
        case IR_ITER_NEXT: {
            TfRef it=loops[i->a];
            if(!it) {
                tf_push(s,fn,i->c,cells,a->caller,shared);
                if(i->b>=0) cells[i->b]=NULL;
            } else if(i->type==TY_INTEGER) {
                int left=tf_small(it);
                if(left<=0||tf_transfer(s,a,i,left)) { next=i->c;loops[i->a]=NULL; }
                else loops[i->a]=tf_number(s,left-1);
            } else {
                core_require(it->kind==TF_CURSOR);
                TfRef list=it->parts[0];int pos=tf_small(it->parts[1]);
                core_require(list&&list->kind==TF_LIST&&pos>=0&&pos<=list->count);
                if(pos==list->count) { next=i->c;loops[i->a]=NULL; }
                else {
                    cells[i->b]=list->parts[pos];
                    loops[i->a]=tf_cursor(s,list,pos+1);
                }
            }
            break;
        }
        case IR_RETURN:tf_exit(s,a,v);return;
        case IR_END:tf_mark(s,TF_REVIEW,"end");return;
        /* These constructors are not emitted in portable task programs.
           Treat an unfamiliar effect as unknown rather than losing aliases. */
        case IR_VARIANT: case IR_PAYLOAD: case IR_LIST: case IR_RECORD: case IR_COPY: case IR_PUT:
            tf_mark(s,TF_REVIEW,"constructor");return;
        case IR_ISSUES:stack[sp-1]=NULL;break;
        case IR_FILE_RECEIVE: case IR_FILE_MOVE: case IR_FILE_CHUNK: case IR_FILE_CHUNK_MAX: case IR_CHUNK_LENGTH:
        case IR_CHUNK_AT: case IR_FILE_OPEN: case IR_FILE_BYTE: case IR_FILE_CODE: case IR_FILE_OS_CODE:
        case IR_IS_CLEANUP: case IR_REASON: case IR_ISSUE_ID: case IR_CHILD_FAILED: case IR_CANCELLED:
        case IR_CHANNEL: case IR_TEXT_TAKE: case IR_TEXT_REPLACE: case IR_LIST_REPLACE: case IR_ARRAY_OP: case IR_BINARY: case IR_UNARY: {
            int base=s->plan->graph[fn].depth[next]-1;
            core_require(base>=0&&base<=sp);
            TfRef first=base<sp?stack[base]:NULL;
            if(i->op==IR_BINARY&&i->c==EX_BINARY&&i->a==TY_INTEGER&&i->b==TY_INTEGER) {
                stack[base]=tf_binary_integer(s,i,first,v);break;
            }
            if(i->op==IR_UNARY&&i->type==TY_INTEGER&&i->a==TY_INTEGER&&i->b==EX_UNARY) {
                if(equal(i->primitive,"-")&&v) {
                    if(tf_known(v)) stack[base]=tf_number(s,-v->integer);
                    else stack[base]=tf_pack(s,v->kind==TF_NEGATIVE?TF_OVER:TF_NEGATIVE,s->plan->scratch,0);
                }
                break;
            }
            if((i->op==IR_UNARY&&i->b==EX_UNARY&&equal(i->primitive,"not")&&truth_type(i->a))||
               (i->op==IR_BINARY&&i->c==EX_BINARY&&truth_type(i->a)&&truth_type(i->b)&&
                (equal(i->primitive,"and")||equal(i->primitive,"or")||equal(i->primitive,"=")||equal(i->primitive,"!=")))) {
                stack[base]=tf_combine(s,i,first,v);break;
            }
            if(first&&first->kind==TF_LIST) {
                int n=first->count;
                if((i->op==IR_UNARY&&i->b==EX_LENGTH)||(i->op==IR_ARRAY_OP&&i->b==ARR_LENGTH)) {
                    stack[base]=tf_number(s,n);break;
                }
                if(i->op==IR_ARRAY_OP&&i->b==ARR_GET&&i->c>=0&&i->c<n) {
                    stack[base]=first->parts[i->c];break;
                }
                if(i->op==IR_ARRAY_OP&&i->b==ARR_TO) break;
                if(i->op==IR_ARRAY_OP&&i->b==ARR_FROM) {
                    int fits=(unsigned)n==types[types[i->type].first].array_length;
                    stack[base]=tf_variant(s,variants[fits?V_SOME:V_NONE].side,fits?first:NULL);
                    break;
                }
                if(i->op==IR_BINARY&&i->c==EX_APPEND) {
                    TfRef parts[TF_EXACT+1];
                    memcpy(parts,first->parts,(size_t)n*sizeof(TfRef));parts[n]=v;
                    stack[base]=tf_pack(s,TF_LIST,parts,n+1);break;
                }
                if(i->op==IR_LIST_REPLACE||(i->op==IR_ARRAY_OP&&i->b==ARR_AT)||(i->op==IR_BINARY&&i->c==EX_AT)) {
                    TfRef index=stack[base+1];
                    if(index) {
                        /* Lists count from one, array offsets from zero. */
                        int pos=tf_small(index)-(i->op==IR_ARRAY_OP?0:1);
                        int found=pos>=0&&pos<n;
                        TfRef item=found?first->parts[pos]:NULL;
                        if(found&&i->op==IR_LIST_REPLACE) {
                            TfRef parts[TF_EXACT];
                            memcpy(parts,first->parts,(size_t)n*sizeof(TfRef));parts[pos]=v;
                            item=tf_pack(s,TF_LIST,parts,n);
                        }
                        stack[base]=tf_variant(s,variants[found?V_SOME:V_NONE].side,item);
                        break;
                    }
                }
            }
            if(tf_any(stack+base,sp-base)) { tf_mark(s,TF_REVIEW,"collection");return; }
            stack[base]=NULL; break;
        }
    }
    tf_push(s,fn,next,cells,a->caller,shared);
}

static void tf_walk(TfSearch *s) {
    while(s->queue&&!s->stopped) {
        TfState *a=s->queue;s->queue=a->pending;
        tf_step(s,a);
        if(s->interrupted) {
            a->pending=s->unfinished;s->unfinished=a;s->interrupted=0;
        }
    }
}
/* If the scan stops, only paths reachable from the unfinished frontier
   can introduce additional launch states. Include the interrupted operation
   itself (e.g. failed while pushing a branch), every pending choice, and
   all synchronous continuations. A spawned worker has no return edge. */
static void tf_frontier_push(TfPlan *p,TfPoint *work,size_t *count,int fn,int pc) {
    TfGraph *g=p->graph+fn;
    core_require(g->depth&&pc>=0&&pc<core_functions[fn].count&&g->depth[pc]>=0);
    if(g->pending[pc]) return;
    g->pending[pc]=1;
    work[(*count)++]=(TfPoint){fn,pc};
}
static void tf_isolate(TfSearch *s) {
    TfPlan *p=s->plan;
    size_t points=0;
    for(int fn=0;fn<function_count;++fn) if(p->graph[fn].depth) points+=(size_t)core_functions[fn].count;
    size_t bytes=points*(sizeof(TfPoint)+1);
    /* The scratch pass is bounded independently and released before
       following any ticket. Even the first allocation may have failed. */
    if(!s->unfinished||bytes>TF_SPACE||bytes+sizeof(Allocation)>available_bytes()) {
        p->all_partial=1;
        return;
    }
    Allocation *base=allocations;
    size_t prior=allocated,count=0;
    TfPoint *work=om_alloc(bytes);
    unsigned char *seen=(unsigned char *)(work+points);
    for(int fn=0;fn<function_count;++fn) if(p->graph[fn].depth) {
        p->graph[fn].pending=seen;
        seen+=core_functions[fn].count;
    }
    TfState *lists[]={s->unfinished,s->queue};
    for(int j=0;j<2;++j) for(TfState *a=lists[j];a;a=a->pending) {
        tf_frontier_push(p,work,&count,a->fn,a->pc);
        /* Equal return addresses can have different outer callers. */
        for(TfState *c=a->caller;c;c=c->caller)
            tf_frontier_push(p,work,&count,c->fn,c->pc+1);
    }
    while(count) {
        TfPoint at=work[--count];
        CoreFunction *f=core_functions+at.fn;
        CoreInst *i=f->code+at.pc;
        if(i->op==IR_START||i->op==IR_SCOPE) p->graph[at.fn].origins[at.pc].partial=1;
        if(core_calls_function(i->op)) tf_frontier_push(p,work,&count,i->a,0);
        int to[3],n=chunk_successors(f,at.pc,to);
        for(int j=0;j<n;++j) tf_frontier_push(p,work,&count,at.fn,to[j]);
    }
    for(int fn=0;fn<function_count;++fn) p->graph[fn].pending=NULL;
    release_since(base,prior);
}
/* Reuse the chunk verifier's backwards may-read proof on a private copy.
   Keep only one byte per instruction. An interrupted optional proof must
   never remove a possible value or alter the runtime's liveness masks. */
static void tf_reads(CoreFunction *f,TfGraph *g,unsigned *remaining) {
    int words=(tf_locals(f)+31)/32;
    size_t count=(size_t)f->count;
    if(!words||count>*remaining) return;
    /* At most three predecessors per instruction on average. */
    size_t bytes=count*(2+9*sizeof(int)+(size_t)words*sizeof(uint32_t))+
                 (size_t)words*sizeof(uint32_t)+8*sizeof(Allocation);
    if(bytes>TF_SPACE||bytes+TF_SPACE>available_bytes()) return;
    CoreFunction copy=*f;
    copy.needed_slots=NULL;
    Allocation *mark=allocations;
    size_t prior=allocated;
    unsigned char *reread=om_alloc(count);
    Allocation *keep=allocations;
    size_t size=allocated;
    SlotDemand demand={g->depth,om_alloc(count*sizeof(int))};
    if(!prepare_slot_liveness(&copy,remaining,&demand)) {
        release_since(mark,prior);return;
    }
    int useful=0;
    for(int pc=0;pc+1<f->count;++pc) {
        CoreInst *i=f->code+pc;
        if(g->depth[pc]<0||i->op!=IR_LOAD||!truth_type(i->type)) continue;
        if(!slot_observed(&demand,pc)) { reread[pc]=TF_UNOBSERVED;continue; }
        uint32_t bits=copy.needed_slots[(size_t)(pc+1)*words+i->a/32];
        if(bits&(UINT32_C(1)<<(i->a%32))) { reread[pc]=TF_USED_AGAIN;useful=1; }
        else reread[pc]=TF_LAST_USE;
    }
    if(useful) { release_since(keep,size);g->reread=reread; }
    else release_since(mark,prior);
}
static void tf_graph(TfPlan *p) {
    p->graph=om_alloc((size_t)function_count*sizeof(TfGraph));
    int *queue=om_alloc((size_t)function_count*sizeof(int)),count=0;
    unsigned char *seen=om_alloc((size_t)function_count);
    queue[count++]=p->entry;seen[p->entry]=1;
    unsigned prior=obc_proof_work;obc_proof_work=0;
    for(int j=0;j<count;++j) {
        int fn=queue[j];CoreFunction *f=core_functions+fn;TfGraph *g=p->graph+fn;
        g->depth=om_alloc((size_t)f->count*sizeof(int));
        verify_depths(f,g->depth);
        int width=tf_locals(f)+f->stack_size;
        if(p->width<width) p->width=width;
        for(int pc=0;pc<f->count;++pc) {
            CoreInst *i=f->code+pc;
            if(g->depth[pc]<0||!core_calls_function(i->op)) continue;
            if(i->op!=IR_CALL) {
                if(!g->origins) g->origins=om_alloc((size_t)f->count*sizeof(TfOrigin));
                if(i->op!=IR_CLEANUP) ++p->starts;
            }
            if(!seen[i->a]) { seen[i->a]=1;queue[count++]=i->a; }
        }
    }
    obc_proof_work=prior;
    if(!p->starts) return;
    p->scratch=om_alloc((size_t)(p->width+1)*sizeof(TfRef));
    p->resume=om_alloc((size_t)(p->width+1)*sizeof(TfRef));
    size_t cache=TF_COPY_PLANS*sizeof(TfCopy);
    if(cache+sizeof(Allocation)<=available_bytes()) p->copies=om_alloc(cache);
    unsigned remaining=TF_TOTAL;
    for(int j=0;j<count&&remaining;++j) {
        CoreFunction *f=core_functions+queue[j];
        for(int pc=0;pc<f->count;++pc) if(f->code[pc].op==IR_LOAD&&truth_type(f->code[pc].type)) {
            tf_reads(f,p->graph+queue[j],&remaining);break;
        }
    }
    TfSearch s={.plan=p,.base=allocated,.scanning=1,.fn=p->entry};
    tf_push(&s,p->entry,0,p->scratch,NULL,0);
    tf_walk(&s);
    p->splits=s.result.splits;p->merged=s.result.merged;
    p->scanned=s.result.states;p->rounds=s.result.rounds;p->adjusted=s.result.adjusted;
    if(s.result.marks&(1u<<TF_REVIEW)) {
        p->incomplete=s.result.reason?s.result.reason:"incomplete";
        tf_isolate(&s);
    }
}
static TfFinding tf_follow(TfPlan *p,int fn,int pc) {
    Allocation *base=allocations;
    TfSearch s={.plan=p,.base=allocated,.fn=fn,.pc=pc};
    TfRef offered=tf_variant(&s,0,&tf_handle);
    for(TfState *a=p->graph[fn].origins[pc].seeds;a&&!s.stopped;a=a->origin) {
        s.worker=a->worker;
        tf_resume(&s,fn,pc,a,offered,0);
    }
    tf_walk(&s);
    if(!(s.result.marks&31)) tf_mark(&s,TF_REVIEW,"no-exit");
    release_since(base,s.base);
    return s.result;
}
static void tf_location(Buffer *out,int fn,int pc) {
    CoreFunction *f=&core_functions[fn];
    Node *n=pc<0?f->source:f->code[pc].source;
    append(out,"{\"unit\":");integer_text(out,n->unit);
    append(out,",\"function\":");json_string(out,functions[fn].name);
    if(f->source->module) { append(out,",\"module\":");json_string(out,f->source->module); }
    append(out,",\"path\":");json_string(out,n->path_text);
#if defined(OM_GROW_DOCUMENT) && defined(OMNIS_SOURCE_COMPILER)
    if(multiple_app_files && !n->unit) {
        append(out,",\"appFile\":"); json_string(out,obc_basename(n->filename));
    }
#endif
    if(n->id) { append(out,",\"id\":");json_string(out,n->id); }
    if(pc>=0) { append(out,",\"pc\":");integer_text(out,pc); }
    append(out,"}");
}
static void tf_prepare(TfPlan *p) {
    for(unsigned m=0;m<32;++m) {
        unsigned set=m&7;
        int choice=!set?TF_EMPTY:!(m&8)?TF_LAST:!(set&(set-1))?TF_KNOWN:(m&16)?TF_SPLIT:TF_MERGED;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        int guest=om_truth_read(m);
        if(guest>=0) {
            if(guest!=choice) om_fail("E_BIND_PROFILE","옴니스의 입력 추적 규칙이 일치하지 않습니다.");
            choice=guest;
        }
#endif
        p->reads[m]=(unsigned char)choice;
    }
    for(int a=0;a<3;++a) for(int b=0;b<3;++b) {
        int unknown=a==LOGIC_UNKNOWN||b==LOGIC_UNKNOWN;
        unsigned char row[TF_OPERATORS]={
            !a||!b?LOGIC_FALSE:unknown?LOGIC_UNKNOWN:LOGIC_TRUE,
            a==LOGIC_TRUE||b==LOGIC_TRUE?LOGIC_TRUE:unknown?LOGIC_UNKNOWN:LOGIC_FALSE,
            unknown?LOGIC_UNKNOWN:a==b,unknown?LOGIC_UNKNOWN:a!=b,
            a==LOGIC_UNKNOWN?LOGIC_UNKNOWN:!a
        };
#ifdef OMNIS_BOOTSTRAP_NATIVE
        unsigned char guest[TF_OPERATORS];
        if(om_truth_row(a,b,guest)) {
            if(memcmp(row,guest,sizeof(row))) om_fail("E_BIND_PROFILE","옴니스의 조건 조합표가 일치하지 않습니다.");
            memcpy(row,guest,sizeof(row));
        }
#endif
        for(int j=0;j<TF_OPERATORS;++j) p->truth[j][a][b]=row[j];
    }
    for(unsigned m=0;m<64;++m) {
        int k=(m&32)?6:(m&16)||!m?5:(m&(m-1))?4:m==1?0:m==2?1:m==4?2:3;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        int guest=om_ticket_class(m);
        if(guest!=k) om_fail("E_BIND_PROFILE","옴니스의 작업표 경로 판정이 일치하지 않습니다.");
        k=guest;
#endif
        p->rules[m]=(unsigned char)k;
    }
}
static Buffer ticket_review(const char *entry,const char *digest,int reject) {
    TfPlan plan={.entry=find_callable(entry)};
    tf_prepare(&plan);tf_graph(&plan);
    Buffer out={0};int counts[7]={0},total=0;
    append(&out,"{\"format\":\"omnis-task-flow/1\",\"artifactSha256\":");json_string(&out,digest);
    append(&out,",\"assumption\":\"admitted\",\"entry\":");tf_location(&out,plan.entry,-1);
    append(&out,",\"scanStates\":");integer_text(&out,plan.scanned);
    append(&out,",\"scanComplete\":");append(&out,plan.incomplete?"false":"true");
    if(plan.splits) { append(&out,",\"truthSplits\":");integer_text(&out,plan.splits); }
    if(plan.merged) { append(&out,",\"mergedReads\":");integer_text(&out,plan.merged); }
    if(plan.rounds) { append(&out,",\"copyRounds\":");integer_text(&out,plan.rounds); }
    if(plan.adjusted) { append(&out,",\"integerRounds\":");integer_text(&out,plan.adjusted); }
    append(&out,",\"sites\":[");
    for(int fn=0;fn<function_count;++fn) {
        TfGraph *g=plan.graph+fn;
        if(!g->origins) continue;
        CoreFunction *f=core_functions+fn;
        for(int pc=0;pc<f->count;++pc) {
            CoreInst *i=&f->code[pc];
            if(g->depth[pc]<0||(i->op!=IR_START&&i->op!=IR_SCOPE)) continue;
            TfOrigin *origin=&g->origins[pc];
            int partial=plan.all_partial||origin->partial;
            if(!partial&&!origin->seeds&&!origin->refused) continue;
            int denied=!partial&&!origin->seeds;
            TfFinding v=partial?(TfFinding){.marks=1u<<TF_REVIEW,.reason=plan.incomplete}:
                        denied?(TfFinding){.reason="budget"}:tf_follow(&plan,fn,pc);
            if(partial) v.sample[TF_REVIEW]=(TfPoint){fn,pc};
            int status=plan.rules[denied?32:(v.marks&31u)];
            if(reject&&status==TF_DROP) {
                location(i->source);current_line=i->line;
                om_fail("E_TASK_DROPPED","접수 성공을 가정하면 검사한 종료 경로에서 작업표를 기다리거나 돌려주지 않습니다. (문서 %d, 명령 %d)",i->source->unit,pc);
            }
            ++counts[status];
            if(total++) append(&out,",");
            append(&out,"{\"start\":");tf_location(&out,fn,pc);
            append(&out,",\"operation\":");json_string(&out,core_names[i->op]);
            append(&out,",\"target\":");tf_location(&out,i->a,-1);
            append(&out,",\"status\":");json_string(&out,tf_classes[status]);
            append(&out,",\"states\":");integer_text(&out,v.states);
            if(v.splits) { append(&out,",\"truthSplits\":");integer_text(&out,v.splits); }
            if(v.merged) { append(&out,",\"mergedReads\":");integer_text(&out,v.merged); }
            if(v.rounds) { append(&out,",\"copyRounds\":");integer_text(&out,v.rounds); }
            if(v.adjusted) { append(&out,",\"integerRounds\":");integer_text(&out,v.adjusted); }
            if(v.reason) { append(&out,",\"reason\":");json_string(&out,v.reason); }
            append(&out,",\"evidence\":{");
            int first=1;
            for(int k=0;k<TF_MARKS;++k) if(v.marks&(1u<<k)) {
                if(!first) append(&out,",");
                first=0; json_string(&out,tf_marks[k]);append(&out,":");
                tf_location(&out,v.sample[k].fn,v.sample[k].pc);
            }
            append(&out,"}}");
        }
    }
    append(&out,"],\"count\":");integer_text(&out,total);
    append(&out,",\"counts\":{");
    for(int k=0;k<7;++k) {
        if(k) append(&out,",");
        json_string(&out,tf_classes[k]);append(&out,":");integer_text(&out,counts[k]);
    }
    append(&out,"}}");return out;
}
static int check_tickets(const char *path,const char *entry) {
    tool_document_location(path);
    size_t size;char *data=read_file_bytes(path,ONS_LIMIT,&size);
    load_obc(data,size);
    Buffer out=ticket_review(entry,revision_hash(data,size),0);
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","작업표 경로 검사를 출력할 수 없습니다.");
    return 0;
}
