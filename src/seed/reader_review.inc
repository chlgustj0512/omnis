/* The page host and private VMs share the parser but do not route this
   query. Only the public compiler and standalone seed need the analysis. */
#if defined(OMNIS_PAGES_HOST) || defined(OMNIS_LOCAL_VM_EXPORT) || defined(OMNIS_GENERATOR_EXPORT)
static int write_reader_review(Buffer *out,Node *selected) {
    (void)out; (void)selected;
    om_fail("E_ARGUMENT","읽기표 검토는 공개 실행기에서 요청하세요.");
}
#else
/* Definite and conditional evidence about a reader generation. Distinct IDs
   need not denote different handles. Only equality proves an alias. */
typedef struct ReaderPath ReaderPath;
struct ReaderPath { Node *field; ReaderPath *next; Type type; unsigned offset; };
typedef struct {
    int parameter;                 /* 1-based reader parameter on success */
    Node *statement;               /* sole return proving the summary */
    ExprKind primitive;
    ReaderPath *path;
    int destination;               /* forwarded file.receiver parameter */
    ReaderPath *destination_path;
} ReaderSummary;
/* Each invocation of task.scope owns a distinct set of grants. Ordinary
   calls and task.start share the caller's owner. Never key this by filename
   or function declaration: the same function can run in several scopes. */
typedef struct ReaderZone ReaderZone;
struct ReaderZone { ReaderZone *outer; Node *site; Expr *start,*branch; };
typedef struct ReaderWindow ReaderWindow;
typedef struct { Node *registration,*channel,*receive; } ReaderOrder;
typedef struct {
    Node *statement;
    Expr *expression;
    ReaderZone *owner;             /* NULL for an explicit handoff */
    Expr *branch;                  /* first call from the review root */
    Node *member;                  /* nearest shared task launch */
    int indexed;                   /* selected by a bound from the review root */
    ReaderWindow *issuer;
    ReaderOrder *order;
} ReaderMove;
typedef struct { int count; ReaderMove moves[]; } ReaderProof;
typedef struct ReaderRecord ReaderRecord;
typedef struct ReaderState ReaderState;
/* A failed wait covers two distinct exits. Only an explicit execution
   error proves that the task reached a return, not a stop. */
typedef struct { ReaderState *any,*failed,*stopped; } ReaderFailure;
/* Counts and subscript positions are facts about the evaluated value.
   Never truncate an exact integer to make it fit the analysis. */
enum { RB_UNKNOWN, RB_VALID, RB_OUTSIDE, RB_PAIR };
typedef struct {
    unsigned value,other;          /* RB_PAIR holds two distinct values, not a range */
    unsigned char state,from_root;
} ReaderBound;
static ReaderBound reader_merge_bound(ReaderBound a,ReaderBound b) {
    if(a.state==RB_UNKNOWN||b.state==RB_UNKNOWN) return (ReaderBound){0};
    a.from_root|=b.from_root;
    if(a.state==RB_OUTSIDE||b.state==RB_OUTSIDE)
        return a.state==b.state?a:(ReaderBound){0};
    if(a.state==RB_VALID&&b.state==RB_VALID) {
        if(a.value!=b.value) {
            a.other=a.value>b.value?a.value:b.value;
            if(b.value<a.value) a.value=b.value;
            a.state=RB_PAIR;
        }
        return a;
    }
    if(a.state==RB_VALID) {
        b.from_root=a.from_root;
        return a.value==b.value||a.value==b.other?b:(ReaderBound){0};
    }
    if(b.state==RB_VALID) return b.value==a.value||b.value==a.other?a:(ReaderBound){0};
    return a.value==b.value&&a.other==b.other?a:(ReaderBound){0};
}
typedef struct ReaderChoice ReaderChoice;
typedef struct {
    ReaderBound bound;
    unsigned decision;
    ReaderChoice *choice;
    unsigned id,consumed;
    ReaderProof *pending,*expired,*possible;
    ReaderProof *owners;           /* creation sites with known lifetime */
    ReaderZone *receiver;
    ReaderState *on_success;
    ReaderFailure *failure,*reason;
    unsigned char unknown_owner,indexed;
    Variant known;
    ReaderRecord *record;
} ReaderFact;
/* An immutable, sparse map of revoked generations. The low bits select
   children until the implicit leading 1. Branch snapshots share subtrees. */
struct ReaderState { ReaderState *child[2]; ReaderProof *expired,*possible; };
typedef struct ReaderField ReaderField;
/* Record fields use the canonical declaration. Other typed containers
   use a variant tag or a zero-based offset within that one value. */
struct ReaderField { Node *field; unsigned key; ReaderFact value; ReaderField *next; };
typedef struct ReaderMerge ReaderMerge;
/* Preserve both arms of the latest join for transfers that take place after
   a record was selected. The base state survives subsequent joins. */
typedef struct ReaderPending ReaderPending;
typedef struct { ReaderState *base,*arms[2]; ReaderMerge *split; ReaderPending *pending; } ReaderContext;
struct ReaderPending { ReaderContext before; ReaderFailure *choice; };
struct ReaderRecord {
    ReaderField *fields;
    unsigned extent; /* sequence length + 1, zero when unknown */
    ReaderRecord *base,*other,*next_pair;
    ReaderMerge *merge;
    ReaderBound *numbers;          /* compact scalar entries, projected lazily */
};
typedef struct ReaderPair ReaderPair;
struct ReaderPair { unsigned left,right,id; ReaderPair *next; };
struct ReaderMerge {
    ReaderContext left,right;
    ReaderRecord *pairs;
    ReaderPair *ids;
    unsigned decision; /* condition true in the left arm, zero for an unrelated join */
};
/* Retain the two already evaluated values in branch order, independently
   of the sorted set of possible counts. This is a join identity, not the
   spelling of the condition or a guess about the next invocation. */
struct ReaderChoice { ReaderMerge *at; ReaderFact arms[2]; };
typedef struct ReaderOpen ReaderOpen;
typedef struct ReaderAccess ReaderAccess;
typedef struct ReaderFrame ReaderFrame;
struct ReaderFrame { ReaderFrame *next; ReaderOpen *open; ReaderContext context; int live; unsigned fuel; ReaderFact slots[]; };
typedef struct ReaderReview ReaderReview;
typedef struct ReaderWork ReaderWork;
typedef struct ReaderIteration ReaderIteration;
struct ReaderIteration { ReaderIteration *outer; Node *loop; unsigned visit; };
typedef struct { ReaderFact value; int seen; } ReaderOutput;
struct ReaderReview {
    ReaderReview *parent;
    ReaderWork *work;
    ReaderIteration *iteration;
    ReaderWindow *window;
    ReaderOpen *exits;
    ReaderAccess *warnings;
    ReaderZone *zone;
    Node *via;
    Expr *via_call;
    Expr *branch;
    int focused,in_bound;
    int *cost;
    ReaderOutput returned[2];       /* separate success and execution error */
    ReaderState *entry,*on_success,*on_failure,*interruptions;
    Node *member;
    int depth,level; /* full call path and nested analysis depth */
    Function *fn; ReaderSummary *summaries;
    Buffer *out,conditional; int findings,candidates;
    unsigned serial,activation;
    ReaderFrame *spares;
    ReaderRecord **walk; int walk_capacity;
};

/* Reachability through wrappers only. Record fields are inspected lazily,
   including when a record has many paths to the same nested type. */
static int reader_shape(Type t) {
    TypeInfo v=types[t];
    switch(v.family) {
        /* A helper with only a file source can open a grant, launch
           a member and reuse the old grant, all within that helper. */
        case F_FILE_SOURCE: case F_FILE_READER: case F_FILE_RECEIVER: case F_RECORD: return 1;
        /* Waiting on a ticket may order accesses even for task<text,text>. */
        case F_TASK: return 1;
        case F_RESULT: return reader_shape(v.first)||reader_shape(v.second);
        case F_TASK_REASON: case F_OPTION: case F_OBSERVATION: case F_ARRAY: case F_LIST: return reader_shape(v.first);
        default: return 0;
    }
}
static int reader_projection(Expr *e) {
    /* ARR_GET carries a literal offset proven in bounds by the type checker. */
    return e->kind==EX_FIELD||(e->kind==EX_ARRAY_OP&&e->slot==ARR_GET);
}
static Expr *reader_path_root(Expr *e) {
    while(reader_projection(e)) e=e->left;
    return e;
}
static ReaderPath *reader_prepend_path(Expr *e,ReaderPath *suffix) {
    for(;reader_projection(e);e=e->left) {
        ReaderPath *part=om_alloc(sizeof(*part));
        *part=(ReaderPath){e->kind==EX_FIELD?e->ref.declaration:NULL,suffix,e->type,e->length}; suffix=part;
    }
    return suffix;
}
static int reader_param(Function *f,Expr *e) {
    e=reader_path_root(e);
    if(e->kind==EX_REF)
        for(int i=0;i<f->params;++i) if(e->ref.declaration==f->inputs[i]) return i+1;
    return 0;
}
/* A chain of single-return forwarders can certify exactly the same success
   condition as the primitive. Reverse edges avoid recursing on call cycles. */
static ReaderSummary *reader_summaries(void) {
    size_t bytes=(size_t)function_count*sizeof(int);
    ReaderSummary *s=om_alloc((size_t)function_count*sizeof(*s));
    int *first=om_alloc(bytes),*next=om_alloc(bytes),*queue=om_alloc(bytes),count=0;
    for(int i=0;i<function_count;++i) {
        Function *f=&functions[i]; Node *n=body_start(f);
        if(!n||n->next||n->kind!=K_RETURN) continue;
        Expr *e=n->expr;
        Expr *value=NULL;
        if(e->kind==EX_FILE_MOVE||e->kind==EX_FILE_BYTE||e->kind==EX_FILE_CHUNK) {
            ExprKind kind=reader_path_root(e->right)->kind;
            if(kind==EX_REF||kind==EX_VALUE) value=e->left;
        } else if(e->kind==EX_REF||reader_projection(e)) {
            if(reader_shape(e->type)) value=e;
        }
        if(value) {
            int param=reader_param(f,value);
            if(param) {
                s[i]=(ReaderSummary){param,n,value==e?EX_REF:e->kind,reader_prepend_path(value,NULL),0,NULL};
                if(e->kind==EX_FILE_MOVE) {
                    s[i].destination=reader_param(f,e->right);
                    s[i].destination_path=reader_prepend_path(e->right,NULL);
                }
                queue[count++]=i;
            }
        } else if(e->kind==EX_CALL) {
            int simple=1;
            for(int k=0;k<e->argc;++k) {
                ExprKind kind=reader_path_root(e->arguments[k].value)->kind;
                if(kind!=EX_REF&&kind!=EX_VALUE) simple=0;
            }
            if(!simple) continue;
            next[i]=first[e->fn]; first[e->fn]=i+1;
        }
    }
    for(int j=0;j<count;++j) {
        int callee=queue[j];
        for(int link=first[callee];link;link=next[link-1]) {
            int caller=link-1; Function *f=&functions[caller]; Node *n=body_start(f);
            Expr *call=n->expr;
            for(int k=0;k<call->argc;++k) if(call->arguments[k].slot+1==s[callee].parameter) {
                int param=reader_param(f,call->arguments[k].value);
                if(param) {
                    ReaderPath *path=reader_prepend_path(call->arguments[k].value,s[callee].path);
                    s[caller]=(ReaderSummary){param,n,s[callee].primitive,path,0,NULL};
                    for(int j=0;j<call->argc;++j) if(call->arguments[j].slot+1==s[callee].destination) {
                        Expr *dest=call->arguments[j].value;
                        s[caller].destination=reader_param(f,dest);
                        s[caller].destination_path=reader_prepend_path(dest,s[callee].destination_path);
                    }
                    queue[count++]=caller;
                }
                break;
            }
        }
    }
    return s;
}
static ReaderFrame *reader_frame(ReaderReview *r,ReaderFrame *source) {
    size_t bytes=(size_t)r->fn->slots*sizeof(ReaderFact);
    ReaderFrame *f=r->spares;
    if(f) r->spares=f->next; else f=om_alloc(sizeof(*f)+bytes);
    f->open=source?source->open:NULL;
    f->live=source?source->live:1;
    f->fuel=source?source->fuel:UINT_MAX;
    f->context=source?source->context:(ReaderContext){0};
    if(source) memcpy(f->slots,source->slots,bytes); else memset(f->slots,0,bytes);
    return f;
}
static void reader_recycle(ReaderReview *r,ReaderFrame *f) { f->next=r->spares; r->spares=f; }
static int same_reader_move(ReaderMove a,ReaderMove b) {
    return a.expression==b.expression&&a.statement==b.statement&&a.owner==b.owner&&
           a.branch==b.branch&&a.member==b.member&&a.indexed==b.indexed&&a.issuer==b.issuer;
}
static ReaderProof *reader_proof(ReaderReview *r,Node *n,Expr *e) {
    ReaderProof *p=om_alloc(sizeof(*p)+sizeof(ReaderMove));
    p->count=1; p->moves[0]=(ReaderMove){n,e,NULL,r->branch,r->member,r->in_bound,NULL,NULL}; return p;
}
/* Both arguments contain evidence. Preserve distinct transfer locations. */
static ReaderProof *reader_union(ReaderProof *a,ReaderProof *b) {
    if(a==b) return a;
    ReaderProof *result=a;
    for(int j=0;j<b->count;++j) {
        int k=0; while(k<a->count&&!same_reader_move(a->moves[k],b->moves[j])) ++k;
        if(k<a->count) continue;
        if(result==a) {
            result=om_alloc(sizeof(*a)+(size_t)(a->count+b->count)*sizeof(ReaderMove));
            result->count=a->count; memcpy(result->moves,a->moves,(size_t)a->count*sizeof(ReaderMove));
        }
        result->moves[result->count++]=b->moves[j];
    }
    return result;
}
static ReaderState *reader_mark(ReaderState *old,unsigned id,ReaderProof *p) {
    ReaderState *s=om_alloc(sizeof(*s));
    if(old) *s=*old;
    if(id==1) s->possible=s->expired=p;
    else s->child[id&1]=reader_mark(s->child[id&1],id>>1,p);
    return s;
}
static void reader_merge_proofs(ReaderProof **expired,ReaderProof **possible,ReaderProof *b,ReaderProof *maybe) {
    ReaderProof *certain=*expired&&b?reader_union(*expired,b):NULL;
    if(*possible==*expired&&maybe==b&&certain) *possible=certain;
    else if(!*possible) *possible=maybe;
    else if(maybe) *possible=reader_union(*possible,maybe);
    *expired=certain;
}
static ReaderState *reader_merge_states(ReaderState *left,ReaderState *right) {
    if(left==right) return left;
    ReaderState empty={0},*a=left?left:&empty,*b=right?right:&empty;
    ReaderState joined=*a;
    reader_merge_proofs(&joined.expired,&joined.possible,b->expired,b->possible);
    for(int i=0;i<2;++i) joined.child[i]=reader_merge_states(a->child[i],b->child[i]);
    if(left&&joined.expired==a->expired&&joined.possible==a->possible&&
       joined.child[0]==a->child[0]&&joined.child[1]==a->child[1]) return left;
    ReaderState *result=om_alloc(sizeof(*result)); *result=joined; return result;
}
static ReaderFact reader_observe(ReaderState *s,ReaderFact value) {
    unsigned id=value.id;
    if(!id) return value;
    while(s&&id!=1) { s=s->child[id&1]; id>>=1; }
    if(s&&s->expired) value.possible=value.expired=s->expired;
    else if(s&&s->possible&&!value.expired) value.possible=value.possible?reader_union(value.possible,s->possible):s->possible;
    return value;
}
#include "reader_overlap.inc"
static ReaderPair *reader_selector(ReaderContext c,unsigned id) {
    for(ReaderPair *p=c.split->ids;p;p=p->next) if(p->id==id) return p;
    return NULL;
}
static ReaderFact reader_current(ReaderContext c,ReaderFact value) {
    if(!c.split||!value.id) return reader_observe(c.base,value);
    ReaderPair *p=reader_selector(c,value.id);
    if(!p) return reader_observe(c.base,value);
    ReaderFact a=value,b=value; a.id=p->left; b.id=p->right;
    a=reader_observe(c.arms[0],a); b=reader_observe(c.arms[1],b);
    reader_merge_proofs(&a.expired,&a.possible,b.expired,b.possible);
    value.expired=a.expired; value.possible=a.possible;
    return reader_observe(c.base,value);
}
static ReaderRecord *reader_record(void) { return om_alloc(sizeof(ReaderRecord)); }
static ReaderFact reader_identify(ReaderReview *r,Type t,ReaderFact v) {
    if(types[t].family==F_FILE_READER) {
        if(!v.id) v.id=++r->serial;
    } else if(!v.record&&(reader_shape(t)||types[t].family==F_ARRAY)) {
        v.record=reader_record();
        if(types[t].family==F_ARRAY) v.record->extent=types[t].array_length+1;
    }
    return v;
}
static ReaderFact reader_merge_fact(ReaderReview *r,ReaderMerge *m,ReaderFact a,ReaderFact b) {
    a=reader_current(m->left,a); b=reader_current(m->right,b);
    ReaderChoice *choice=NULL;
    if((a.bound.state==RB_VALID&&b.bound.state==RB_VALID&&a.bound.value!=b.bound.value)||
       (a.id&&b.id&&(a.id!=b.id||a.expired!=b.expired||a.possible!=b.possible))) {
        choice=om_alloc(sizeof(*choice));
        *choice=(ReaderChoice){.at=m,.arms={a,b}};
    }
    a.choice=choice;
    if(a.decision!=b.decision) a.decision=0;
    if(a.receiver!=b.receiver) a.receiver=NULL;
    a.on_success=reader_merge_states(a.on_success,b.on_success);
    if(a.reason!=b.reason) a.reason=NULL;
    if(a.failure!=b.failure) {
        ReaderFailure *effects=om_alloc(sizeof(*effects));
        effects->any=reader_merge_states(a.failure?a.failure->any:NULL,b.failure?b.failure->any:NULL);
        a.failure=effects;
    }
    if(a.owners!=b.owners) {
        if(a.owners&&b.owners) a.owners=reader_union(a.owners,b.owners);
        else { a.unknown_owner=1; if(!a.owners) a.owners=b.owners; }
    }
    a.unknown_owner|=b.unknown_owner;
    a.indexed|=b.indexed;
    if(a.id!=b.id) {
        if(a.id&&b.id) {
            ReaderPair *p=m->ids;
            while(p&&(p->left!=a.id||p->right!=b.id)) p=p->next;
            if(!p) {
                p=om_alloc(sizeof(*p)); *p=(ReaderPair){a.id,b.id,++r->serial,m->ids}; m->ids=p;
            }
            a.id=p->id;
        } else a.id=0;
    }
    reader_merge_proofs(&a.expired,&a.possible,b.expired,b.possible);
    if(a.consumed&&a.consumed==b.consumed&&a.pending&&b.pending) a.pending=reader_union(a.pending,b.pending);
    else { a.consumed=0; a.pending=NULL; }
    if(a.known!=b.known) a.known=0;
    a.bound=reader_merge_bound(a.bound,b.bound);
    if(a.record!=b.record) {
        ReaderRecord *pair=m->pairs;
        /* Only intern pairs whose two identities are actually known. */
        while(pair&&!(a.record&&b.record&&pair->base==a.record&&pair->other==b.record)) pair=pair->next_pair;
        if(!pair) {
            pair=reader_record();
            pair->base=a.record?a.record:reader_record();
            pair->other=b.record?b.record:reader_record();
            if(pair->base->extent==pair->other->extent) pair->extent=pair->base->extent;
            pair->merge=m; pair->next_pair=m->pairs; m->pairs=pair;
        }
        a.record=pair;
    }
    return a;
}
/* Only pair facts originating at the same live join. A pending task
   failure can still select a different ownership context. */
static ReaderMerge *reader_choice_join(ReaderContext c,ReaderFact number) {
    ReaderMerge *m=c.split;
    if(!m||c.pending||!number.choice||number.choice->at!=m||number.bound.state!=RB_PAIR) return NULL;
    return m;
}
static ReaderFact reader_choice_value(ReaderFact value,ReaderContext c,int arm) {
    /* An unchanged element may have been stored before the branch.
       Refresh it here too: a missing opposite element erases the merged
       identity, so checking only after the merge would lose revocations. */
    if(!value.choice||value.choice->at!=c.split) return reader_observe(c.arms[arm],value);
    ReaderFact original=value.choice->arms[arm];
    original.indexed|=value.indexed;
    /* The choice fixes the identity, not the lifetime. Observe transfers
       since the join against both the merged ID and the underlying ID. */
    if(original.id) {
        unsigned id=original.id;
        original.id=value.id;
        original=reader_observe(c.arms[arm],original);
        original.id=id;
        original=reader_observe(c.arms[arm],original);
    }
    return original;
}
/* Only a real two-way join can establish a new condition. A dead arm
   or an unchanged frame may still carry a split from an earlier test. */
static ReaderMerge *reader_join(ReaderReview *r,ReaderFrame *into,ReaderFrame *from) {
    if(!from->live) return NULL;
    if(!into->live) {
        memcpy(into->slots,from->slots,(size_t)r->fn->slots*sizeof(ReaderFact));
        into->open=from->open; into->live=1; into->context=from->context; into->fuel=from->fuel; return NULL;
    }
    into->open=reader_open_union(into->open,from->open);
    if(from->fuel>into->fuel) into->fuel=from->fuel;
    if(into->context.base==from->context.base&&into->context.split==from->context.split&&
       into->context.pending==from->context.pending&&
       into->context.arms[0]==from->context.arms[0]&&into->context.arms[1]==from->context.arms[1]&&
       !memcmp(into->slots,from->slots,(size_t)r->fn->slots*sizeof(ReaderFact))) return NULL;
    ReaderMerge *m=om_alloc(sizeof(*m)); m->left=into->context; m->right=from->context;
    for(int i=0;i<r->fn->slots;++i) into->slots[i]=reader_merge_fact(r,m,into->slots[i],from->slots[i]);
    into->context=(ReaderContext){.base=reader_merge_states(m->left.base,m->right.base),
                                  .arms={m->left.base,m->right.base},.split=m};
    return m;
}
/* Keep the changes made by a helper separate from its caller's snapshot.
   Unlike a branch join, publishing a success never restores a revoked ID.
   An ordinary task's effect is attached to its wait result, not its start. */
static ReaderState *reader_changes(ReaderState *before,ReaderState *after) {
    if(!after||before==after) return NULL;
    if(!before) return after;
    ReaderState delta=*after;
    if(before->expired||(before->possible==after->possible&&before->expired==after->expired))
        delta.expired=delta.possible=NULL;
    for(int i=0;i<2;++i) delta.child[i]=reader_changes(before->child[i],after->child[i]);
    if(!delta.possible&&!delta.child[0]&&!delta.child[1]) return NULL;
    ReaderState *result=om_alloc(sizeof(*result)); *result=delta;
    return result;
}
static ReaderState *reader_apply(ReaderState *current,ReaderState *changes) {
    if(!changes||current==changes) return current;
    if(!current) return changes;
    ReaderState update=*current;
    if(!current->expired&&changes->possible) {
        if(changes->expired) update.expired=update.possible=changes->expired;
        else update.possible=current->possible?reader_union(current->possible,changes->possible):changes->possible;
    }
    for(int i=0;i<2;++i) update.child[i]=reader_apply(current->child[i],changes->child[i]);
    if(update.expired==current->expired&&update.possible==current->possible&&
       update.child[0]==current->child[0]&&update.child[1]==current->child[1]) return current;
    ReaderState *result=om_alloc(sizeof(*result)); *result=update;
    return result;
}
static void reader_publish(ReaderContext *c,ReaderState *changes) {
    if(!changes) return;
    c->pending=NULL;
    c->base=reader_apply(c->base,changes);
    if(c->split) for(int i=0;i<2;++i) c->arms[i]=reader_apply(c->arms[i],changes);
}
static void reader_success(ReaderFrame *f,ReaderFact value) {
    reader_publish(&f->context,value.on_success);
    if(value.consumed) {
        f->context.pending=NULL;
        ReaderContext *c=&f->context;
        if(!c->split) c->base=reader_mark(c->base,value.consumed,value.pending);
        else {
            ReaderPair *p=reader_selector(*c,value.consumed);
            if(!p&&c->arms[0]==c->arms[1]) {
                c->arms[0]=c->arms[1]=reader_mark(c->arms[0],value.consumed,value.pending);
            } else for(int arm=0;arm<2;++arm) {
                c->arms[arm]=reader_mark(c->arms[arm],value.consumed,value.pending);
                if(p) c->arms[arm]=reader_mark(c->arms[arm],arm?p->right:p->left,value.pending);
            }
            c->base=reader_merge_states(c->arms[0],c->arms[1]);
        }
    }
}
static ReaderField *reader_field(ReaderRecord *rec,Node *field,unsigned key) {
    for(ReaderField *e=rec->fields;e;e=e->next) if(e->field==field&&e->key==key) return e;
    return NULL;
}
static void reader_store_field(ReaderRecord *rec,Node *field,unsigned key,ReaderFact value) {
    ReaderField *entry=om_alloc(sizeof(*entry));
    *entry=(ReaderField){field,key,value,rec->fields}; rec->fields=entry;
}
/* Resolve only the selected field. Cache immutable projections, including
   those from earlier branch snapshots. Long copy chains use a work stack. */
static ReaderFact reader_lookup(ReaderReview *r,ReaderRecord *record,Node *field,unsigned key,Type type) {
    if(!record) return reader_identify(r,type,(ReaderFact){0});
    int depth=0;
    ReaderRecord *rec=record;
    for(;;) {
        ReaderField *found=reader_field(rec,field,key);
        if(!found) {
            ReaderField *a=rec->base?reader_field(rec->base,field,key):NULL;
            ReaderField *b=rec->other?reader_field(rec->other,field,key):NULL;
            ReaderRecord *missing=rec->base&&!a?rec->base:rec->other&&!b?rec->other:NULL;
            if(missing) {
                if(depth==r->walk_capacity) r->walk=core_grow(r->walk,depth,&r->walk_capacity,sizeof(*r->walk));
                r->walk[depth++]=rec; rec=missing; continue;
            }
            ReaderFact v=b?reader_merge_fact(r,rec->merge,a->value,b->value):a?a->value:(ReaderFact){0};
            if(rec->numbers&&!field&&key<rec->extent-1) v.bound=rec->numbers[key];
            v=reader_identify(r,type,v);
            reader_store_field(rec,field,key,v); found=rec->fields;
        }
        if(!depth) return found->value;
        rec=r->walk[--depth];
    }
}
static ReaderFact reader_project(ReaderReview *r,ReaderRecord *record,Node *field) {
    return reader_lookup(r,record,field,0,field->declared);
}
static ReaderFact reader_wrap(ReaderReview *r,Type type,Variant tag,ReaderFact item) {
    ReaderFact result={.known=tag};
    Type payload=payload_type(type,tag);
    if(item.bound.state||item.known||item.record||reader_shape(payload)) {
        result.record=reader_record();
        reader_store_field(result.record,NULL,tag,reader_identify(r,payload,item));
    }
    return result;
}
/* A successful outer wrapper does not consume a nested handoff. Only
   selecting OK on the actual move result revokes the previous generation. */
static ReaderFact reader_unwrap(ReaderReview *r,ReaderFrame *f,ReaderFact value,Variant tag,Type payload) {
    if(tag==V_OK||tag==V_ERR) reader_resolve(f,value.record,0,tag==V_ERR);
    if(tag==V_OK) reader_success(f,value);
    if(tag==V_ERR&&value.failure) {
        ReaderContext before=f->context;
        reader_publish(&f->context,value.failure->any);
        if(value.failure->stopped||value.failure->failed) {
            ReaderPending *p=om_alloc(sizeof(*p));
            before.pending=NULL;
            *p=(ReaderPending){before,value.failure};
            f->context.pending=p;
        }
    }
    /* A case may bind the reason and match it later. Narrow only the
       matching wait, and never undo a subsequent handoff or branch join. */
    if((tag==V_EXEC_FAILED||tag==V_STOPPED)&&f->context.pending&&
       f->context.pending->choice==value.reason) {
        f->context=f->context.pending->before;
        reader_publish(&f->context,tag==V_EXEC_FAILED?value.reason->failed:value.reason->stopped);
    }
    if(!value.record&&!reader_shape(payload)) return (ReaderFact){0};
    ReaderFact item=reader_lookup(r,value.record,NULL,tag,payload);
    item.indexed|=value.indexed;
    return reader_current(f->context,item);
}
/* Return 0 for unknown, -1 for a provably invalid position, 1 on success. */
static int reader_offset(ReaderBound bound,int one_based,unsigned *offset) {
    if(bound.state==RB_UNKNOWN||bound.state==RB_PAIR) return 0;
    if(bound.state==RB_OUTSIDE||(one_based&&!bound.value)) return -1;
    *offset=bound.value-one_based;
    return 1;
}
static ReaderFact reader_write_index(ReaderReview *r,ReaderFact old,Type item,unsigned key,
                                     ReaderFact value,unsigned extent) {
    ReaderRecord *update=reader_record();
    update->base=old.record; update->extent=extent;
    reader_store_field(update,NULL,key,reader_identify(r,item,value));
    return (ReaderFact){.record=update};
}
/* Effects in both operands and the replacement expression have already
   been evaluated exactly once, even for a missing index. */
static ReaderFact reader_sequence(ReaderReview *r,ReaderFrame *f,Expr *e,
                                  ReaderFact left,ReaderFact right,ReaderFact replacement) {
    ReaderFact none={0};
    unsigned extent=left.record?left.record->extent:0;
    Type item=types[e->left->type].first;
    int array=e->kind==EX_ARRAY_OP;
    if(array&&e->slot==ARR_TO) return left;
    if(array&&e->slot==ARR_FROM) {
        unsigned size=types[e->annotation].array_length;
        if(extent&&extent!=size+1) return (ReaderFact){.known=V_NONE};
        if(!extent) {
            ReaderRecord *view=reader_record();
            view->base=left.record; view->extent=size+1;
            left.record=view;
        }
        ReaderFact result=reader_wrap(r,e->type,V_SOME,left);
        if(!extent) result.known=V_INVALID;
        return result;
    }
    if(e->kind==EX_APPEND) {
        if(!extent||extent==UINT_MAX) return none;
        return reader_write_index(r,left,item,extent-1,right,extent+1);
    }
    unsigned key=0;
    int known=reader_offset(right.bound,!array,&key);
    if(extent==1||known<0||(known&&extent&&key>=extent-1)) return (ReaderFact){.known=V_NONE};
    if(right.bound.state==RB_PAIR&&extent&&types[item].family==F_FILE_READER&&
       (e->kind==EX_AT||(array&&e->slot==ARR_AT))) {
        /* A later independent choice may have replaced the active split.
           Inspect both offsets in today's joined state in that case. Never
           pair reader alternatives by numeric order or by a reused name. */
        ReaderMerge *join=reader_choice_join(f->context,right);
        ReaderFact choices[2]={0};
        int valid=0;
        for(int arm=0;arm<2;arm++) {
            unsigned pos=join?right.choice->arms[arm].bound.value:
                         arm?right.bound.other:right.bound.value;
            if(!array&&!pos) continue;
            unsigned offset=array?pos:pos-1;
            if(offset>=extent-1) continue;
            ReaderFact v=reader_lookup(r,left.record,NULL,offset,item);
            choices[arm]=join?reader_choice_value(v,f->context,arm):v;
            ++valid;
        }
        if(!valid) return (ReaderFact){.known=V_NONE};
        if(!join) {
            join=om_alloc(sizeof(*join));
            join->left=join->right=f->context;
        }
        ReaderFact value=reader_merge_fact(r,join,choices[0],choices[1]);
        value.indexed|=left.indexed||(r->parent&&right.bound.from_root);
        ReaderFact result=reader_wrap(r,e->type,V_SOME,value);
        if(valid<2) result.known=V_INVALID;
        return result;
    }
    if(!known) return none;
    ReaderFact value;
    if(e->kind==EX_REPLACE) value=reader_write_index(r,left,item,key,replacement,extent);
    else value=reader_current(f->context,reader_lookup(r,left.record,NULL,key,item));
    value.indexed|=left.indexed||(r->parent&&right.bound.from_root);
    if(array&&e->slot==ARR_GET) return value;
    ReaderFact result=reader_wrap(r,e->type,V_SOME,value);
    if(!extent) result.known=V_INVALID;
    return result;
}
static void reader_route(ReaderReview *r,Buffer *out,Expr *call) {
    append(out,"[");
    for(int j=0;call->kind==EX_CALL;++j) {
        Node *ret=r->summaries[call->fn].statement;
        if(j) append(out,",");
        write_location(out,ret,1); call=ret->expr;
    }
    append(out,"]");
}
static int reader_indexed(ReaderPath *path) {
    for(;path;path=path->next) if(!path->field) return 1;
    return 0;
}
static void reader_write_path(Buffer *out,ReaderPath *path) {
    append(out,"[");
    for(ReaderPath *p=path;p;p=p->next) {
        if(p!=path) append(out,",");
        if(p->field) write_location(out,p->field,1);
        else {
            char offset[48];
            snprintf(offset,sizeof(offset),"{\"arrayOffset\":%u}",p->offset);
            append(out,offset);
        }
    }
    append(out,"]");
}
static void reader_write_operand(ReaderReview *r,Buffer *out,Expr *e,Expr *arg) {
    Expr *root=reader_path_root(arg);
    ReaderPath *path=reader_prepend_path(arg,NULL);
    if(root->kind==EX_REF) {
        append(out,",\"binding\":"); write_location(out,root->ref.declaration,1);
        char range[96]; snprintf(range,sizeof(range),",\"startByte\":%zu,\"endByte\":%zu",root->ref.start,reader_indexed(path)?root->ref.end:arg->ref.end);
        append(out,range);
    }
    if(path) {
        append(out,reader_indexed(path)?",\"operandPath\":":",\"fields\":");
        reader_write_path(out,path);
    }
    if(root->kind==EX_CALL&&r->summaries[root->fn].parameter&&r->summaries[root->fn].primitive==EX_REF) {
        append(out,",\"accessorRoute\":"); reader_route(r,out,root);
    }
    if(e->kind==EX_CALL&&r->summaries[e->fn].path) {
        ReaderPath *callee=r->summaries[e->fn].path;
        append(out,reader_indexed(callee)?",\"calleePath\":":",\"calleeFields\":");
        reader_write_path(out,callee);
    }
}
static ReaderOrder *reader_cleanup_order(ReaderReview *,ReaderMove);
/* A caller only observes a scope's result after the scope has closed.
   During cleanup a still-draining ancestor may already have closed a grant.
   A merged value is definite only when every alternative has expired. */
static ReaderFact reader_lifetime(ReaderReview *r,ReaderFact v) {
    if(!v.owners||v.expired) return v;
    ReaderProof *closed=NULL;
    int all=!v.unknown_owner;
    for(int i=0;i<v.owners->count;++i) {
        ReaderMove item=v.owners->moves[i];
        ReaderZone *p=r->zone;
        while(p&&p!=item.owner) p=p->outer;
        if(p) {
            item.order=reader_cleanup_order(r,item);
            if(!item.order) { all=0; continue; }
        }
        if(!closed) {
            closed=om_alloc(sizeof(*closed)+(size_t)v.owners->count*sizeof(ReaderMove));
            closed->count=0;
        }
        closed->moves[closed->count++]=item;
    }
    if(closed) {
        if(all) v.expired=v.possible=closed;
        else v.possible=v.possible?reader_union(v.possible,closed):closed;
    }
    return v;
}
static void reader_invocations(Buffer *out,ReaderReview *r) {
    if(!r->parent) return;
    reader_invocations(out,r->parent);
    if(r->parent->parent) append(out,",");
    write_location(out,r->via,1);
}
static void reader_visits(Buffer *out,ReaderIteration *v) {
    if(v->outer) { reader_visits(out,v->outer); append(out,","); }
    append(out,"{\"loop\":"); write_location(out,v->loop,1);
    char text[40]; snprintf(text,sizeof(text),",\"visit\":%u}",v->visit);
    append(out,text);
}
static void reader_finding(ReaderReview *r,Node *n,Expr *e,Expr *arg,ExprKind op,ReaderProof *proof,int definite,int concurrent,int indexed,ReaderAccess *earlier) {
    int exits=0,crosses=0,members=0,orders=0;
    for(int k=0;k<proof->count;++k) {
        ReaderMove m=proof->moves[k];
        if(m.order) ++orders;
        else if(m.owner) ++exits;
        if(m.member) ++members;
        indexed|=m.indexed;
        if((m.owner&&!m.order?m.owner->branch:m.branch)!=r->branch) crosses=1;
    }
    /* An independent incident in a child belongs to its own pass. A
       caller-supplied count or subscript can instead select the grant
       or operation here. Do not carry that selection into unrelated uses. */
    if(r->parent&&!crosses&&!indexed&&!r->in_bound&&!((exits||members||orders)&&r->focused)) return;
    Buffer *out=definite?r->out:&r->conditional;
    int *count=definite?&r->findings:&r->candidates;
    if((*count)++) append(out,",");
    append(out,definite?"{\"code\":\"expired-reader\"":"{\"code\":\"conditional-reader\"");
    if(concurrent) append(out,",\"concurrent\":true");
    ReaderIteration *visit=earlier?earlier->iteration:r->iteration;
    if(visit) {
        append(out,",\"iterations\":["); reader_visits(out,visit); append(out,"]");
    }
    append(out,",\"function\":"); write_location(out,earlier?earlier->fn->node:r->fn->node,1);
    append(out,",\"use\":"); write_location(out,n,1);
    append(out,",\"operation\":"); json_string(out,op==EX_FILE_MOVE?"file.move_read":op==EX_FILE_CHUNK?"file.read_chunk":"file.byte_at");
    reader_write_operand(r,out,e,arg);
    if(e->kind==EX_CALL) { append(out,",\"useRoute\":"); reader_route(r,out,e); }
    append(out,",\"transfers\":[");
    int printed=0;
    for(int k=0;k<proof->count;++k) {
        if(proof->moves[k].owner) continue;
        if(printed++) append(out,",");
        append(out,"{\"site\":"); write_location(out,proof->moves[k].statement,1);
        if(proof->moves[k].member) {
            append(out,",\"taskStart\":"); write_location(out,proof->moves[k].member,1);
        }
        Expr *move=proof->moves[k].expression,*source=move->left;
        if(move->kind==EX_CALL) for(int j=0;j<move->argc;++j)
            if(move->arguments[j].slot+1==r->summaries[move->fn].parameter) source=move->arguments[j].value;
        if(source&&(reader_projection(source)||source->kind==EX_CALL||
                    (move->kind==EX_CALL&&r->summaries[move->fn].path))) reader_write_operand(r,out,move,source);
        append(out,",\"route\":"); reader_route(r,out,move);
        append(out,"}");
    }
    append(out,"]");
    if(exits) {
        append(out,",\"scopeExits\":[");
        printed=0;
        for(int k=0;k<proof->count;++k) {
            ReaderMove m=proof->moves[k];
            if(!m.owner||m.order) continue;
            if(printed++) append(out,",");
            append(out,"{\"site\":"); write_location(out,m.owner->site,1);
            append(out,",\"body\":"); write_location(out,functions[m.owner->start->left->fn].node,1);
            Node *actual=m.statement;
            if(m.expression->kind==EX_CALL) {
                append(out,",\"call\":"); write_location(out,m.statement,1);
                append(out,",\"route\":"); reader_route(r,out,m.expression);
                for(Expr *step=m.expression;step->kind==EX_CALL;step=actual->expr)
                    actual=r->summaries[step->fn].statement;
            }
            append(out,",\"acquire\":"); write_location(out,actual,1);
            append(out,",\"operation\":"); json_string(out,m.expression->kind==EX_FILE_OPEN?"file.open_read":"file.move_read");
            append(out,"}");
        }
        append(out,"]");
    }
    if(orders) {
        append(out,",\"cleanupOrder\":[");
        printed=0;
        for(int k=0;k<proof->count;++k) {
            ReaderMove m=proof->moves[k];
            if(!m.order) continue;
            if(printed++) append(out,",");
            append(out,"{\"register\":"); write_location(out,m.order->registration,1);
            append(out,",\"launch\":"); write_location(out,m.issuer->site,1);
            append(out,",\"channel\":"); write_location(out,m.order->channel,1);
            append(out,",\"receive\":"); write_location(out,m.order->receive,1);
            append(out,",\"acquire\":"); write_location(out,m.statement,1);
            append(out,",\"operation\":"); json_string(out,m.expression->kind==EX_FILE_OPEN?"file.open_read":"file.move_read");
            append(out,"}");
        }
        append(out,"]");
    }
    if(earlier) {
        append(out,",\"via\":[");
        for(int k=0;k<earlier->depth;++k) {
            if(k) append(out,",");
            write_location(out,earlier->via[k],1);
        }
        append(out,"]");
    } else if(exits||r->parent) {
        append(out,",\"via\":["); reader_invocations(out,r); append(out,"]");
    }
    append(out,"}");
}
#include "reader_limits.inc"
#include "reader_scopes.inc"

static ReaderFact reader_expr(ReaderReview *r,ReaderFrame *f,Node *n,Expr *e) {
    ReaderFact none={0};
    if(!e||!reader_step(f)) return none; /* expression tick */
    if(e->kind==EX_VALUE&&e->type==TY_INTEGER) {
        unsigned value;
        if(num_bounded_unsigned(e->value.number,UINT_MAX,&value))
            none.bound=(ReaderBound){value,0,RB_VALID,!r->parent};
        else none.bound=(ReaderBound){0,0,RB_OUTSIDE,!r->parent};
        return none;
    }
    if(e->kind==EX_REF) {
        if(!reader_step(f)) return none; /* load */
        ReaderFact *slot=&f->slots[e->slot];
        *slot=reader_identify(r,e->type,*slot);
        /* Name one loaded two-valued decision, not its spelling or the
           expression that produced it. Copies and argument binding preserve
           the token. An unrelated store drops it. Bit zero denotes negation. */
        if(e->type==TY_BOOLEAN&&!slot->decision&&r->serial<UINT_MAX/2)
            slot->decision=(++r->serial)<<1;
        return reader_current(f->context,*slot);
    }
    if(e->kind==EX_START||e->kind==EX_SCOPE||e->kind==EX_CLEANUP||
       (e->kind==EX_CALL&&!r->summaries[e->fn].parameter&&reader_relevant(&functions[e->fn])))
        return reader_invoke(r,f,n,e);
    ReaderFact left=reader_expr(r,f,n,e->left);
    if(e->kind==EX_UNARY&&e->type==TY_BOOLEAN&&equal(e->name,"not")) {
        if(left.decision) none.decision=left.decision^1u;
        return none;
    }
    if(e->kind==EX_WAIT) {
        reader_resolve(f,left.record,1,0);
        return left;
    }
    if(e->kind==EX_FILE_OPEN) return reader_grant(r,n,e,r->zone);
    if(e->kind==EX_FILE_RECEIVE) {
        ReaderFact accepted=reader_wrap(r,e->type,V_OK,(ReaderFact){.receiver=r->zone});
        accepted.known=V_INVALID; return accepted;
    }
    if(e->kind==EX_FIELD) {
        ReaderFact field=reader_project(r,left.record,e->ref.declaration);
        field.indexed|=left.indexed;
        return reader_current(f->context,field);
    }
    if(e->kind==EX_RECORD||e->kind==EX_COPY) {
        if(e->kind==EX_COPY&&!e->argc) return left;
        none.record=reader_record();
        if(e->kind==EX_COPY) none.record->base=left.record;
        for(int i=0;i<e->argc;++i) {
            Argument *arg=&e->arguments[i];
            ReaderFact v=reader_expr(r,f,n,arg->value);
            reader_store_field(none.record,arg->site.declaration,0,reader_identify(r,arg->value->type,v));
        }
        return none;
    }
    if(e->kind==EX_PROPAGATE) {
        if(!reader_step(f)) return none;
        reader_return(r,f,left,1);
        if(left.known==V_ERR) { f->live=0; return none; }
        return reader_unwrap(r,f,left,V_OK,e->type);
    }
    if(e->kind==EX_VARIANT) return reader_wrap(r,e->type,e->tag,left);
    if(e->kind==EX_BINARY&&(equal(e->name,"and")||equal(e->name,"or"))) {
        int stop=equal(e->name,"and")?LOGIC_FALSE:LOGIC_TRUE;
        if(e->left->kind==EX_VALUE) {
            if(e->left->value.boolean!=stop) reader_expr(r,f,n,e->right);
        } else {
            ReaderFrame *rhs=reader_frame(r,f); reader_expr(r,rhs,n,e->right);
            reader_join(r,f,rhs); reader_recycle(r,rhs);
        }
        return none;
    }
    ReaderFact right=reader_expr(r,f,n,e->right);
    if(e->kind==EX_LIST) {
        /* A known length can rule out an entire arm or loop even when
           its elements do not carry readers. Keep scalar literals sparse. */
        int captures=reader_shape(e->type);
        none.record=reader_record();
        none.record->extent=e->length+1;
        unsigned index=0;
        for(Expr *v=e->elements;v;v=v->next_element) {
            ReaderFact item=reader_expr(r,f,n,v);
            /* Single numbers fit the compact table. A correlated pair
               also needs its join and orientation, like a reader field. */
            if(item.bound.state&&!item.choice) {
                if(!none.record->numbers)
                    none.record->numbers=om_alloc((size_t)e->length*sizeof(ReaderBound));
                none.record->numbers[index]=item.bound;
            } else if(captures||item.choice||item.known||item.record)
                reader_store_field(none.record,NULL,index,reader_identify(r,v->type,item));
            ++index;
        }
        return none;
    }
    if(e->kind==EX_AT||e->kind==EX_ARRAY_OP||e->kind==EX_APPEND||e->kind==EX_REPLACE) {
        ReaderFact replacement=reader_expr(r,f,n,e->elements);
        if(!f->live||(e->kind==EX_ARRAY_OP&&e->slot==ARR_LENGTH)) return none;
        return reader_sequence(r,f,e,left,right,replacement);
    }
    Expr *arg=NULL; ReaderFact operand={0};
    if(e->kind==EX_FILE_BYTE||e->kind==EX_FILE_CHUNK||e->kind==EX_FILE_MOVE) { arg=e->left; operand=left; }
    for(int k=0;k<e->argc;++k) {
        Argument *a=&e->arguments[k]; ReaderFact value=reader_expr(r,f,n,a->value);
        if(e->kind==EX_CALL&&a->slot+1==r->summaries[e->fn].parameter) { arg=a->value; operand=value; }
        if(e->kind==EX_CALL&&a->slot+1==r->summaries[e->fn].destination) right=value;
    }
    for(Expr *v=e->elements;v;v=v->next_element) reader_expr(r,f,n,v);
    if(!f->live) return none;
    if(arg) {
        ExprKind op=e->kind==EX_CALL?r->summaries[e->fn].primitive:e->kind;
        if(e->kind==EX_CALL) {
            for(ReaderPath *p=r->summaries[e->fn].path;p;p=p->next)
                operand=reader_lookup(r,operand.record,p->field,p->field?0:p->offset,p->type);
            if(op==EX_REF) return reader_current(f->context,operand);
        }
        /* A later operand can confirm a transfer after the reader was loaded. */
        operand=reader_lifetime(r,reader_current(f->context,operand));
        ReaderProof *proof=operand.expired,*possible=operand.possible;
        if(proof) {
            reader_finding(r,n,e,arg,op,proof,1,0,operand.indexed,NULL); none.known=V_ERR; return none;
        }
        int concurrent=0;
        ReaderProof *overlap=reader_concurrent(f,operand.id,&concurrent);
        if(overlap) possible=possible?reader_union(possible,overlap):overlap;
        if(possible) reader_finding(r,n,e,arg,op,possible,0,concurrent,operand.indexed,NULL);
        reader_remember(r,operand.id,n,e,arg,op);
        if(op==EX_FILE_MOVE&&operand.id) {
            if(e->kind==EX_CALL) {
                for(ReaderPath *p=r->summaries[e->fn].destination_path;p;p=p->next)
                    right=reader_lookup(r,right.record,p->field,p->field?0:p->offset,p->type);
            }
            if(!reader_step(f)) return none;
            if(!reader_may_move(r,operand,right.receiver)) return (ReaderFact){.known=V_ERR};
            none=reader_grant(r,n,e,right.receiver);
            none.consumed=operand.id; none.pending=reader_proof(r,n,e);
            none.pending->moves[0].indexed|=operand.indexed;
            reader_other_uses(r,f,operand.id,none.pending);
            /* A machine may stop immediately after the operation, even
               before the next propagate, match, assignment or return. */
            if(r->member) {
                ReaderState *change=reader_mark(NULL,operand.id,none.pending);
                r->interruptions=reader_apply(r->interruptions,reader_merge_states(NULL,change));
            }
        }
    }
    return reader_identify(r,e->type,none);
}
#include "reader_loops.inc"
static void reader_body(ReaderReview *r,ReaderFrame *f,Node *list) {
    for(Node *n=list;n&&reader_step(f);n=n->next) { /* statement tick */
        if(n->kind==K_LOOP) { reader_loop(r,f,n); continue; }
        ReaderFact value=reader_expr(r,f,n,n->expr);
        if(!f->live) return;
        switch(n->kind) {
            case K_CONST: case K_VAR: case K_SET:
                if(reader_step(f)) f->slots[n->slot]=value;
                break;
            case K_RETURN:
                if(reader_step(f)) reader_return(r,f,value,0);
                f->live=0; break;
            case K_BREAK: case K_CONTINUE: f->live=0; break;
            case K_MATCH: case K_IF: {
                ReaderFrame *joined=reader_frame(r,NULL); joined->live=0;
                unsigned test=n->kind==K_IF&&n->expr->type==TY_BOOLEAN?value.decision:0;
                for(Node *b=n->child;b;b=b->next) {
                    if(n->kind==K_MATCH&&value.known&&value.known!=b->pattern->tag) continue;
                    if(n->kind==K_IF&&n->expr->kind==EX_VALUE) {
                        int literal=n->expr->value.boolean;
                        if(b->kind!=(literal==LOGIC_UNKNOWN?K_UNKNOWN:literal?K_THEN:K_ELSE)) continue;
                    }
                    ReaderFrame *branch=reader_frame(r,f);
                    /* Project the current frame, never a saved copy of the
                       old branch. Keep revocations since the first choice.
                       Leave independent tests and unresolved waits merged. */
                    ReaderMerge *prior=f->context.split;
                    if(test&&prior&&!f->context.pending&&(prior->decision>>1)==(test>>1))
                        reader_choice_frame(r,branch,(test!=prior->decision)^(b->kind==K_ELSE));
                    if(n->kind==K_MATCH) {
                        Type type=n->expr->type;
                        ReaderFact item=value;
                        for(Pattern *p=b->pattern;p;p=p->inner) {
                            if(item.known&&item.known!=p->tag) { branch->live=0; break; }
                            type=payload_type(type,p->tag);
                            item=reader_unwrap(r,branch,item,p->tag,type);
                        }
                        if(branch->live&&b->name) branch->slots[b->slot]=item;
                    }
                    reader_body(r,branch,b->child);
                    ReaderMerge *merge=reader_join(r,joined,branch);
                    if(merge&&test) merge->decision=test^(n->child->kind==K_ELSE);
                    reader_recycle(r,branch);
                }
                f->live=0; reader_join(r,f,joined); reader_recycle(r,joined); break;
            }
            default: break;
        }
    }
}
static int write_reader_review(Buffer *out,Node *selected) {
    if(selected&&selected->kind!=K_FUNCTION) om_fail("E_VIEW","읽기표를 검토할 함수를 선택하세요.");
    append(out,"\"analysis\":\"reader-after-handoff\",\"selected\":");
    if(selected) write_location(out,selected,1); else append(out,"null");
    append(out,",\"findings\":[");
    ReaderZone root={0};
    ReaderWork work={.calls=65536,.loops=65536,.prefixes=65536};
    ReaderReview r={.zone=&root,.work=&work,.summaries=reader_summaries(),.out=out,.focused=selected!=NULL,
                    .cost=om_alloc((size_t)function_count*sizeof(int))};
    for(int i=0;i<function_count;++i) if(!selected||functions[i].node==selected) {
        r.fn=&functions[i]; r.spares=NULL;
        ReaderFrame *f=reader_frame(&r,NULL);
        for(int k=0;k<r.fn->params;++k) {
            Node *input=r.fn->inputs[k];
            f->slots[input->slot]=reader_identify(&r,input->declared,(ReaderFact){0});
        }
        reader_body(&r,f,body_start(r.fn));
        for(ReaderAccess *u=r.warnings;u;u=u->warning)
            reader_finding(&r,u->site,u->expr,u->arg,u->op,u->conflicts,0,1,0,u);
        r.warnings=NULL;
    }
    append(out,"],\"conditional\":[");
    if(r.candidates) append(out,r.conditional.data);
    append(out,"]");
    reader_write_limits(out,&work);
    append(out,"}");
    if(puts(out->data)==EOF||fflush(stdout)) om_fail("E_IO","읽기표 검토 결과를 출력할 수 없습니다.");
    return r.findings?1:0;
}
#endif
