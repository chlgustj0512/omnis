/* A shortest witness for a may-effect cannot enumerate the other source
   sites. Walk the existing call edges forward, once per (callee, context).
   Arguments to start/scope/cleanup were visited under the caller. */
typedef struct EffectNext EffectNext;
struct EffectNext { int to; EffectContext action; EffectNext *next; };

static void integer_text(Buffer *out,int n) {
    char number[24]; snprintf(number,sizeof(number),"%d",n); append(out,number);
}
static int effect_sites(Buffer *out,EffectGraph *g,int root,EffectView view) {
    EffectNext **heads=om_alloc((size_t)function_count*sizeof(*heads));
    for(int f=0;f<function_count;++f) for(EffectEdge *e=g->fn[f].incoming;e;e=e->next_in) {
        EffectNext *next=om_alloc(sizeof(*next));
        *next=(EffectNext){f,e->invocation,heads[e->from]};
        heads[e->from]=next;
    }
    int transition[FX_CONTEXTS][FX_CONTEXTS];
    for(int context=0;context<FX_CONTEXTS;++context) for(int op=0;op<FX_CONTEXTS;++op) {
        int next=op==FX_CURRENT?context:op;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        int checked=om_effect_context(effect_contexts[context],effect_invocations[op]);
        if(checked!=next) om_fail("E_BIND_PROFILE","호출한 함수의 실행 맥락이 기준 규칙과 다릅니다.");
        next=checked;
#endif
        transition[context][op]=next;
    }
    int *queue=om_alloc((size_t)function_count*FX_CONTEXTS*sizeof(*queue));
    unsigned char *seen=om_alloc((size_t)function_count*FX_CONTEXTS);
    int size=1;
    queue[0]=root*FX_CONTEXTS+FX_CURRENT; seen[queue[0]]=1;
    for(int i=0;i<size;++i) {
        int from=queue[i]/FX_CONTEXTS,context=queue[i]%FX_CONTEXTS;
        for(EffectNext *e=heads[from];e;e=e->next) {
            int key=e->to*FX_CONTEXTS+transition[context][e->action];
            if(!seen[key]) { seen[key]=1; queue[size++]=key; }
        }
    }
    int count=0,total=0;
    append(out,"\"selected\":"); append(out,g->fn[root].location);
    append(out,",\"view\":\"sites\",\"analysis\":\"possible\",\"filter\":");
    write_effect_pair(out,view.operation,view.context); append(out,"},\"sites\":[");
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i]; EffectSite *row=&g->sites[n->document_index];
        if(!row->count||!seen[row->function*FX_CONTEXTS+view.context]) continue;
        EffectFunction *origin=&g->fn[row->function];
        if(count++) append(out,",");
        append(out,"{\"function\":"); append(out,origin->location);
        if(origin->package) { append(out,",\"packageId\":"); json_string(out,origin->package); }
        append(out,",\"statement\":"); append(out,effect_location(g,n));
        append(out,",\"occurrences\":"); integer_text(out,row->count); append(out,"}");
        total+=row->count;
    }
    if((count!=0)!=(g->fn[root].reaches[view.operation][view.context].step!=NULL))
        om_fail("E_INTERNAL","효과가 있는 문장과 대표 경로가 일치하지 않습니다.");
    append(out,"],\"statements\":"); integer_text(out,count);
    append(out,",\"occurrences\":"); integer_text(out,total); append(out,"}");
    if(puts(out->data)==EOF||fflush(stdout)) om_fail("E_IO","실행 효과를 출력할 수 없습니다.");
    return 0;
}
