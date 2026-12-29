static Argument *next_argument(Expr *e) {
    if(e->argc==e->capacity) {
        int capacity=e->capacity?e->capacity*2:2;
        Argument *args=om_alloc((size_t)capacity*sizeof(*args));
        if(e->argc) memcpy(args,e->arguments,(size_t)e->argc*sizeof(*args));
        e->arguments=args; e->capacity=capacity;
    }
    return &e->arguments[e->argc++];
}
#ifdef OM_LINKED_VALUE
typedef struct ValueSpan ValueSpan;
struct ValueSpan { Expr *arg; size_t start,end; ValueSpan *next; };
/* Only keep spans owned by the selected consumer. Library parses have
   their own, shorter allocation lifetimes. */
static const char *value_span_source;
static ValueSpan *value_spans;
#endif
static void read_arguments(Parser *p,Expr *e,int depth) {
    do {
        Argument *arg=next_argument(e);
        arg->site.start=arg->site.end=peek(p)->start;
        if(peek(p)->kind==T_NAME||peek(p)->kind==T_QUOTED) {
            int colon=p->pos+1;
            if(colon+1<p->n && punctuation(&p->t[colon],"@") && p->t[colon+1].kind==T_STRING) colon+=2;
            if(colon<p->n && punctuation(&p->t[colon],":")) {
                Token name=p->t[p->pos++]; arg->name=name.s;
                arg->site=reference(p,name); expect(p,":");
            }
        }
#ifdef OM_LINKED_VALUE
        int first=p->pos;
#endif
        arg->value=expression(p,1,depth+1);
#ifdef OM_LINKED_VALUE
        if(value_span_source && task_run->site.file==value_span_source) {
            ValueSpan *span=om_alloc(sizeof(*span));
            *span=(ValueSpan){arg->value,p->t[first].start,p->t[p->pos-1].end,value_spans};
            value_spans=span;
        }
#endif
    } while(take(p,","));
    expect(p,")");
}
static int take_record_copy(Parser *p) {
    if(peek(p)->kind!=T_NAME||!equal(canonical(peek(p)->s),"record")) return 0;
    Parser probe=*p; word(&probe);
    if(!take(&probe,".")||peek(&probe)->kind!=T_NAME) return 0;
    int operation=probe.pos;
    if(!equal(word(&probe),"copy")) return 0;
    if(!punctuation(peek(&probe),"(")) probe.pos=operation+1;
    if(!take(&probe,"(")) return 0;
    p->t[p->pos].word_size=(unsigned char)(operation-1-p->pos);
    p->t[operation].word_size=(unsigned char)(probe.pos-1-operation);
    *p=probe; return 1;
}
static void list_elements(Parser *p,Expr *e,const char *closing,int depth) {
    e->kind=EX_LIST;
    if(take(p,closing)) return;
    Expr **next=&e->elements;
    do {
        *next=expression(p,1,depth+1); ++e->length; next=&(*next)->next_element;
    } while(take(p,","));
    expect(p,closing);
}
