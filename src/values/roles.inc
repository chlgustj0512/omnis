/* Read-only structural evidence over precisely the literal sequence used by
   plan-value. Each expression step has a statement-local ordinal. No runtime
   outcome, proposed replacement or project-specific naming convention enters. */
typedef struct RolePath RolePath;
struct RolePath {
    RolePath *up;
    Expr *parent;
    const char *part;
    int position;
    Node *binding;
};
typedef struct {
    ScalarCursor cursor;
    Buffer *sites,*calls;
    int *rows,*edges,*show;
} RoleScan;

static void role_path(Buffer *out,RolePath *path) {
    if(!path) return;
    if(path->up) { role_path(out,path->up); append(out,","); }
    append(out,"{\"part\":"); json_string(out,path->part);
    if(path->position) write_flow_index(out,"position",path->position);
    Expr *p=path->parent;
    if(p->kind==EX_BINARY||p->kind==EX_UNARY) {
        append(out,",\"operator\":"); json_string(out,p->name);
    }
    if(path->binding) {
        append(out,",\"binding\":"); write_location(out,path->binding,0);
    }
    if(p->kind==EX_CALL||p->kind==EX_RECORD) {
        append(out,",\"declaration\":"); write_location(out,p->ref.declaration,0);
    }
    append(out,"}");
}
static void role_collect(RoleScan *scan,Expr *e,RolePath *path) {
    if(!e) return;
    ScalarCursor *c=&scan->cursor;
    unsigned prev=c->index;
    scalar_visit(e,c);
    if(c->index!=prev) {
        Buffer *b=scan->sites;
        if((*scan->rows)++) append(b,",");
        scalar_item(b,c->statement,c->owner,c->index,e);
        append(b,",\"steps\":["); role_path(b,path); append(b,"]}");
        scan->show[c->statement->document_index]=1;
    }
    if(e->kind==EX_CALL) {
        Buffer *b=scan->calls;
        if((*scan->edges)++) append(b,",");
        append(b,"{\"caller\":"); json_string(b,c->owner->id);
        append(b,",\"statement\":"); json_string(b,c->statement->id);
        append(b,",\"callee\":"); json_string(b,e->ref.declaration->id);
        append(b,"}");
        scan->show[c->statement->document_index]=1;
    }
    /* Preorder and child order match visit_expressions, including the child of
       a signed integer which scalar_visit consumes without incrementing. */
    if(e->left) role_collect(scan,e->left,&(RolePath){path,e,"left",0,NULL});
    if(e->right) role_collect(scan,e->right,&(RolePath){path,e,"right",0,NULL});
    for(int i=0;i<e->argc;i++) {
        Argument *a=&e->arguments[i];
        role_collect(scan,a->value,&(RolePath){path,e,e->kind==EX_CALL?"argument":"field",i+1,a->site.declaration});
    }
    int index=0;
    for(Expr *item=e->elements;item;item=item->next_element)
        role_collect(scan,item,&(RolePath){path,e,e->kind==EX_REPLACE?"replacement":"element",++index,NULL});
}
static void role_context(Buffer *b,const char *source,size_t length,Node *n) {
    if(n->source_start>n->source_end||n->source_end>length)
        om_fail("E_INTERNAL","값의 원문 범위를 확인할 수 없습니다.");
    append(b,"{\"statement\":"); write_location(b,n,0);
    append(b,",\"source\":"); json_string(b,om_copy(source+n->source_start,n->source_end-n->source_start));
    if(n->parent) { append(b,",\"parent\":"); json_string(b,n->parent->id); }
    if(n->kind==K_SET) {
        append(b,",\"target\":"); write_location(b,n->target_site.declaration,0);
    }
    if(n->kind==K_LOOP) { append(b,",\"mode\":"); json_string(b,loop_modes[n->mode]); }
    if(n->kind==K_CASE&&n->pattern) { append(b,",\"pattern\":"); write_pattern(b,n->pattern); }
    append(b,"}");
}
static int roles_command(int argc,wchar_t **argv) {
    if(argc<2||wcscmp(argv[1],L"value-roles")) {
        if(argc<2||(argc==2&&!wcscmp(argv[1],L"--help")))
            puts("omnis value-roles 패키지 판본 [문장UUID]");
        return -1;
    }
    SetConsoleOutputCP(CP_UTF8); atexit(cleanup);
    if(argc!=4&&argc!=5) om_fail("E_ARGUMENT","value-roles 패키지 판본 [문장UUID]");
    const char *file=utf8(argv[2]);
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    WordEntry *shared[MAX_NODES]={0}; edit_words=shared;
    char *source=edit_base(file,utf8(argv[3]));
    size_t length=strlen(source);
    Node *only=argc==5?impact_target(utf8(argv[4])):NULL;
    Buffer out={0},calls={0};
    int rows=0,edges=0,contexts=0;
    int *show=om_alloc((size_t)node_count*sizeof(*show));
    append(&out,"{\"format\":\"omnis-value-roles/1\",\"packageId\":"); json_string(&out,package_id);
    append(&out,",\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"order\":\"statement-preorder-1\",\"scope\":");
    json_string(&out,only?"statement":"package"); append(&out,",\"sites\":[");
    for(int i=0;i<node_count;i++) {
        Node *n=nodes[i];
        if(!n->expr||(only&&only!=n)) continue;
        RoleScan scan={.cursor={.statement=n,.owner=scalar_owner(n)},.sites=&out,.calls=&calls,
            .rows=&rows,.edges=&edges,.show=show};
        role_collect(&scan,n->expr,NULL);
    }
    append(&out,"],\"calls\":["); if(edges) append(&out,calls.data);
    append(&out,"],\"contexts\":[");
    for(int i=node_count-1;i>=0;i--) if(show[i]&&nodes[i]->parent)
        show[nodes[i]->parent->document_index]=1;
    for(int i=0;i<node_count;i++) if(show[i]) {
        if(contexts++) append(&out,",");
        role_context(&out,source,length,nodes[i]);
    }
    append(&out,"]}"); arg_print(&out);return 0;
}
