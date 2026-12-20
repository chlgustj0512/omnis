/* Source-level may-effects after name and type resolution. The graph owns its
   diagnostic strings so an old snapshot survives disposal of the checked AST. */
typedef enum { FX_CURRENT,FX_CHILD,FX_SCOPE,FX_CLEANUP,FX_CONTEXTS } EffectContext;
static const char *const effect_contexts[]={"current","child","scope","cleanup"};
static const char *const effect_invocations[]={"call","task.start","task.scope","task.cleanup"};
typedef enum { FX_OPEN,FX_READ,FX_RECEIVE,FX_MOVE,FX_START,FX_GROUP,FX_REGISTER,FX_WAIT,FX_CANCEL,FX_ISSUES,
               FX_CH_OPEN,FX_CH_ARM,FX_CH_SEND,FX_CH_RECEIVE,FX_CH_CLOSE,FX_CH_RECOVER,FX_READ_CHUNK,FX_COUNT } Effect;
static const char *const effect_names[]={"file.open_read","file.byte_at","file.receive_here","file.move_read",
    "task.start","task.scope","task.cleanup","task.wait","task.cancel","task.issues",
    "channel.open","channel.arm","channel.send","channel.receive","channel.close","channel.recover","file.read_chunk"};

typedef struct EffectEdge EffectEdge;
struct EffectEdge {
    int from,to; /* -1 is a direct primitive */
    EffectContext invocation;
    const char *site;
    size_t start,end;
    EffectEdge *next_in;
};
typedef struct { EffectEdge *step; EffectContext inner; } EffectWitness;
typedef struct {
    const char *location,*package;
    EffectEdge *incoming;
    EffectWitness reaches[FX_COUNT][FX_CONTEXTS];
} EffectFunction;
typedef struct { int function,count; } EffectSite;
typedef struct {
    EffectSite *sites;
    int selected_op;
    EffectFunction *fn;
    const char **locations;
    EffectEdge **boundary;
    int boundary_count,boundary_capacity;
} EffectGraph;

static const char *effect_location(EffectGraph *g,Node *n) {
    const char **slot=&g->locations[n->document_index];
    if(!*slot) { Buffer b={0}; write_location(&b,n,1); *slot=b.data; }
    return *slot;
}
static int expression_effect(Expr *e) {
    switch(e->kind) {
        case EX_CHANNEL: {
            static const int operations[]={FX_CH_OPEN,FX_CH_OPEN,-1,FX_CH_ARM,FX_CH_SEND,FX_CH_RECEIVE,FX_CH_CLOSE,FX_CH_RECOVER,-1};
            return operations[e->slot];
        }
        case EX_FILE_OPEN:return FX_OPEN;
        case EX_FILE_BYTE:return FX_READ;
        case EX_FILE_CHUNK:return FX_READ_CHUNK;
        case EX_FILE_RECEIVE:return FX_RECEIVE;
        case EX_FILE_MOVE:return FX_MOVE;
        case EX_START:return FX_START;
        case EX_SCOPE:return FX_GROUP;
        case EX_CLEANUP:return FX_REGISTER;
        case EX_WAIT:return FX_WAIT;
        case EX_CANCEL:return FX_CANCEL;
        case EX_ISSUES:return types[e->left->type].family==F_TASK?FX_ISSUES:-1;
        default:return -1;
    }
}
static void effect_expression(EffectGraph *g,int owner,Node *n,Expr *e) {
    if(!e) return;
    int op=expression_effect(e);
    if(g->sites && op==g->selected_op) {
        EffectSite *row=&g->sites[n->document_index];
        row->function=owner; ++row->count;
    }
    if(op>=0&&!g->fn[owner].reaches[op][FX_CURRENT].step) {
        EffectEdge *end=om_alloc(sizeof(*end));
        *end=(EffectEdge){.from=owner,.to=-1,.site=effect_location(g,n)};
        g->fn[owner].reaches[op][FX_CURRENT].step=end;
    }
    EffectContext mode=FX_CURRENT;
    if(e->kind==EX_START) mode=FX_CHILD;
    else if(e->kind==EX_SCOPE) mode=FX_SCOPE;
    else if(e->kind==EX_CLEANUP) mode=FX_CLEANUP;
    if(e->kind==EX_CALL||mode!=FX_CURRENT) {
        /* start/scope/cleanup wrap a checked function call. Its arguments
           and optional budget are evaluated by the caller. Only its body
           crosses the execution boundary. */
        Expr *call=mode==FX_CURRENT?e:e->left;
        int to=call->fn;
        EffectEdge *edge=om_alloc(sizeof(*edge));
        *edge=(EffectEdge){.from=owner,.to=to,.invocation=mode,.site=effect_location(g,n),
                           .start=call->ref.start,.end=call->ref.end,.next_in=g->fn[to].incoming};
        g->fn[to].incoming=edge;
        if(!functions[owner].node->unit&&functions[to].node->unit) {
            if(g->boundary_count==g->boundary_capacity)
                g->boundary=core_grow(g->boundary,g->boundary_count,&g->boundary_capacity,sizeof(*g->boundary));
            g->boundary[g->boundary_count++]=edge;
        }
        for(int j=0;j<call->argc;++j) effect_expression(g,owner,n,call->arguments[j].value);
        effect_expression(g,owner,n,e->right);
        return;
    }
    effect_expression(g,owner,n,e->left); effect_expression(g,owner,n,e->right);
    for(int j=0;j<e->argc;++j) effect_expression(g,owner,n,e->arguments[j].value);
    for(Expr *v=e->elements;v;v=v->next_element) effect_expression(g,owner,n,v);
}
static void effect_body(EffectGraph *g,int owner,Node *list) {
    for(Node *n=list;n;n=n->next) {
        effect_expression(g,owner,n,n->expr);
        if(n->child) effect_body(g,owner,n->child);
    }
}
static int boundary_order(const void *a,const void *b) {
    const EffectEdge *x=*(EffectEdge *const *)a,*y=*(EffectEdge *const *)b;
#ifdef OMNIS_APP_INPUTS
    /* All consumer functions precede the libraries. Their ordinals are
       stable across two links of the same immutable application. */
    if(multiple_app_files && x->from!=y->from) return x->from<y->from?-1:1;
#endif
    if(x->start!=y->start) return x->start<y->start?-1:1;
    return (x->end>y->end)-(x->end<y->end);
}
static EffectGraph gather_effects(int selected) {
    EffectGraph g={.fn=om_alloc((size_t)function_count*sizeof(*g.fn)),
                   .locations=om_alloc((size_t)node_count*sizeof(*g.locations))};
    if(selected>=0) {
        g.sites=om_alloc((size_t)node_count*sizeof(*g.sites));
        g.selected_op=selected;
    }
    for(int f=0;f<function_count;++f) {
        Node *fn=functions[f].node;
        g.fn[f].location=effect_location(&g,fn);
        /* ImportLock outlives this snapshot. Consumer headers belong to
           the parser arena and are identified in the outer receipt. */
        if(fn->unit) g.fn[f].package=active_lock->libs[fn->unit].id;
        effect_body(&g,f,body_start(&functions[f]));
    }
    if(g.boundary_count) qsort(g.boundary,g.boundary_count,sizeof(*g.boundary),boundary_order);
    int *queue=om_alloc((size_t)function_count*FX_CONTEXTS*sizeof(*queue));
    for(int op=0;op<FX_COUNT;++op) {
        int count=0;
        for(int f=0;f<function_count;++f)
            if(g.fn[f].reaches[op][FX_CURRENT].step) queue[count++]=f*FX_CONTEXTS;
        for(int head=0;head<count;++head) {
            int callee=queue[head]/FX_CONTEXTS;
            EffectContext inner=(EffectContext)(queue[head]%FX_CONTEXTS);
            for(EffectEdge *edge=g.fn[callee].incoming;edge;edge=edge->next_in) {
                EffectContext outer=inner==FX_CURRENT?edge->invocation:inner;
                EffectWitness *w=&g.fn[edge->from].reaches[op][outer];
                if(w->step) continue;
                *w=(EffectWitness){edge,inner}; queue[count++]=edge->from*FX_CONTEXTS+outer;
            }
        }
    }
    return g;
}
static EffectGraph effect_graph(void) { return gather_effects(-1); }
typedef struct { int summary,filtered,operation,sites; EffectContext context; } EffectView;
static EffectView effect_view(int count,char **args) {
    EffectView view={0};
    if(!count) return view;
    if(count==1&&equal(args[0],"--summary")) { view.summary=1; return view; }
    if(count==3&&(equal(args[0],"--route")||equal(args[0],"--sites"))) {
        view.sites=equal(args[0],"--sites");
        for(int op=0;op<FX_COUNT;++op) if(equal(args[1],effect_names[op]))
            for(int c=0;c<FX_CONTEXTS;++c) if(equal(args[2],effect_contexts[c])) {
                view.filtered=1; view.operation=op; view.context=(EffectContext)c; return view;
            }
    }
    om_fail("E_VIEW","--summary 또는 --route/--sites <연산 이름> <current|child|scope|cleanup> 중 하나를 지정하세요.");
    return view;
}
static void write_effect_pair(Buffer *out,int op,EffectContext ctx) {
    append(out,"{\"operation\":"); json_string(out,effect_names[op]);
    append(out,",\"context\":"); json_string(out,effect_contexts[ctx]);
}
static void write_effect(Buffer *out,EffectGraph *g,int f,int op,EffectContext ctx) {
    write_effect_pair(out,op,ctx);
    append(out,",\"route\":[");
    for(;;) {
        EffectFunction *fn=&g->fn[f]; EffectWitness w=fn->reaches[op][ctx]; EffectEdge *e=w.step;
        append(out,"{\"function\":"); append(out,fn->location);
        if(fn->package) { append(out,",\"packageId\":"); json_string(out,fn->package); }
        append(out,",\"statement\":"); append(out,e->site);
        append(out,",\"action\":"); json_string(out,e->to<0?effect_names[op]:effect_invocations[e->invocation]);
        append(out,"}");
        if(e->to<0) break;
        f=e->to; ctx=w.inner; append(out,",");
    }
    append(out,"]}");
}
#include "effect_sites.inc"
static int write_effect_query(Buffer *out,Node *selected,EffectView view) {
    if(!selected) om_fail("E_ID","지정한 구조번호 또는 고정 번호가 없습니다.");
    if(selected->kind!=K_FUNCTION) om_fail("E_VIEW","실행 효과를 조회할 함수의 구조번호 또는 고정 번호를 지정하세요.");
    int f=0; while(f<function_count&&functions[f].node!=selected) ++f;
    if(f==function_count) om_fail("E_INTERNAL","검사한 함수가 없습니다.");
    EffectGraph g=gather_effects(view.sites?view.operation:-1);
    if(view.sites) return effect_sites(out,&g,f,view);
    append(out,"\"selected\":"); append(out,g.fn[f].location);
    if(view.summary) append(out,",\"view\":\"summary\"");
    if(view.filtered) {
        append(out,",\"filter\":"); write_effect_pair(out,view.operation,view.context); append(out,"}");
    }
    append(out,",\"effects\":[");
    int count=0;
    for(int op=0;op<FX_COUNT;++op) for(int c=0;c<FX_CONTEXTS;++c) if(g.fn[f].reaches[op][c].step) {
        if(view.filtered&&(op!=view.operation||(EffectContext)c!=view.context)) continue;
        if(count++) append(out,",");
        if(view.summary) { write_effect_pair(out,op,(EffectContext)c); append(out,"}"); }
        else write_effect(out,&g,f,op,(EffectContext)c);
    }
    append(out,"]}");
    if(puts(out->data)==EOF||fflush(stdout)) om_fail("E_IO","실행 효과를 출력할 수 없습니다.");
    return 0;
}
static Buffer checked_query_header(const char *path) {
    int packed=0; char *src=load_checked(path,&packed); tool_document_location(path);
    Buffer out={0}; append(&out,"{");
    if(packed) {
        append(&out,"\"packageId\":"); json_string(&out,package_id);
        append(&out,",\"revision\":"); json_string(&out,loaded_revision);
    } else { append(&out,"\"sourceTextSha256\":"); json_string(&out,revision_hash(src,strlen(src))); }
    append(&out,",");
    return out;
}
static int document_effects(const char *path,const char *selector,EffectView view) {
    Buffer out=checked_query_header(path);
    return write_effect_query(&out,selected_declaration(selector),view);
}

static void effect_delta(Buffer *out,EffectGraph *side,EffectEdge *call,EffectGraph *other,EffectEdge *opposite) {
    append(out,"["); int count=0;
    if(call) for(int op=0;op<FX_COUNT;++op) for(int c=0;c<FX_CONTEXTS;++c) {
        if(!side->fn[call->to].reaches[op][c].step) continue;
        if(opposite&&other->fn[opposite->to].reaches[op][c].step) continue;
        if(count++) append(out,",");
        write_effect(out,side,call->to,op,(EffectContext)c);
    }
    append(out,"]");
}
static int effects_differ(EffectGraph *old,EffectEdge *a,EffectGraph *next,EffectEdge *b) {
    for(int op=0;op<FX_COUNT;++op) for(int c=0;c<FX_CONTEXTS;++c) {
        int left=a&&old->fn[a->to].reaches[op][c].step;
        int right=b&&next->fn[b->to].reaches[op][c].step;
        if(left!=right) return 1;
    }
    return 0;
}
typedef struct { EffectEdge *before,*after; } EffectChangeSite;
static int change_group(const EffectChangeSite *a,const EffectChangeSite *b) {
    int left=a->before?a->before->to:-1,right=b->before?b->before->to:-1;
    if(left!=right) return left<right?-1:1;
    left=a->after?a->after->to:-1; right=b->after?b->after->to:-1;
    return (left>right)-(left<right);
}
static int change_site_order(const void *left,const void *right) {
    const EffectChangeSite *a=left,*b=right;
    int group=change_group(a,b);
    if(group) return group;
    EffectEdge *x=a->after?a->after:a->before,*y=b->after?b->after:b->before;
    return boundary_order(&x,&y);
}
static void write_effect_changes(Buffer *out,EffectGraph *old,EffectGraph *next) {
    int i=0,j=0,count=0,capacity=0;
    EffectChangeSite *changed=NULL;
    while(i<old->boundary_count||j<next->boundary_count) {
        EffectEdge *a=i<old->boundary_count?old->boundary[i]:NULL;
        EffectEdge *b=j<next->boundary_count?next->boundary[j]:NULL;
        int order=!a?1:!b?-1:boundary_order(&a,&b);
        if(order<=0) ++i; else a=NULL;
        if(order>=0) ++j; else b=NULL;
        if(!effects_differ(old,a,next,b)) continue;
        if(count==capacity) changed=core_grow(changed,count,&capacity,sizeof(*changed));
        changed[count++]=(EffectChangeSite){a,b};
    }
    if(count) qsort(changed,count,sizeof(*changed),change_site_order);
    for(int start=0;start<count;) {
        EffectEdge *a=changed[start].before,*b=changed[start].after;
        if(start) append(out,",");
        append(out,"{\"sites\":[");
        int end=start;
        do {
            EffectChangeSite item=changed[end];
            EffectEdge *at=item.after?item.after:item.before; EffectGraph *side=item.after?next:old;
            if(end>start) append(out,",");
            char pos[96]; snprintf(pos,sizeof(pos),"{\"startByte\":%zu,\"endByte\":%zu",at->start,at->end);
            append(out,pos); append(out,",\"caller\":"); append(out,side->fn[at->from].location);
            append(out,",\"statement\":"); append(out,at->site);
            append(out,",\"invocation\":"); json_string(out,effect_invocations[at->invocation]); append(out,"}");
            ++end;
        } while(end<count&&!change_group(&changed[start],&changed[end]));
        append(out,"],\"added\":"); effect_delta(out,next,b,old,a);
        append(out,",\"removed\":"); effect_delta(out,old,a,next,b);
        append(out,"}");
        start=end;
    }
}
