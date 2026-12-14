/* Definite and conditional evidence about a reader generation. Distinct IDs
   need not denote different handles. Only equality proves an alias. */
typedef struct ReaderPath ReaderPath;
struct ReaderPath { Node *field; ReaderPath *next; };
typedef struct {
    int parameter;                 /* 1-based reader parameter on success */
    Node *statement;               /* sole return proving the summary */
    ExprKind primitive;
    ReaderPath *path;
} ReaderSummary;
typedef struct {
    Node *statement;
    Expr *expression;
} ReaderMove;
typedef struct { int count; ReaderMove moves[]; } ReaderProof;
typedef struct ReaderRecord ReaderRecord;
typedef struct {
    unsigned id,consumed;
    ReaderProof *pending,*expired,*possible;
    Variant known;
    ReaderRecord *record;
} ReaderFact;
/* An immutable, sparse map of revoked generations. The low bits select
   children until the implicit leading 1. Branch snapshots share subtrees. */
typedef struct ReaderState ReaderState;
struct ReaderState { ReaderState *child[2]; ReaderProof *expired,*possible; };
typedef struct ReaderField ReaderField;
struct ReaderField { Node *field; ReaderFact value; ReaderField *next; };
typedef struct ReaderMerge ReaderMerge;
/* Preserve both arms of the latest join for transfers that take place after
   a record was selected. The base state survives subsequent joins. */
typedef struct { ReaderState *base,*arms[2]; ReaderMerge *split; } ReaderContext;
struct ReaderRecord {
    ReaderField *fields;
    ReaderRecord *base,*other,*next_pair;
    ReaderMerge *merge;
};
typedef struct ReaderPair ReaderPair;
struct ReaderPair { unsigned left,right,id; ReaderPair *next; };
struct ReaderMerge { ReaderContext left,right; ReaderRecord *pairs; ReaderPair *ids; };
typedef struct ReaderFrame ReaderFrame;
struct ReaderFrame { ReaderFrame *next; ReaderContext context; int live; ReaderFact slots[]; };
typedef struct {
    Function *fn; ReaderSummary *summaries;
    Buffer *out,conditional; int findings,candidates;
    unsigned serial;
    ReaderFrame *spares;
    ReaderRecord **walk; int walk_capacity;
} ReaderReview;

static Expr *reader_path_root(Expr *e) {
    while(e->kind==EX_FIELD) e=e->left;
    return e;
}
static ReaderPath *reader_prepend_path(Expr *e,ReaderPath *suffix) {
    for(;e->kind==EX_FIELD;e=e->left) {
        ReaderPath *part=om_alloc(sizeof(*part));
        *part=(ReaderPath){e->ref.declaration,suffix}; suffix=part;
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
        } else if(e->kind==EX_REF||e->kind==EX_FIELD) {
            Type payload=types[e->type].family==F_RESULT?types[e->type].first:e->type;
            if(types[payload].family==F_RECORD||types[payload].family==F_FILE_READER) value=e;
        }
        if(value) {
            int param=reader_param(f,value);
            if(param) {
                s[i]=(ReaderSummary){param,n,value==e?EX_REF:e->kind,reader_prepend_path(value,NULL)};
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
                    s[caller]=(ReaderSummary){param,n,s[callee].primitive,path}; queue[count++]=caller;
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
    f->live=source?source->live:1;
    f->context=source?source->context:(ReaderContext){0};
    if(source) memcpy(f->slots,source->slots,bytes); else memset(f->slots,0,bytes);
    return f;
}
static void reader_recycle(ReaderReview *r,ReaderFrame *f) { f->next=r->spares; r->spares=f; }
static int same_reader_move(ReaderMove a,ReaderMove b) { return a.expression==b.expression&&a.statement==b.statement; }
static ReaderProof *reader_proof(Node *n,Expr *e) {
    ReaderProof *p=om_alloc(sizeof(*p)+sizeof(ReaderMove));
    p->count=1; p->moves[0]=(ReaderMove){n,e}; return p;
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
static Type reader_payload_type(Type t) {
    return types[t].family==F_RESULT?types[t].first:t;
}
static ReaderFact reader_identify(ReaderReview *r,Type t,ReaderFact v) {
    Family family=types[reader_payload_type(t)].family;
    if(family==F_RECORD&&!v.record) v.record=reader_record();
    if(family==F_FILE_READER&&!v.id) v.id=++r->serial;
    return v;
}
static ReaderFact reader_merge_fact(ReaderReview *r,ReaderMerge *m,ReaderFact a,ReaderFact b) {
    a=reader_current(m->left,a); b=reader_current(m->right,b);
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
    if(a.record!=b.record) {
        ReaderRecord *pair=m->pairs;
        /* Only intern pairs whose two identities are actually known. */
        while(pair&&!(a.record&&b.record&&pair->base==a.record&&pair->other==b.record)) pair=pair->next_pair;
        if(!pair) {
            pair=reader_record();
            pair->base=a.record?a.record:reader_record();
            pair->other=b.record?b.record:reader_record();
            pair->merge=m; pair->next_pair=m->pairs; m->pairs=pair;
        }
        a.record=pair;
    }
    return a;
}
static void reader_join(ReaderReview *r,ReaderFrame *into,ReaderFrame *from) {
    if(!from->live) return;
    if(!into->live) {
        memcpy(into->slots,from->slots,(size_t)r->fn->slots*sizeof(ReaderFact));
        into->live=1; into->context=from->context; return;
    }
    if(into->context.base==from->context.base&&into->context.split==from->context.split&&
       into->context.arms[0]==from->context.arms[0]&&into->context.arms[1]==from->context.arms[1]&&
       !memcmp(into->slots,from->slots,(size_t)r->fn->slots*sizeof(ReaderFact))) return;
    ReaderMerge *m=om_alloc(sizeof(*m)); m->left=into->context; m->right=from->context;
    for(int i=0;i<r->fn->slots;++i) into->slots[i]=reader_merge_fact(r,m,into->slots[i],from->slots[i]);
    into->context=(ReaderContext){.base=reader_merge_states(m->left.base,m->right.base),
                                  .arms={m->left.base,m->right.base},.split=m};
}
static ReaderFact reader_success(ReaderFrame *f,ReaderFact value) {
    if(value.consumed) {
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
    value.consumed=0; value.pending=NULL; value.known=0;
    return value;
}
static ReaderField *reader_field(ReaderRecord *rec,Node *field) {
    for(ReaderField *e=rec->fields;e;e=e->next) if(e->field==field) return e;
    return NULL;
}
static void reader_store_field(ReaderRecord *rec,Node *field,ReaderFact value) {
    ReaderField *entry=om_alloc(sizeof(*entry));
    *entry=(ReaderField){field,value,rec->fields}; rec->fields=entry;
}
/* Resolve only the selected field. Cache immutable projections, including
   those from earlier branch snapshots. Long copy chains use a work stack. */
static ReaderFact reader_project(ReaderReview *r,ReaderRecord *record,Node *field) {
    if(!record) return reader_identify(r,field->declared,(ReaderFact){0});
    int depth=0;
    ReaderRecord *rec=record;
    for(;;) {
        ReaderField *found=reader_field(rec,field);
        if(!found) {
            ReaderField *a=rec->base?reader_field(rec->base,field):NULL;
            ReaderField *b=rec->other?reader_field(rec->other,field):NULL;
            ReaderRecord *missing=rec->base&&!a?rec->base:rec->other&&!b?rec->other:NULL;
            if(missing) {
                if(depth==r->walk_capacity) r->walk=core_grow(r->walk,depth,&r->walk_capacity,sizeof(*r->walk));
                r->walk[depth++]=rec; rec=missing; continue;
            }
            ReaderFact v=b?reader_merge_fact(r,rec->merge,a->value,b->value):a?a->value:(ReaderFact){0};
            v=reader_identify(r,field->declared,v);
            reader_store_field(rec,field,v); found=rec->fields;
        }
        if(!depth) return found->value;
        rec=r->walk[--depth];
    }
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
static void reader_write_path(Buffer *out,ReaderPath *path) {
    append(out,"[");
    for(ReaderPath *p=path;p;p=p->next) {
        if(p!=path) append(out,",");
        write_location(out,p->field,1);
    }
    append(out,"]");
}
static void reader_write_operand(ReaderReview *r,Buffer *out,Expr *e,Expr *arg) {
    Expr *root=reader_path_root(arg);
    if(root->kind==EX_REF) {
        append(out,",\"binding\":"); write_location(out,root->ref.declaration,1);
        char range[96]; snprintf(range,sizeof(range),",\"startByte\":%zu,\"endByte\":%zu",root->ref.start,arg->ref.end);
        append(out,range);
    }
    if(arg->kind==EX_FIELD) {
        append(out,",\"fields\":"); reader_write_path(out,reader_prepend_path(arg,NULL));
    }
    if(root->kind==EX_CALL&&r->summaries[root->fn].parameter&&r->summaries[root->fn].primitive==EX_REF) {
        append(out,",\"accessorRoute\":"); reader_route(r,out,root);
    }
    if(e->kind==EX_CALL&&r->summaries[e->fn].path) {
        append(out,",\"calleeFields\":"); reader_write_path(out,r->summaries[e->fn].path);
    }
}
static void reader_finding(ReaderReview *r,Node *n,Expr *e,Expr *arg,ExprKind op,ReaderProof *proof,int definite) {
    Buffer *out=definite?r->out:&r->conditional;
    int *count=definite?&r->findings:&r->candidates;
    if((*count)++) append(out,",");
    append(out,definite?"{\"code\":\"expired-reader\"":"{\"code\":\"conditional-reader\"");
    append(out,",\"function\":"); write_location(out,r->fn->node,1);
    append(out,",\"use\":"); write_location(out,n,1);
    append(out,",\"operation\":"); json_string(out,op==EX_FILE_MOVE?"file.move_read":op==EX_FILE_CHUNK?"file.read_chunk":"file.byte_at");
    reader_write_operand(r,out,e,arg);
    if(e->kind==EX_CALL) { append(out,",\"useRoute\":"); reader_route(r,out,e); }
    append(out,",\"transfers\":[");
    for(int k=0;k<proof->count;++k) {
        if(k) append(out,",");
        append(out,"{\"site\":"); write_location(out,proof->moves[k].statement,1);
        Expr *move=proof->moves[k].expression,*source=move->left;
        if(move->kind==EX_CALL) for(int j=0;j<move->argc;++j)
            if(move->arguments[j].slot+1==r->summaries[move->fn].parameter) source=move->arguments[j].value;
        if(source&&(source->kind==EX_FIELD||source->kind==EX_CALL||
                    (move->kind==EX_CALL&&r->summaries[move->fn].path))) reader_write_operand(r,out,move,source);
        append(out,",\"route\":"); reader_route(r,out,move);
        append(out,"}");
    }
    append(out,"]}");
}
static ReaderFact reader_expr(ReaderReview *r,ReaderFrame *f,Node *n,Expr *e) {
    ReaderFact none={0};
    if(!e||!f->live) return none;
    if(e->kind==EX_REF) {
        ReaderFact *slot=&f->slots[e->slot];
        *slot=reader_identify(r,e->type,*slot);
        return reader_current(f->context,*slot);
    }
    if(e->kind==EX_START||e->kind==EX_SCOPE||e->kind==EX_CLEANUP) {
        Expr *call=e->left;
        for(int k=0;k<call->argc;++k) reader_expr(r,f,n,call->arguments[k].value);
        reader_expr(r,f,n,e->right);
        return none;
    }
    ReaderFact left=reader_expr(r,f,n,e->left);
    if(e->kind==EX_FIELD) return reader_current(f->context,reader_project(r,left.record,e->ref.declaration));
    if(e->kind==EX_RECORD||e->kind==EX_COPY) {
        if(e->kind==EX_COPY&&!e->argc) return left;
        none.record=reader_record();
        if(e->kind==EX_COPY) none.record->base=left.record;
        for(int i=0;i<e->argc;++i) {
            Argument *arg=&e->arguments[i];
            ReaderFact v=reader_expr(r,f,n,arg->value);
            reader_store_field(none.record,arg->site.declaration,reader_identify(r,arg->value->type,v));
        }
        return none;
    }
    if(e->kind==EX_PROPAGATE) {
        if(left.known==V_ERR) f->live=0;
        return reader_success(f,left);
    }
    if(e->kind==EX_VARIANT) {
        if(e->tag==V_OK&&e->left&&
            (types[e->left->type].family==F_FILE_READER||types[e->left->type].family==F_RECORD)) none=left;
        none.known=e->tag; return none;
    }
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
    reader_expr(r,f,n,e->right);
    Expr *arg=NULL; ReaderFact operand={0};
    if(e->kind==EX_FILE_BYTE||e->kind==EX_FILE_CHUNK||e->kind==EX_FILE_MOVE) { arg=e->left; operand=left; }
    for(int k=0;k<e->argc;++k) {
        Argument *a=&e->arguments[k]; ReaderFact value=reader_expr(r,f,n,a->value);
        if(e->kind==EX_CALL&&a->slot+1==r->summaries[e->fn].parameter) { arg=a->value; operand=value; }
    }
    for(Expr *v=e->elements;v;v=v->next_element) reader_expr(r,f,n,v);
    if(!f->live) return none;
    if(arg) {
        ExprKind op=e->kind==EX_CALL?r->summaries[e->fn].primitive:e->kind;
        if(e->kind==EX_CALL) {
            for(ReaderPath *p=r->summaries[e->fn].path;p;p=p->next)
                operand=reader_project(r,operand.record,p->field);
            if(op==EX_REF) return reader_current(f->context,operand);
        }
        /* A later operand can confirm a transfer after the reader was loaded. */
        operand=reader_current(f->context,operand);
        ReaderProof *proof=operand.expired,*possible=operand.possible;
        if(proof) {
            reader_finding(r,n,e,arg,op,proof,1); none.known=V_ERR; return none;
        }
        if(possible) reader_finding(r,n,e,arg,op,possible,0);
        if(op==EX_FILE_MOVE&&operand.id) { none.consumed=operand.id; none.pending=reader_proof(n,e); }
    }
    return reader_identify(r,e->type,none);
}
/* Loop-carried assignments may differ on every visit, including exits via
   named breaks. Forget those bindings, retaining facts about immutable copies. */
static void reader_forget_writes(ReaderFrame *f,Node *list) {
    for(Node *n=list;n;n=n->next) {
        if(n->kind==K_SET) f->slots[n->slot]=(ReaderFact){0};
        reader_forget_writes(f,n->child);
    }
}
static int reader_empty_loop(Node *n) {
    if(n->mode==LOOP_WHILE&&n->expr->kind==EX_VALUE) return n->expr->value.boolean==LOGIC_FALSE;
    if(n->mode==LOOP_TIMES&&n->expr->kind==EX_VALUE) return n->expr->value.number.sign<=0;
    return n->mode==LOOP_EACH&&n->expr->kind==EX_LIST&&!n->expr->length;
}
static void reader_body(ReaderReview *r,ReaderFrame *f,Node *list) {
    for(Node *n=list;n&&f->live;n=n->next) {
        if(n->kind==K_LOOP) {
            if(n->mode!=LOOP_WHILE) reader_expr(r,f,n,n->expr);
            if(reader_empty_loop(n)) continue;
            reader_forget_writes(f,n->child);
            if(n->mode==LOOP_WHILE) reader_expr(r,f,n,n->expr);
            ReaderFrame *body=reader_frame(r,f); reader_body(r,body,n->child); reader_recycle(r,body);
            reader_forget_writes(f,n->child);
            continue;
        }
        ReaderFact value=reader_expr(r,f,n,n->expr);
        if(!f->live) return;
        switch(n->kind) {
            case K_CONST: case K_VAR: case K_SET: f->slots[n->slot]=value; break;
            case K_RETURN: case K_BREAK: case K_CONTINUE: f->live=0; break;
            case K_MATCH: case K_IF: {
                ReaderFrame *joined=reader_frame(r,NULL); joined->live=0;
                for(Node *b=n->child;b;b=b->next) {
                    if(n->kind==K_MATCH&&value.known&&value.known!=b->pattern->tag) continue;
                    if(n->kind==K_IF&&n->expr->kind==EX_VALUE) {
                        int test=n->expr->value.boolean;
                        if(b->kind!=(test==LOGIC_UNKNOWN?K_UNKNOWN:test?K_THEN:K_ELSE)) continue;
                    }
                    ReaderFrame *branch=reader_frame(r,f);
                    if(n->kind==K_MATCH&&b->pattern->tag==V_OK) {
                        ReaderFact payload=reader_success(branch,value);
                        if(b->name&&!b->pattern->inner&&
                           (types[b->binding_type].family==F_FILE_READER||types[b->binding_type].family==F_RECORD))
                            branch->slots[b->slot]=payload;
                    }
                    reader_body(r,branch,b->child); reader_join(r,joined,branch); reader_recycle(r,branch);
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
    ReaderReview r={.summaries=reader_summaries(),.out=out};
    for(int i=0;i<function_count;++i) if(!selected||functions[i].node==selected) {
        r.fn=&functions[i]; r.spares=NULL;
        ReaderFrame *f=reader_frame(&r,NULL);
        for(int k=0;k<r.fn->params;++k) {
            Node *input=r.fn->inputs[k];
            f->slots[input->slot]=reader_identify(&r,input->declared,(ReaderFact){0});
        }
        reader_body(&r,f,body_start(r.fn));
    }
    append(out,"],\"conditional\":[");
    if(r.candidates) append(out,r.conditional.data);
    append(out,"]}");
    if(puts(out->data)==EOF||fflush(stdout)) om_fail("E_IO","읽기표 검토 결과를 출력할 수 없습니다.");
    return r.findings?1:0;
}
