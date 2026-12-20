/* Mark only the destinations affected by an argument-dependent iteration
   count. For an unknown count forget writes, preserving immutable copies. */
static void reader_loop_writes(ReaderFrame *f,Node *list,int resolved) {
    for(Node *n=list;n;n=n->next) {
        if(n->kind==K_SET) {
            if(resolved) f->slots[n->slot].indexed=1;
            else f->slots[n->slot]=(ReaderFact){0};
        }
        reader_loop_writes(f,n->child,resolved);
    }
}
/* Only a normal path through a nonempty loop proves the effects of
   its first iteration. Even a named jump in a nested loop may bypass
   a wait, so keep the zero-iteration alternative in that case. */
static int reader_loop_jump(Node *list) {
    for(Node *n=list;n;n=n->next)
        if(n->kind==K_BREAK||n->kind==K_CONTINUE||reader_loop_jump(n->child)) return 1;
    return 0;
}
static int reader_iterations(Node *n,ReaderFact items,unsigned *count) {
    if(n->mode==LOOP_EACH&&items.record&&items.record->extent) {
        *count=items.record->extent-1;
        return 1;
    }
    *count=0;
    if(n->mode==LOOP_TIMES) {
        if(n->expr->kind==EX_VALUE&&n->expr->value.number.sign<=0) return 1;
        return reader_offset(items.bound,0,count)>0;
    }
    return n->mode==LOOP_WHILE&&n->expr->kind==EX_VALUE&&n->expr->value.boolean==LOGIC_FALSE;
}
/* The effect of a block of plain copies is a map from destination slots
   to original slots, or to sequence elements counted back from the end of
   that block (slot == -1). Squaring composes two equal-length blocks. */
typedef struct { int slot; unsigned back; } ReaderSource;
static int reader_copy_loop(ReaderReview *r,ReaderFrame *f,Node *n,ReaderFact items,unsigned count) {
    unsigned copies=0;
    for(Node *s=n->child;s;s=s->next) {
        if((s->kind!=K_CONST&&s->kind!=K_VAR&&s->kind!=K_SET)||s->expr->kind!=EX_REF) return 0;
        ++copies;
    }
    if(!copies) return 1;
    /* Identify any previously unknown operands on the first visit. */
    int each=n->mode==LOOP_EACH;
    Type type=each?types[n->expr->type].first:0;
    if(each) f->slots[n->slot]=reader_lookup(r,items.record,NULL,0,type);
    reader_body(r,f,n->child);
    if(!f->live) return 1;
    if(f->fuel!=UINT_MAX) {
        /* Statement, expression, load, store. Only count mandatory work. */
        if(count-1>f->fuel/4/copies) { f->live=0; return 1; }
        f->fuel-=4*copies*(count-1);
    }
    int size=r->fn->slots;
    ReaderSource *map=om_alloc(2*(size_t)size*sizeof(*map)),*next=map+size;
    for(int i=0;i<size;++i) map[i]=(ReaderSource){i,0};
    if(each) map[n->slot]=(ReaderSource){-1,0};
    for(Node *s=n->child;s;s=s->next) map[s->slot]=map[s->expr->slot];
    ReaderFrame *saved=reader_frame(r,NULL);
    unsigned used=1,span=1;
    for(unsigned left=count-1;left;left>>=1) {
        if(left&1) {
            used+=span;
            memcpy(saved->slots,f->slots,(size_t)size*sizeof(ReaderFact));
            for(int i=0;i<size;++i) {
                ReaderSource src=map[i];
                f->slots[i]=src.slot>=0?saved->slots[src.slot]:
                    reader_lookup(r,items.record,NULL,used-1-src.back,type);
            }
        }
        if(left==1) break;
        for(int i=0;i<size;++i) {
            next[i]=map[i];
            if(map[i].slot<0) continue; /* element from the second block */
            next[i]=map[map[i].slot];
            if(next[i].slot<0) next[i].back+=span; /* from the first */
        }
        ReaderSource *swap=map; map=next; next=swap;
        span*=2;
    }
    reader_recycle(r,saved);
    return 1;
}

/* Only extra visits consume this analysis budget. Charge all of them
   before starting the loop. Nested loops and calls share one allowance.
   Never substitute the last visited prefix for the actual final state. */
static int reader_replay(ReaderReview *r,ReaderFrame *f,Node *n,ReaderFact items,unsigned count) {
    if(count>1) {
        unsigned charge=1+(unsigned)r->fn->slots+(unsigned)reader_statements(n->child);
        if(count>64||count-1>r->work->loops/charge) {
            if(reader_copy_loop(r,f,n,items,count)) return 1;
            return reader_limit(r,n,NULL,count>64?"loop-visits":"loop-budget");
        }
        r->work->loops-=charge*(count-1);
    }
    ReaderIteration *outer=r->iteration;
    for(unsigned i=0;i<count&&f->live;++i) {
        if(count>1) {
            ReaderIteration *v=om_alloc(sizeof(*v));
            *v=(ReaderIteration){outer,n,i+1};
            r->iteration=v;
        }
        if(n->mode==LOOP_EACH)
            f->slots[n->slot]=reader_lookup(r,items.record,NULL,i,types[n->expr->type].first);
        reader_body(r,f,n->child);
    }
    r->iteration=outer;
    return 1;
}

/* Two counts may select the same final reader even when neither count
   is known alone. Only compose plain copies. No branch may perform a
   handoff, emit diagnostics or evaluate an argument a second time. */
static void reader_choice_frame(ReaderReview *r,ReaderFrame *f,int arm) {
    for(int i=0;i<r->fn->slots;i++) f->slots[i]=reader_choice_value(f->slots[i],f->context,arm);
    f->context=(ReaderContext){.base=f->context.arms[arm]};
}
static int reader_pair_loop(ReaderReview *r,ReaderFrame *f,Node *n,ReaderFact items) {
    unsigned cost=1+(unsigned)r->fn->slots+(unsigned)reader_statements(n->child);
    if(cost>r->work->loops) return reader_limit(r,n,NULL,"loop-budget");
    ReaderFrame *longer=reader_frame(r,f);
    /* The larger count is nonzero. The copy check inspects the entire
       body before changing any slots, including for a zero-count arm. */
    int copies=reader_copy_loop(r,longer,n,items,items.bound.other);
    if(copies) {
        r->work->loops-=cost;
        if(items.bound.value) reader_copy_loop(r,f,n,items,items.bound.value);
        /* Copies commute with selecting a branch. Project only after the
           pure-copy check has succeeded, so a declined plan leaves f intact.
           The smaller count may have come from either branch, including 0. */
        if(reader_choice_join(f->context,items)) {
            int shorter=items.choice->arms[0].bound.value!=items.bound.value;
            reader_choice_frame(r,f,shorter);
            reader_choice_frame(r,longer,!shorter);
        }
        reader_join(r,f,longer);
        if(r->parent&&(items.bound.from_root||items.indexed)) reader_loop_writes(f,n->child,1);
    }
    reader_recycle(r,longer);
    return copies?1:reader_limit(r,n,NULL,"loop-choice");
}

static void reader_loop(ReaderReview *r,ReaderFrame *f,Node *n) {
    ReaderFact items={0};
    if(n->mode!=LOOP_WHILE) items=reader_expr(r,f,n,n->expr);
    if(!f->live) return;
    unsigned count=0;
    int pair=n->mode==LOOP_TIMES&&items.bound.state==RB_PAIR;
    if(pair&&reader_pair_loop(r,f,n,items)) return;
    int known=reader_iterations(n,items,&count);
    int supplied=known&&r->parent&&(items.bound.from_root||items.indexed);
    if(known&&!count) {
        if(supplied) reader_loop_writes(f,n->child,1);
        return;
    }
    int guaranteed=known&&!reader_loop_jump(n->child);
    if(guaranteed) {
        int outer=r->in_bound;
        r->in_bound|=supplied;
        int replayed=reader_replay(r,f,n,items,count);
        r->in_bound=outer;
        if(replayed) {
            if(supplied) reader_loop_writes(f,n->child,1);
            return;
        }
    }
    if(!guaranteed&&!pair) reader_limit(r,n,NULL,known?"loop-control":"loop-bound");
    reader_loop_writes(f,n->child,0);
    if(n->mode==LOOP_WHILE) reader_expr(r,f,n,n->expr);
    ReaderFrame *body=reader_frame(r,f);
    if(n->mode==LOOP_EACH&&known&&count==1)
        body->slots[n->slot]=reader_lookup(r,items.record,NULL,0,types[n->expr->type].first);
    reader_body(r,body,n->child);
    if(guaranteed) {
        /* Revocation and completion cannot be undone on a later
           visit. Do not infer the final contents of mutable slots. */
        f->context=body->context; f->open=body->open;
        f->live=body->live; f->fuel=body->fuel;
    } else if(body->live) {
        ReaderState *change=reader_changes(f->context.base,body->context.base);
        reader_publish(&f->context,reader_merge_states(NULL,change));
        f->open=reader_open_union(f->open,body->open);
    }
    reader_recycle(r,body);
    reader_loop_writes(f,n->child,0);
}
