/* A definition reaches reads, including reads on the RHS of its next
   assignment. Optional traversal follows only unchanged values, never
   changes the default single-write answer, and emits each extra write
   once, even on a loop or when multiple roots lead to the same copy. */
#include "field_uses.inc"
typedef struct {
    UseField *focus;
    Node **queue;
    unsigned char *seen;
    int size;
} UseCopies;
static void uses_queue_copy(UseCopies *copies,Node *n) {
    int index=n->document_index;
    if(copies->seen[index]) return;
    copies->seen[index]=1;
    copies->queue[copies->size++]=n;
}
typedef struct {
    Node *binding;
    int ordinal,found;
    Buffer indices,routes;
    UseField *focus;
    int carried;
    Node *statement;
    Buffer *review;
    int comparisons;
} UseReads;
/* Advisory only. An ordinary comparison can hide the error part of a
   returned result. Do not infer the behaviour of arbitrary intervening
   functions, or treat a stored result as an unowned temporary. */
static void review_operand(UseReads *r,Expr *value,const char *op,const char *side,int ordinal) {
    if(!carries_result(value->type)) return;
    while(value && (value->kind==EX_FIELD || value->kind==EX_VARIANT)) value=value->left;
    if(!value || value->kind!=EX_CALL || !carries_result(value->type)) return;
    Node *callee=functions[value->fn].node;
    Buffer *b=r->review;
    if(r->found++) append(b,",");
    append(b,"{\"statement\":"); json_string(b,r->statement->id);
    append(b,",\"path\":"); json_string(b,r->statement->path_text);
    char index[32];
    snprintf(index,sizeof(index),",\"comparison\":%d",ordinal);
    append(b,index);
    append(b,",\"operator\":"); json_string(b,op);
    append(b,",\"side\":"); json_string(b,side);
    append(b,",\"callee\":"); json_string(b,callee->id);
    append(b,",\"name\":"); json_string(b,callee->name);
    append(b,"}");
}
static void uses_in_expr(UseReads *reads,Expr *e,int active,int route) {
    if(!e) return;
    om_tick();
    if(reads->review && (e->kind==EX_STRUCTURE_EQUAL ||
       (e->kind==EX_BINARY && (equal(e->name,"=") || equal(e->name,"!="))))) {
        int ordinal=reads->comparisons++;
        if(active) {
            const char *op=e->kind==EX_STRUCTURE_EQUAL?"structural_equal":e->name;
            review_operand(reads,e->left,op,"left",ordinal);
            review_operand(reads,e->right,op,"right",ordinal);
        }
    }
    /* Preserve the read-refs ordinal even in a skipped operand. */
    if(e->kind==EX_REF) {
        if(active && !reads->review && e->ref.declaration==reads->binding) {
            char index[32];
            snprintf(index,sizeof(index),"%s%d",reads->found++?",":"",reads->ordinal);
            append(&reads->indices,index);
            if(reads->focus) {
                if(reads->found>1) append(&reads->routes,",");
                json_string(&reads->routes,field_routes[route]);
                if(route==FIELD_CARRY) reads->carried=1;
            }
        }
        ++reads->ordinal;
    }
    int left=reads->focus && e->left?field_left(reads->focus,e,route):FIELD_READ;
    uses_in_expr(reads,e->left,active,left);
    int skip=e->kind==EX_BINARY && e->left->kind==EX_VALUE &&
             ((equal(e->name,"and") && e->left->value.boolean==LOGIC_FALSE) ||
              (equal(e->name,"or") && e->left->value.boolean==LOGIC_TRUE));
    uses_in_expr(reads,e->right,active && !skip,FIELD_READ);
    for(int i=0;i<e->argc;++i) {
        int arg=reads->focus?field_argument(reads->focus,e,i,route):FIELD_READ;
        uses_in_expr(reads,e->arguments[i].value,active,arg);
    }
    for(Expr *v=e->elements;v;v=v->next_element) uses_in_expr(reads,v,active,FIELD_READ);
}
static int standalone_review_results(int argc,wchar_t **argv) {
    atexit(cleanup);
    if(argc!=4) om_fail("E_ARGUMENT","결과의 비교 위치를 검토할 패키지와 판본을 지정하세요.");
    const char *file=utf8(argv[2]);
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    (void)edit_base(file,utf8(argv[3]));
    WriteHistory *h=history_graph(NULL);
    Buffer out={0};
    append(&out,"{\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"analysis\":\"possible\",\"temporaryCallComparisons\":[");
    UseReads r={.review=&out};
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i];
        if(!h->vertices[n->document_index].reachable) continue;
        r.statement=n; r.comparisons=0;
        uses_in_expr(&r,n->expr,1,FIELD_READ);
    }
    append(&out,"]}");
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","검토 결과를 출력할 수 없습니다.");
    return 0;
}
static Node *use_destination(Node *n) {
    if(n->kind==K_CONST || n->kind==K_VAR) return n;
    return n->kind==K_SET?n->target_site.declaration:NULL;
}
static void uses_report(Buffer *out,Node *n,Node *binding,int *count,UseCopies *copies) {
    Node *dest=use_destination(n);
    UseField *focus=copies?copies->focus:NULL;
    UseReads reads={.binding=binding,.focus=focus};
    uses_in_expr(&reads,n->expr,1,dest?FIELD_CARRY:FIELD_READ);
    if(!reads.found) return;
    if((*count)++) append(out,",");
    append(out,"{\"statement\":"); json_string(out,n->id);
    append(out,",\"path\":"); json_string(out,n->path_text);
    append(out,",\"kind\":"); json_string(out,kind_names[n->kind]);
    append(out,",\"indices\":["); append(out,reads.indices.data); append(out,"]");
    append(out,n->expr->kind==EX_REF?",\"direct\":true":",\"direct\":false");
    if(focus) {
        append(out,",\"routes\":["); append(out,reads.routes.data); append(out,"]");
    }
    if(dest) {
        append(out,",\"destination\":"); json_string(out,dest->id);
        append(out,",\"into\":"); json_string(out,dest->name);
        if(focus) {
            if(reads.carried) {
                if(dest->binding_type!=focus->field->parent->record_type && dest->binding_type!=focus->field->declared)
                    om_fail("E_BIND_PROFILE","칸이 전달되는 선언의 자료형이 올바르지 않습니다.");
                uses_queue_copy(copies,n);
            }
        } else if(copies) {
            Expr *e=n->expr;
            while(e->kind==EX_COPY && e->argc==0) e=e->left;
            if(e->kind==EX_REF && e->ref.declaration==binding) {
                uses_queue_copy(copies,n);
                if(e!=n->expr) append(out,",\"unchangedCopy\":true");
            }
        }
    }
    append(out,"}");
}
static void uses_enqueue(WriteHistory *h,int v,int *size) {
    for(HistoryEdge *e=h->vertices[v].outputs;e;e=e->next) {
        HistoryVertex *next=&h->vertices[e->vertex];
        if(next->seen==h->round || !next->reachable) continue;
        next->seen=h->round;
        h->work[(*size)++]=e->vertex;
    }
}
static void uses_after(Buffer *out,WriteHistory *h,Node *statement,UseCopies *copies) {
    Node *binding=use_destination(statement);
    if(!binding) om_fail("E_ARGUMENT","상수·변수 선언 또는 바꾸기 문장의 고정 ID가 필요합니다.");
    int start=statement->document_index,size=0,count=0;
    append(out,",\"binding\":"); json_string(out,binding->id);
    append(out,h->vertices[start].reachable?",\"onPath\":true":",\"onPath\":false");
    append(out,",\"uses\":[");
    ++h->round;
    if(h->vertices[start].reachable) uses_enqueue(h,start,&size);
    for(int j=0;j<size;++j) {
        om_tick();
        int v=h->work[j],latch=v>=node_count;
        int index=latch?v-node_count:v;
        Node *n=h->by_index[index];
        /* Only while re-evaluates its condition on the back edge. Times
           and each evaluate their count or source once on entry. */
        if((!latch || n->mode==LOOP_WHILE) && h->vertices[index].reported!=h->round) {
            h->vertices[index].reported=h->round;
            uses_report(out,n,binding,&count,copies);
        }
        if(!latch && use_destination(n)==binding) continue;
        uses_enqueue(h,v,&size);
    }
    append(out,"]");
}
static void history_after(Buffer *out,WriteHistory *h,Node *statement) {
    uses_after(out,h,statement,NULL);
}
static void uses_row(Buffer *out,WriteHistory *h,Node *n,UseCopies *copies) {
    append(out,"{\"statement\":"); json_string(out,n->id);
    uses_after(out,h,n,copies);
    append(out,"}");
}
static int standalone_uses(int argc,wchar_t **argv) {
    atexit(cleanup);
    if(argc<5) om_fail("E_ARGUMENT","패키지, 판본, 대입 문장의 고정 ID를 지정하세요.");
    int field=!wcscmp(argv[4],L"--field");
    int follow=field || !wcscmp(argv[4],L"--copies"),first=field?6:follow?5:4;
    if(argc<=first) om_fail("E_ARGUMENT","사용처를 조회할 대입 문장의 고정 ID가 필요합니다.");
    const char *file=utf8(argv[2]);
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    (void)edit_base(file,utf8(argv[3]));
    WriteHistory *h=history_graph(NULL);
    Buffer out={0};
    append(&out,"{\"revision\":"); json_string(&out,loaded_revision);
    UseCopies copies={0};
    UseField focus={0};
    if(field) {
        focus.field=impact_target(utf8(argv[5]));
        if(focus.field->kind!=K_FIELD) om_fail("E_ARGUMENT","조회할 묶음 칸의 고정 ID를 지정하세요.");
        copies.focus=&focus;
        append(&out,",\"field\":"); json_string(&out,focus.field->id);
        append(&out,",\"owner\":"); json_string(&out,focus.field->parent->id);
        append(&out,",\"name\":"); json_string(&out,focus.field->name);
    }
    append(&out,",\"analysis\":\"possible\",\"writes\":[");
    if(follow) {
        copies.seen=om_alloc((size_t)node_count);
        copies.queue=om_alloc((size_t)node_count*sizeof(*copies.queue));
    }
    Node **roots=om_alloc((size_t)(argc-first)*sizeof(*roots));
    for(int i=first;i<argc;++i) {
        Node *n=roots[i-first]=impact_target(utf8(argv[i]));
        if(field && (!use_destination(n) || use_destination(n)->binding_type!=focus.field->parent->record_type))
            om_fail("E_ARGUMENT","지정한 칸을 가진 묶음을 저장하는 문장이 필요합니다.");
        if(follow) copies.seen[n->document_index]=1;
    }
    for(int i=first;i<argc;++i) {
        if(i>first) append(&out,",");
        uses_row(&out,h,roots[i-first],follow?&copies:NULL);
    }
    if(follow) {
        append(&out,"],\"copies\":[");
        for(int j=0;j<copies.size;++j) {
            if(j) append(&out,",");
            uses_row(&out,h,copies.queue[j],&copies);
        }
    }
    append(&out,"]}");
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","조회 결과를 출력할 수 없습니다.");
    return 0;
}
