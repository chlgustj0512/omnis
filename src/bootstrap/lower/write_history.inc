/* Normal-flow reaching definitions of one checked local at the point just
   before an assignment. Different frames and same-spelling declarations
   never alias. A synthetic latch for each loop separates entry, back-edge
   and exit. Non-literal conditions and matches conservatively keep arms.
   This is neither a trace nor an assertion of dynamic reachability. */
typedef struct HistoryEdge HistoryEdge;
struct HistoryEdge { int vertex; HistoryEdge *next; };
typedef struct {
    HistoryEdge *inputs,*outputs;
    int after,reachable,seen,number,reported;
} HistoryVertex;
typedef struct {
    HistoryVertex *vertices;
    int *work,round,count;
    Node **origins,**by_index;
} WriteHistory;

static void history_link(WriteHistory *h,int from,int to) {
    if(to<0) return;
    HistoryEdge *edges=om_alloc(2*sizeof(*edges));
    HistoryVertex *v=h->vertices;
    edges[0]=(HistoryEdge){to,v[from].outputs};
    edges[1]=(HistoryEdge){from,v[to].inputs};
    v[from].outputs=edges;
    v[to].inputs=edges+1;
}
static void history_block(WriteHistory *h,Node *first,int after) {
    for(Node *n=first;n;n=n->next) {
        int here=n->document_index,next=n->next?n->next->document_index:after;
        if(n->kind==K_RETURN) continue;
        if(n->kind==K_BREAK || n->kind==K_CONTINUE) {
            int loop=n->target_site.declaration->document_index;
            history_link(h,here,n->kind==K_BREAK?h->vertices[loop].after:loop+node_count);
        } else if(n->kind==K_MATCH || n->kind==K_IF) {
            for(Node *b=n->child;b;b=b->next) {
                if(n->kind==K_IF && n->expr->kind==EX_VALUE) {
                    int value=n->expr->value.boolean;
                    if(b->kind!=(value==LOGIC_UNKNOWN?K_UNKNOWN:value?K_THEN:K_ELSE)) continue;
                }
                history_link(h,here,b->child?b->child->document_index:next);
                history_block(h,b->child,next);
            }
        } else if(n->kind==K_LOOP) {
            h->vertices[here].after=next;
            int latch=here+node_count,body=n->child?n->child->document_index:latch;
            int fixed=n->mode==LOOP_FOREVER || (n->mode==LOOP_WHILE && n->first_iteration);
            int empty=n->mode==LOOP_WHILE && n->expr->kind==EX_VALUE && !n->first_iteration;
            int once=0;
            if(n->mode==LOOP_EACH && n->expr->kind==EX_LIST) {
                empty=!n->expr->length; once=n->expr->length==1;
            } else if(n->mode==LOOP_TIMES && n->expr->kind==EX_VALUE) {
                unsigned count;
                empty=n->expr->value.number.sign<=0;
                once=num_bounded_unsigned(n->expr->value.number,1,&count) && count==1;
            }
            if(!n->first_iteration) history_link(h,here,next);
            if(!empty) {
                history_link(h,here,body);
                history_block(h,n->child,latch);
                if(!once) history_link(h,latch,body);
                if(!fixed) history_link(h,latch,next);
            }
        } else history_link(h,here,next);
    }
}
static WriteHistory *history_graph(Node *fn) {
    WriteHistory *h=om_alloc(sizeof(*h));
    h->vertices=om_alloc(2*(size_t)node_count*sizeof(*h->vertices));
    h->work=om_alloc(2*(size_t)node_count*sizeof(*h->work));
    h->origins=om_alloc((size_t)node_count*sizeof(*h->origins));
    /* Document indices precede tree sorting. Do not assume nodes[v] is v. */
    h->by_index=om_alloc((size_t)node_count*sizeof(*h->by_index));
    for(int i=0;i<node_count;++i) h->by_index[nodes[i]->document_index]=nodes[i];
    int size=0;
    for(int i=0;i<function_count;++i) {
        Node *root=functions[i].node;
        if((fn && fn!=root) || !root->child) continue;
        history_block(h,root->child,-1);
        int entry=root->child->document_index;
        h->vertices[entry].reachable=1; h->work[size++]=entry;
    }
    for(int j=0;j<size;++j) {
        for(HistoryEdge *e=h->vertices[h->work[j]].outputs;e;e=e->next)
            if(!h->vertices[e->vertex].reachable) {
                h->vertices[e->vertex].reachable=1;
                h->work[size++]=e->vertex;
            }
    }
    return h;
}
static void history_enqueue(WriteHistory *h,int v,int *size) {
    for(HistoryEdge *e=h->vertices[v].inputs;e;e=e->next) {
        HistoryVertex *u=&h->vertices[e->vertex];
        if(!u->reachable || u->seen==h->round) continue;
        u->seen=h->round;
        h->work[(*size)++]=e->vertex;
    }
}
static void history_before(Buffer *out,WriteHistory *h,Node *statement) {
    Node *binding=statement->kind==K_SET?statement->target_site.declaration:statement;
    int start=statement->document_index,size=0,first=1;
    append(out,",\"binding\":"); json_string(out,binding->id);
    append(out,h->vertices[start].reachable?",\"onPath\":true":",\"onPath\":false");
    append(out,",\"previous\":[");
    ++h->round;
    /* Seed with predecessors, not the current statement. Its own previous
       iteration can legitimately be the closest definition. */
    if(statement->kind==K_SET && h->vertices[start].reachable) history_enqueue(h,start,&size);
    for(int j=0;j<size;++j) {
        om_tick();
        int v=h->work[j];
        Node *n=v<node_count?h->by_index[v]:NULL;
        if(n && (n==binding || (n->kind==K_SET && n->target_site.declaration==binding))) {
            int *number=&h->vertices[v].number;
            if(!*number) { h->origins[h->count++]=n; *number=h->count; }
            char index[24]; snprintf(index,sizeof(index),"%s%d",first?"":",",*number-1);
            append(out,index); first=0;
        } else history_enqueue(h,v,&size);
    }
    append(out,"]");
}
static void history_origins(Buffer *out,WriteHistory *h) {
    append(out,",\"analysis\":\"possible\",\"origins\":[");
    for(int i=0;i<h->count;++i) {
        Node *n=h->origins[i];
        if(i) append(out,",");
        append(out,"{\"statement\":"); json_string(out,n->id);
        append(out,",\"path\":"); json_string(out,n->path_text);
        append(out,",\"expression\":"); write_expression(out,n->expr);
        append(out,"}");
    }
    append(out,"]");
}
