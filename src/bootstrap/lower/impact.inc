/* Document indices are unit-local, not array positions after sorting. Only
   checked ONS identities leave this process. No traversal trusts a label. */
typedef struct {
    Node **by_index;
    UserEdge **incoming;
    int *offsets,*edges;
} ImpactGraph;
typedef struct {
    OmImpactStep *rows;
    int *rank;
    Selection uses,affected;
    int roots;
} ImpactTrace;

static void require_impact(int valid) {
    if(!valid) om_fail("E_IMPACT_PROFILE","영향 경로와 검사된 문장의 참조 관계가 일치하지 않습니다.");
}
static Node *impact_target(const char *id) {
    Node *n=selected_declaration(id);
    if(!n || !n->id || !equal(n->id,id)) om_fail("E_ID","이 판본에 있는 고정 ID를 지정하세요.");
    return n;
}
static ImpactGraph impact_graph(void) {
    ImpactGraph g={.by_index=om_alloc(sizeof(Node *)*(size_t)node_count),.incoming=incoming_references(),
                   .offsets=om_alloc(sizeof(int)*(size_t)(node_count+1))};
    for(int i=0;i<node_count;++i) g.by_index[nodes[i]->document_index]=nodes[i];
    for(int i=0;i<node_count;++i) {
        int end=g.offsets[i]+(g.by_index[i]->parent!=NULL);
        for(UserEdge *u=g.incoming[i];u;u=u->next) ++end;
        g.offsets[i+1]=end;
    }
    g.edges=om_alloc(sizeof(int)*(size_t)(1+g.offsets[node_count]));
    for(int i=0;i<node_count;++i) {
        int cursor=g.offsets[i+1];
        /* Parent first, then direct users in the checked document order. */
        for(UserEdge *u=g.incoming[i];u;u=u->next) g.edges[--cursor]=u->user->document_index;
        if(g.by_index[i]->parent) g.edges[--cursor]=g.by_index[i]->parent->document_index;
        require_impact(cursor==g.offsets[i]);
    }
    return g;
}
static ImpactTrace impact_trace(const ImpactGraph *g,Node *start) {
    ImpactTrace t={.rows=om_alloc(sizeof(OmImpactStep)*(size_t)node_count),
                   .rank=om_alloc(sizeof(int)*(size_t)node_count),
                   .uses=empty_selection(),.affected=empty_selection()};
    int origin=start->document_index;
    for(UserEdge *u=g->incoming[origin];u;u=u->next) select_node(&t.uses,u->user);
    int n=om_impact_steps(node_count,g->offsets,g->edges,origin,t.rows);
    require_impact(n>0 && n<=node_count && t.rows[0].item==origin && !t.rows[0].distance && t.rows[0].previous==-1);
    for(int k=0;k<n;++k) {
        OmImpactStep r=t.rows[k];
        require_impact(r.item>=0 && r.item<node_count && !t.rank[r.item]);
        if(k) require_impact(r.previous>=0 && r.previous<node_count && t.rank[r.previous] &&
                             r.distance==t.rows[t.rank[r.previous]-1].distance+1);
        t.rank[r.item]=k+1;
        select_node(&t.affected,g->by_index[r.item]);
        if(!g->by_index[r.item]->parent) ++t.roots;
    }
    /* Verify the certificate over the original edges. Every reached vertex
       has a real predecessor, every successor is present, and no shorter
       route was missed. The earliest incoming edge settles ties. */
    int *witness=om_alloc(sizeof(int)*(size_t)node_count);
    for(int i=0;i<node_count;++i) if(t.rank[i]) {
        OmImpactStep row=t.rows[t.rank[i]-1];
        for(int j=g->offsets[i];j<g->offsets[i+1];++j) {
            int dst=g->edges[j];
            require_impact(t.rank[dst]>0);
            OmImpactStep next=t.rows[t.rank[dst]-1];
            require_impact(next.distance<=row.distance+1);
            if(next.distance==row.distance+1) {
                require_impact(t.rank[next.previous]<=t.rank[i]);
                if(next.previous==i && !witness[dst]) witness[dst]=j+1;
            }
        }
    }
    for(int k=1;k<n;++k) {
        OmImpactStep current=t.rows[k],prior=t.rows[k-1];
        require_impact(witness[current.item]>0);
        if(k>1) require_impact(t.rank[prior.previous]<t.rank[current.previous] ||
                    (prior.previous==current.previous && witness[prior.item]<witness[current.item]));
    }
    return t;
}
typedef struct { Node *target; int count; } ImpactReads;
static void count_read(Expr *e,void *context) {
    ImpactReads *r=context;
    if(e->kind==EX_REF && e->ref.declaration==r->target) ++r->count;
}
static void describe_impact(Buffer *out,Node *start,ImpactTrace *t,int summary) {
    if(summary) {
        append(out,"\"selected\":"); write_location(out,start,0);
        write_flow_index(out,"directCount",(int)t->uses.count);
        write_flow_index(out,"rootCount",t->roots);
        return;
    }
    append(out,"\"affectedRoots\":"); write_selection(out,&t->affected,1,IMPACT_DOCUMENT);
    append(out,",\"directUses\":"); write_selection(out,&t->uses,0,IMPACT_DOCUMENT);
    append(out,",\"selected\":"); write_location(out,start,0);
}
static void explain_impact(Buffer *out,const ImpactGraph *g,ImpactTrace *t,Node *start,Node *end) {
    append(out,"\"selected\":"); write_location(out,start,0);
    append(out,",\"destination\":"); write_location(out,end,0);
    int rank=t->rank[end->document_index];
    append(out,rank?",\"status\":\"reached\",\"steps\":[":",\"status\":\"unrelated\",\"steps\":[");
    if(rank) {
        int length=t->rows[rank-1].distance+1;
        int *path=om_alloc((size_t)length*sizeof(int));
        for(int k=length-1;k>=0;--k) {
            OmImpactStep row=t->rows[rank-1];
            path[k]=row.item;
            if(k) rank=t->rank[row.previous];
        }
        for(int k=0;k<length;++k) {
            Node *n=g->by_index[path[k]];
            if(k) append(out,",");
            append(out,"{\"via\":");
            json_string(out,!k?"start":g->by_index[path[k-1]]->parent==n?"parent":"reference");
            append(out,",\"node\":"); write_location(out,n,0); append(out,"}");
        }
    }
    append(out,"]");
}
static int standalone_impact(int argc,wchar_t **argv) {
    atexit(cleanup);
    const char *file=utf8(argv[2]),*why=NULL,*index=NULL;
    int summary=0;
    for(int i=5;i<argc;++i) {
        if(!wcscmp(argv[i],L"--summary") && !summary && !why) summary=1;
        else if(!wcscmp(argv[i],L"--read") && !index && !why && i+1<argc) index=utf8(argv[++i]);
        else if(!wcscmp(argv[i],L"--why") && !why && !index && !summary && i+1<argc) why=utf8(argv[++i]);
        else om_fail("E_ARGUMENT","impact 옵션과 값을 확인하세요.");
    }
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    (void)edit_base(file,utf8(argv[3]));
    Node *start=impact_target(utf8(argv[4])),*end=why?impact_target(why):NULL;
    Expr *read=index?value_read_at(start,index):NULL;
    ImpactGraph graph=impact_graph();
    ImpactTrace trace=impact_trace(&graph,start);
    Buffer out={0}; append(&out,"{");
    if(why) explain_impact(&out,&graph,&trace,start,end);
    else describe_impact(&out,start,&trace,summary);
    if(read) {
        Node *target=read->ref.declaration;
        ImpactTrace decl=impact_trace(&graph,target);
        ImpactReads counts={.target=target};
        visit_expressions(start->expr,count_read,&counts);
        int here=counts.count;
        counts.count=0;
        for(size_t k=0;k<decl.uses.count;++k) visit_expressions(decl.uses.nodes[k]->expr,count_read,&counts);
        require_impact(here>0 && counts.count>=here && decl.uses.seen[start->document_index]);
        append(&out,",\"read\":{\"declaration\":{");
        describe_impact(&out,target,&decl,summary); append(&out,"}");
        write_flow_index(&out,"index",(int)strtoul(index,NULL,10));
        write_flow_index(&out,"readsHere",here);
        write_flow_index(&out,"readsTotal",counts.count);
        append(&out,"}");
    }
    append(&out,",\"revision\":"); json_string(&out,loaded_revision); append(&out,"}");
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","영향 범위를 출력할 수 없습니다.");
    return 0;
}
