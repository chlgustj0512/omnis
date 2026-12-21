/* A successful handoff revokes a generation immediately, even before a
   wait. Keep concurrent effects out of the proven-revocation map: a failed
   start or a known return path can later rule the entire effect out. */
struct ReaderAccess {
    unsigned id;
    Function *fn;
    Node *site;
    Expr *expr,*arg,*branch;
    ExprKind op;
    int depth;
    ReaderProof *conflicts;
    ReaderIteration *iteration;
    ReaderAccess *next,*warning;
    Node *via[];
};
struct ReaderWindow {
    unsigned order;
    ReaderRecord *start,*ticket;
    ReaderState *moves;
    ReaderAccess *uses;
    unsigned caller;
    Node *site;
    Expr *call;
    ReaderOpen *pending; /* tasks not yet joined when a cleanup was registered */
    int grants;
};
struct ReaderOpen { ReaderWindow *window; ReaderOpen *next; int waited; };

/* Persistent lists in decreasing launch order. A branch owns only its
   changed prefix. A read can race unless both branches already waited. */
static ReaderOpen *reader_link(ReaderWindow *w,ReaderOpen *tail,int waited) {
    ReaderOpen *p=om_alloc(sizeof(*p));
    *p=(ReaderOpen){w,tail,waited};
    return p;
}
static ReaderOpen *reader_open_union(ReaderOpen *a,ReaderOpen *b) {
    ReaderOpen *head=NULL,**end=&head;
    while(a&&b&&a!=b) {
        if(a->window->order<b->window->order) { ReaderOpen *t=a; a=b; b=t; }
        int waited=a->waited;
        if(a->window==b->window) { waited&=b->waited; b=b->next; }
        *end=reader_link(a->window,NULL,waited);
        end=&(*end)->next; a=a->next;
    }
    *end=a?a:b;
    return head;
}
/* A wait finishes the body's reads. Its handoffs remain possible until
   the result is inspected. Matching the wrong ticket must change nothing. */
static void reader_resolve(ReaderFrame *f,ReaderRecord *key,int waiting,int refused) {
    if(!key) return;
    ReaderOpen *match=f->open;
    while(match&&match->window->ticket!=key&&!(refused&&match->window->start==key))
        match=match->next;
    if(!match||(waiting&&match->waited)) return;
    ReaderOpen *head=NULL,**end=&head;
    for(ReaderOpen *p=f->open;p!=match;p=p->next) {
        *end=reader_link(p->window,NULL,p->waited);
        end=&(*end)->next;
    }
    *end=waiting&&match->window->moves?reader_link(match->window,match->next,1):match->next;
    f->open=head;
}
static ReaderProof *reader_concurrent(ReaderFrame *f,unsigned id,int *concurrent) {
    ReaderFact v={.id=id};
    for(ReaderOpen *p=f->open;p;p=p->next) {
        ReaderFact effect=reader_observe(p->window->moves,(ReaderFact){.id=id});
        if(!effect.possible) continue;
        /* A stored wait result can still be ambiguous, but the task
           itself can no longer overlap the read. */
        if(!p->waited) *concurrent=1;
        v.possible=v.possible?reader_union(v.possible,effect.possible):effect.possible;
    }
    return v.possible;
}

/* A previously launched reader may still be running when the parent or
   another member moves the grant. Save stable source nodes, never a stack
   frame. Defer these diagnostics so multiple moves share one use site. */
static void reader_remember(ReaderReview *r,unsigned id,Node *site,Expr *expr,Expr *arg,ExprKind op) {
    if(!id||!r->window) return;
    ReaderAccess *u=om_alloc(sizeof(*u)+(size_t)r->depth*sizeof(Node *));
    u->id=id; u->fn=r->fn; u->site=site; u->expr=expr; u->arg=arg; u->op=op;
    u->iteration=r->iteration;
    u->depth=r->depth; u->branch=r->branch;
    for(ReaderReview *p=r;p->parent;p=p->parent) u->via[p->depth-1]=p->via;
    u->next=r->window->uses; r->window->uses=u;
}
static void reader_other_uses(ReaderReview *r,ReaderFrame *f,unsigned id,ReaderProof *move) {
    ReaderReview *root=r;
    while(root->parent) root=root->parent;
    for(ReaderOpen *p=f->open;p;p=p->next) {
        if(p->waited) continue;
        for(ReaderAccess *u=p->window->uses;u;u=u->next) {
            if(u->id!=id) continue;
            if(r->parent&&u->branch==r->branch&&!r->focused) continue;
            if(!u->conflicts) {
                u->warning=root->warnings; root->warnings=u;
                u->conflicts=move;
            } else u->conflicts=reader_union(u->conflicts,move);
        }
    }
}
