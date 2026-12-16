/* Context-sensitive reader checks. Task outputs retain the creation scope
   of each reader, not the scope of the function that forwards its value. */
static ReaderFact reader_expr(ReaderReview *,ReaderFrame *,Node *,Expr *);
static void reader_body(ReaderReview *,ReaderFrame *,Node *);

static ReaderFact reader_grant(ReaderReview *r,Node *n,Expr *e,ReaderZone *owner) {
    ReaderFact fresh=reader_identify(r,types[e->type].first,(ReaderFact){0});
    if(owner) {
        fresh.owners=reader_proof(r,n,e);
        fresh.owners->moves[0].owner=owner;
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

/* An error can contain a reader too. In particular, a failed task can
   publish that reader through execution_failed, never through stopped. */
static void reader_return(ReaderReview *r,ReaderFrame *f,ReaderFact result,int propagation) {
    if(!r->parent) return;
    TypeInfo type=types[r->fn->result];
    if(type.family!=F_RESULT) {
        if(!propagation) reader_collect(r,f,0,result);
        return;
    }
    if(result.known!=V_OK)
        reader_collect(r,f,1,reader_lookup(r,result.record,NULL,V_ERR,type.second));
    if(!propagation&&result.known!=V_ERR) {
        reader_success(f,result);
        ReaderState *changes=reader_changes(r->entry,f->context.base);
        r->on_success=r->returned[0].seen?reader_merge_states(r->on_success,changes):changes;
        reader_collect(r,f,0,reader_lookup(r,result.record,NULL,V_OK,type.first));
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
static int reader_expand(ReaderReview *r,Function *fn) {
    int *cost=&r->cost[fn-functions];
    if(!*cost) *cost=1+fn->slots+reader_statements(body_start(fn));
    if(r->depth>=12||r->remaining<*cost) return 0;
    for(ReaderReview *p=r;p;p=p->parent) if(p->fn==fn) return 0;
    r->remaining-=*cost;
    return 1;
}

/* A negative or too-large literal is a start refusal in task_start.
   Even a one-step budget can only execute the first statement tick
   (lower_body), never publish a return. Other budgets stay unknown. */
static int reader_task_budget(Expr *e) {
    int negative=0;
    while(e) {
        if(e->kind==EX_REF&&e->ref.declaration->kind==K_CONST) e=e->ref.declaration->expr;
        else if(e->kind==EX_UNARY&&(equal(e->name,"-")||equal(e->name,"+"))) {
            negative^=equal(e->name,"-"); e=e->left;
        } else break;
    }
    if(!e||e->kind!=EX_VALUE) return 1;
    unsigned budget;
    Number value=negative?num_neg(e->value.number):e->value.number;
    if(!num_bounded_unsigned(value,UINT_MAX,&budget)) return -1;
    return budget>1;
}

static ReaderFact reader_invoke(ReaderReview *r,ReaderFrame *f,Node *n,Expr *e) {
    int task=e->kind!=EX_CALL;
    Expr *call=task?e->left:e;
    Function *fn=&functions[call->fn];
    int budget=task?reader_task_budget(e->right):1;
    int relevant=budget>0&&reader_relevant(fn);
    int expand=relevant&&reader_expand(r,fn);
    if(relevant&&!expand) ++r->skipped;
    ReaderReview nested={.fn=fn,.parent=r,.via=n,.zone=r->zone,.depth=r->depth+1,
                         .branch=r->parent?r->branch:e,.focused=r->focused,.cost=r->cost};
    ReaderFrame *frame=expand?reader_frame(&nested,NULL):NULL;
    /* Arguments run once, in caller order, even for a refused start. */
    for(int i=0;i<call->argc;++i) {
        Argument *arg=&call->arguments[i];
        ReaderFact v=reader_expr(r,f,n,arg->value);
        if(expand) frame->slots[fn->inputs[arg->slot]->slot]=v;
    }
    if(task) reader_expr(r,f,n,e->right);
    if(!f->live) return (ReaderFact){0};
    if(budget<0) return (ReaderFact){.known=V_ERR};
    if(!budget&&e->kind!=EX_CLEANUP) {
        ReaderFact stopped={.known=V_ERR,.record=reader_record()};
        reader_store_field(stopped.record,NULL,V_ERR,(ReaderFact){.known=V_STOPPED});
        ReaderFact start=reader_wrap(r,e->type,V_OK,stopped);
        start.known=V_INVALID;
        return start;
    }
    if(!expand) return reader_identify(r,e->type,(ReaderFact){0});
    if(e->kind==EX_SCOPE||e->kind==EX_CLEANUP) {
        nested.zone=om_alloc(sizeof(ReaderZone));
        *nested.zone=(ReaderZone){r->zone,n,e,r->branch};
    }
    /* Give the child a snapshot. Changes to its frame cannot invalidate
       a parent's reader on a failed start, cancelled wait or rejected move. */
    frame->context=f->context; nested.entry=f->context.base;
    nested.summaries=r->summaries; nested.remaining=r->remaining;
    nested.serial=r->serial; nested.out=r->out; nested.conditional=r->conditional;
    nested.findings=r->findings; nested.candidates=r->candidates;
    reader_body(&nested,frame,body_start(fn));
    r->remaining=nested.remaining; r->serial=nested.serial;
    r->conditional=nested.conditional; r->skipped+=nested.skipped;
    r->findings=nested.findings; r->candidates=nested.candidates;

    ReaderOutput *success=&nested.returned[0],*failure=&nested.returned[1];
    if(e->kind==EX_CLEANUP) return (ReaderFact){0};
    if(types[fn->result].family!=F_RESULT) return success->value;
    ReaderFact result={.record=reader_record()};
    /* A distinct scope cannot move a borrowed grant out of its parent.
       Ordinary members and synchronous calls share the caller's owner. */
    if(e->kind==EX_START||!task) result.on_success=nested.on_success;
    if(success->seen) reader_store_field(result.record,NULL,V_OK,success->value);
    if(failure->seen) {
        ReaderFact v=failure->value;
        if(task) {
            ReaderRecord *reason=reader_record();
            reader_store_field(reason,NULL,V_EXEC_FAILED,v);
            v=(ReaderFact){.record=reason};
        }
        reader_store_field(result.record,NULL,V_ERR,v);
    }
    if(!success->seen&&failure->seen) result.known=V_ERR;
    if(!task) {
        if(success->seen&&!failure->seen) result.known=V_OK;
        return result;
    }
    /* A start, a wait, and a body's result are independent decisions.
       The task retains a wait-shaped payload for every alias of its ticket. */
    ReaderFact started=reader_wrap(r,e->type,V_OK,result);
    started.known=V_INVALID;
    return started;
}
