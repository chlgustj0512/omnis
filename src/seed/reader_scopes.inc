/* Context-sensitive reader checks. Task outputs retain the creation scope
   of each reader, not the scope of the function that forwards its value. */
static ReaderFact reader_expr(ReaderReview *,ReaderFrame *,Node *,Expr *);
static void reader_body(ReaderReview *,ReaderFrame *,Node *);

/* A launch by itself does not order acquisition against registration.
   A successful receive does when no sender for this fresh channel could
   exist before registration. Check both prefixes by binding identity,
   including arguments and nested expressions. Extra aliases, loops on
   the relevant path and exhausted analysis budgets lose the proof. */
typedef struct { Expr *only; int seen,other; } ReaderReferences;
static void reader_count_reference(Expr *e,void *context) {
    ReaderReferences *refs=context;
    if(e->kind!=EX_REF||e->ref.declaration!=refs->only->ref.declaration) return;
    if(e==refs->only) refs->seen=1; else refs->other=1;
}
static int reader_prefix(ReaderWork *work,Node *list,Node *stop,ReaderReferences *refs) {
    for(Node *n=list;n;n=n->next) {
        if(!work->prefixes) return -1;
        --work->prefixes;
        visit_expressions(n->expr,reader_count_reference,refs);
        if(refs->other) return -1;
        if(n==stop) return refs->seen?1:-1;
        int result=reader_prefix(work,n->child,stop,refs);
        if(result) return n->kind==K_LOOP?-1:result;
    }
    return 0;
}
static Expr *reader_channel_success(Node *n) {
    Expr *e=NULL;
    if(n->kind==K_CASE&&n->pattern->tag==V_OK) e=n->parent->expr;
    if(n->kind==K_CONST&&n->expr->kind==EX_PROPAGATE) e=n->expr->left;
    return e&&e->kind==EX_CHANNEL?e:NULL;
}
/* Follow a transparent chain of single-return calls in either argument
   order. The same endpoint must be passed exactly once at each hop. */
static Expr *reader_gate_argument(ReaderWork *work,Expr *call,Node *receive,Expr *input,int depth) {
    Function *fn=&functions[call->fn];
    Node *body=body_start(fn),*stop=receive;
    int slot=reader_param(fn,input);
    if(!slot) {
        if(!depth||!body||body->next||body->kind!=K_RETURN||body->expr->kind!=EX_CALL) return NULL;
        input=reader_gate_argument(work,body->expr,receive,input,depth-1);
        if(!input||(slot=reader_param(fn,input))==0) return NULL;
        stop=body;
    }
    ReaderReferences refs={.only=input};
    if(reader_prefix(work,body,stop,&refs)!=1) return NULL;
    for(int i=0;i<call->argc;i++) {
        Argument *arg=&call->arguments[i];
        if(arg->slot+1==slot&&arg->value->kind==EX_REF) return arg->value;
    }
    return NULL;
}
static ReaderOrder *reader_signal(ReaderReview *cleanup,ReaderMove item) {
    ReaderReview *parent=cleanup->parent;
    ReaderWindow *issuer=item.issuer;
    if(parent->activation!=issuer->caller) return NULL;
    /* Only a success arm, or a propagated result on the straight path
       to the acquisition, guarantees receipt. A failed receive does not. */
    Node *edge=NULL;
    for(Node *n=item.statement;n&&n->parent&&!edge;n=n->parent) {
        Expr *e=reader_channel_success(n);
        if(n->kind==K_CASE&&e&&e->slot==CH_RECEIVE) edge=n;
        if(n->parent->kind==K_MATCH) continue;
        for(Node *s=n->parent->child;s&&s!=n&&!edge;s=s->next) {
            if(!parent->work->prefixes) return NULL;
            --parent->work->prefixes;
            e=reader_channel_success(s);
            if(s->kind==K_CONST&&e&&e->slot==CH_RECEIVE) edge=s;
        }
    }
    if(!edge) return NULL;
    Expr *input=reader_channel_success(edge)->left;
    if(input->kind!=EX_REF||input->ref.declaration->kind!=K_INPUT) return NULL;
    Node *receive=edge->kind==K_CASE?edge->parent:edge;
    Expr *actual=reader_gate_argument(parent->work,issuer->call,receive,input,MAX_DEPTH);
    if(!actual) return NULL;
    Node *binding=actual->ref.declaration;
    Expr *open=reader_channel_success(binding);
    if(!open||open->slot>CH_DIRECT) return NULL;
    ReaderReferences outer={.only=actual};
    if(reader_prefix(parent->work,body_start(parent->fn),cleanup->via,&outer)!=1) return NULL;
    ReaderOrder *proof=om_alloc(sizeof(*proof));
    *proof=(ReaderOrder){cleanup->via,binding->kind==K_CASE?binding->parent:binding,receive};
    return proof;
}

static ReaderOrder *reader_cleanup_order(ReaderReview *r,ReaderMove item) {
    if(!item.issuer) return NULL;
    for(ReaderReview *c=r;c->parent;c=c->parent) {
        if(c->zone->outer!=item.owner||c->zone==c->parent->zone||c->zone->start->kind!=EX_CLEANUP) continue;
        for(ReaderOpen *p=c->window->pending;p;p=p->next) {
            if(p->window!=item.issuer||p->waited) continue;
            ReaderOrder *proof=reader_signal(c,item);
            if(!proof&&(!c->parent->parent||r->focused||item.branch!=r->branch))
                reader_limit(c->parent,c->via,c->via_call,"cleanup-order");
            return proof;
        }
        break;
    }
    return NULL;
}

static ReaderFact reader_grant(ReaderReview *r,Node *n,Expr *e,ReaderZone *owner) {
    ReaderFact fresh=reader_identify(r,types[e->type].first,(ReaderFact){0});
    if(owner) {
        fresh.owners=reader_proof(r,n,e);
        fresh.owners->moves[0].owner=owner;
        if(r->window) {
            fresh.owners->moves[0].issuer=r->window;
            r->window->grants=1;
        }
    }
    ReaderFact result=reader_wrap(r,e->type,V_OK,fresh);
    result.known=V_INVALID; /* never assume that an acquisition succeeds */
    return result;
}

static void reader_collect(ReaderReview *r,ReaderFrame *f,int failure,ReaderFact v) {
    ReaderOutput *out=&r->returned[failure];
    v=reader_current(f->context,v);
    if(!out->seen) { out->seen=1; out->value=v; return; }
    ReaderMerge *merge=om_alloc(sizeof(*merge));
    out->value=reader_merge_fact(r,merge,out->value,v);
}

/* Count only mandatory instructions, never predict a scheduler turn.
   The remaining value is an upper bound. A join keeps the larger budget.
   Ticks, loads and the move itself are shared by both expression lowerers. */
static int reader_step(ReaderFrame *f) {
    if(!f->live) return 0;
    if(!f->fuel) { f->live=0; return 0; }
    if(f->fuel!=UINT_MAX) --f->fuel;
    return 1;
}
static int reader_may_move(ReaderReview *r,ReaderFact reader,ReaderZone *destination) {
    /* file_move requires both ownership and a strict ancestor receiver. */
    if(destination) {
        ReaderZone *outer=r->zone->outer;
        while(outer&&outer!=destination) outer=outer->outer;
        if(!outer) return 0;
    }
    if(!reader.owners||reader.unknown_owner) return 1;
    for(int i=0;i<reader.owners->count;++i)
        if(reader.owners->moves[i].owner==r->zone) return 1;
    return 0;
}
static void reader_exit(ReaderReview *r,ReaderFrame *f,int failed,ReaderState *effects,ReaderFact value) {
    r->exits=reader_open_union(r->exits,f->open);
    ReaderState *delta=reader_changes(r->entry,reader_apply(f->context.base,effects));
    ReaderState **changes=failed?&r->on_failure:&r->on_success;
    *changes=r->returned[failed].seen?reader_merge_states(*changes,delta):delta;
    reader_collect(r,f,failed,value);
}

/* An error can contain a reader too. In particular, a failed task can
   publish that reader through execution_failed, never through stopped. */
static void reader_return(ReaderReview *r,ReaderFrame *f,ReaderFact result,int propagation) {
    if(!r->parent) return;
    TypeInfo type=types[r->fn->result];
    if(type.family!=F_RESULT) {
        if(!propagation) reader_exit(r,f,0,NULL,result);
        return;
    }
    if(result.known!=V_OK)
        reader_exit(r,f,1,result.failure?result.failure->any:NULL,
                    reader_lookup(r,result.record,NULL,V_ERR,type.second));
    if(!propagation&&result.known!=V_ERR) {
        reader_success(f,result);
        reader_exit(r,f,0,NULL,reader_lookup(r,result.record,NULL,V_OK,type.first));
    }
}

static int reader_relevant(Function *fn) {
    if(reader_shape(fn->result)) return 1;
    for(int j=0;j<fn->params;++j) if(reader_shape(fn->inputs[j]->declared)) return 1;
    return 0;
}

/* Do not turn recursion or a fan-out of helpers into an unbounded tree.
   A cut edge loses its facts and is reported, never treated as a proof. */
static int reader_statements(Node *list) {
    int count=0;
    for(Node *p=list;p;p=p->next) count+=1+reader_statements(p->child);
    return count;
}
static int reader_expand(ReaderReview *r,Function *fn,Node *site,Expr *call,int level) {
    int *cost=&r->cost[fn-functions];
    if(!*cost) *cost=1+fn->slots+reader_statements(body_start(fn));
    if(level>READER_DEPTH||r->depth>=MAX_DEPTH) return reader_limit(r,site,call,"call-depth");
    if(r->work->calls<*cost) return reader_limit(r,site,call,"call-budget");
    for(ReaderReview *p=r;p;p=p->parent)
        if(p->fn==fn) return reader_limit(r,site,call,"recursion");
    r->work->calls-=*cost;
    return 1;
}

/* A negative or too-large literal is a start refusal in task_start.
   Even a one-step budget can only execute the first statement tick
   (lower_body), never publish a return. Leave dynamic budgets unbounded. */
static int reader_task_budget(Expr *e,unsigned *fuel) {
    int negative=0;
    while(e) {
        if(e->kind==EX_REF&&e->ref.declaration->kind==K_CONST) e=e->ref.declaration->expr;
        else if(e->kind==EX_UNARY&&(equal(e->name,"-")||equal(e->name,"+"))) {
            negative^=equal(e->name,"-"); e=e->left;
        } else break;
    }
    if(!e||e->kind!=EX_VALUE) return 1;
    Number value=negative?num_neg(e->value.number):e->value.number;
    if(!num_bounded_unsigned(value,UINT_MAX,fuel)) return -1;
    return *fuel>1;
}

/* An ordinary call can delegate to a callee without nesting the C walker.
   Keep every checked binding, return, instruction tick and diagnostic site. */
struct ReaderCall {
    ReaderReview review;
    ReaderFrame *frame;
    ReaderCall *previous;
};

static int reader_delegate(ReaderReview *r,Node *body) {
    if(!body||body->next||body->kind!=K_RETURN) return 0;
    Expr *e=body->expr;
    if(e->kind!=EX_CALL||r->summaries[e->fn].parameter||!reader_relevant(&functions[e->fn])) return 0;
    for(int i=0;i<e->argc;++i) {
        Expr *arg=e->arguments[i].value;
        if(arg->kind!=EX_REF||arg->ref.declaration->kind!=K_INPUT) return 0;
    }
    return 1;
}

static int reader_enter(ReaderCall *slot,ReaderReview *r,ReaderFrame *f,Node *n,Expr *e,
                        int level,ReaderFact *immediate) {
    int task=e->kind!=EX_CALL;
    Expr *call=task?e->left:e;
    Function *fn=&functions[call->fn];
    unsigned fuel=UINT_MAX;
    int budget=task?reader_task_budget(e->right,&fuel):1;
    int relevant=budget>0&&reader_relevant(fn);
    int expand=relevant&&reader_expand(r,fn,n,call,level);
    ReaderReview *nested=&slot->review;
    *nested=(ReaderReview){.fn=fn,.level=level,.parent=r,.via=n,.via_call=call,.zone=r->zone,.depth=r->depth+1,
                         .work=r->work,.iteration=r->iteration,.in_bound=r->in_bound,
                         .branch=r->parent?r->branch:e,.focused=r->focused,.cost=r->cost};
    ReaderFrame *frame=expand?reader_frame(nested,NULL):NULL;
    /* Arguments run once, in caller order, even for a refused start. */
    for(int i=0;i<call->argc;++i) {
        Argument *arg=&call->arguments[i];
        ReaderFact v=reader_expr(r,f,n,arg->value);
        if(expand) frame->slots[fn->inputs[arg->slot]->slot]=v;
    }
    if(task) reader_expr(r,f,n,e->right);
    if(!reader_step(f)) return 0; /* call or launch */
    if(budget<0) { immediate->known=V_ERR; return 0; }
    if(!budget&&e->kind!=EX_CLEANUP) {
        ReaderFact stopped={.known=V_ERR,.record=reader_record()};
        reader_store_field(stopped.record,NULL,V_ERR,(ReaderFact){.known=V_STOPPED});
        ReaderFact start=reader_wrap(r,e->type,V_OK,stopped);
        start.known=V_INVALID;
        *immediate=start; return 0;
    }
    if(!expand) { *immediate=reader_identify(r,e->type,(ReaderFact){0}); return 0; }
    if(e->kind==EX_SCOPE||e->kind==EX_CLEANUP) {
        nested->zone=om_alloc(sizeof(ReaderZone));
        *nested->zone=(ReaderZone){r->zone,n,e,r->branch};
    }
    /* A task starts with its own fuel. Ordinary calls run on the same
       machine. Only members share the caller's ownership across a wait. */
    frame->fuel=task?fuel:f->fuel;
    nested->member=task?(e->kind==EX_START?n:NULL):r->member;
    frame->context=f->context; nested->entry=f->context.base;
    if(e->kind!=EX_CLEANUP) frame->open=f->open;
    nested->window=task?om_alloc(sizeof(ReaderWindow)):r->window;
    nested->activation=++r->serial;
    if(task) {
        nested->window->site=n; nested->window->call=call;
        nested->window->caller=r->activation;
        if(e->kind==EX_CLEANUP) nested->window->pending=f->open;
    }
    nested->summaries=r->summaries;
    nested->serial=r->serial; nested->out=r->out; nested->conditional=r->conditional;
    nested->findings=r->findings; nested->candidates=r->candidates;
    slot->frame=frame;
    return 1;
}

static ReaderFact reader_finish(ReaderReview *nested,ReaderFrame *f,Expr *e) {
    ReaderReview *r=nested->parent;
    Function *fn=nested->fn;
    int task=e->kind!=EX_CALL;
    r->serial=nested->serial;
    r->conditional=nested->conditional;
    r->findings=nested->findings; r->candidates=nested->candidates;

    ReaderOutput *success=&nested->returned[0],*failure=&nested->returned[1];
    if(e->kind==EX_CLEANUP) return (ReaderFact){0};
    if(!task&&(success->seen||failure->seen)) f->open=nested->exits;
    if(r->member&&nested->interruptions)
        r->interruptions=reader_apply(r->interruptions,nested->interruptions);
    if(types[fn->result].family!=F_RESULT) {
        reader_publish(&f->context,nested->on_success);
        return success->value;
    }
    ReaderFact result={.record=reader_record()};
    /* A distinct scope cannot move a borrowed grant out of its parent.
       Ordinary members and synchronous calls share the caller's owner. */
    if(e->kind==EX_START||!task) {
        result.on_success=nested->on_success;
        if(nested->on_failure||nested->interruptions) {
            ReaderFailure *effects=om_alloc(sizeof(*effects));
            result.failure=effects;
            effects->any=nested->on_failure;
            if(task) {
                effects->failed=nested->on_failure;
                effects->stopped=nested->interruptions;
                effects->any=failure->seen?reader_merge_states(effects->failed,effects->stopped):effects->stopped;
            }
        }
    }
    if(success->seen) reader_store_field(result.record,NULL,V_OK,success->value);
    if(failure->seen||task) {
        ReaderFact v=failure->value;
        if(task) {
            ReaderRecord *reason=reader_record();
            if(failure->seen) reader_store_field(reason,NULL,V_EXEC_FAILED,v);
            v=(ReaderFact){.record=reason,.reason=result.failure};
            if(!failure->seen) v.known=V_STOPPED;
        }
        reader_store_field(result.record,NULL,V_ERR,v);
    }
    if(!success->seen&&(failure->seen||task)) result.known=V_ERR;
    if(!task) {
        if(success->seen&&!failure->seen) result.known=V_OK;
        return result;
    }
    /* A start, a wait, and a body's result are independent decisions.
       The task retains a wait-shaped payload for every alias of its ticket. */
    ReaderFact started=reader_wrap(r,e->type,V_OK,result);
    ReaderWindow *window=nested->window;
    if(e->kind==EX_START) window->moves=nested->interruptions;
    if(window->moves||window->uses||window->grants) {
        window->start=started.record;
        window->ticket=result.record;
        window->order=++r->serial;
        f->open=reader_link(window,f->open,0);
    }
    started.known=V_INVALID;
    return started;
}

static ReaderFact reader_invoke(ReaderReview *r,ReaderFrame *f,Node *n,Expr *e) {
    ReaderCall first,*top=&first;
    ReaderFact result={0};
    int level=r->level+1;
    if(!reader_enter(top,r,f,n,e,level,&result)) return result;
    ReaderCall **spare=&r->work->spare;
    for(;;) {
        ReaderReview *at=&top->review;
        ReaderFrame *frame=top->frame;
        Node *body=body_start(at->fn);
        if(!reader_delegate(at,body)) {
            reader_body(at,frame,body);
            break;
        }
        if(!reader_step(frame)||!reader_step(frame)) break; /* return statement and call expression */
        ReaderCall *next=*spare;
        if(next) *spare=next->previous; else next=om_alloc(sizeof(*next));
        if(!reader_enter(next,at,frame,body,body->expr,level,&result)) {
            next->previous=*spare; *spare=next;
            if(reader_step(frame)) reader_return(at,frame,result,0);
            break;
        }
        next->previous=top; top=next;
    }
    while(top!=&first) {
        ReaderCall *up=top->previous;
        result=reader_finish(&top->review,up->frame,top->review.via_call);
        top->previous=*spare; *spare=top;
        top=up;
        if(reader_step(top->frame)) reader_return(&top->review,top->frame,result,0);
    }
    return reader_finish(&first.review,f,e);
}
