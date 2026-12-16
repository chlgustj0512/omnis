#define OM_DIAG_SCALAR_HOOKS 1
/* ONS1 literal selection. Reuse the checked expression tree, the argument
   contract, the public impact trace and atomic publication of the host. */
typedef struct {
    Node *statement,*owner;
    Expr *skip,*chosen;
    unsigned index,want;
    Buffer *rows;
    int *emitted,*seen;
} ScalarCursor;

static void scalar_item(Buffer *out, Node *statement, Node *owner, unsigned index, Expr *e) {
    Number number={0};
    append(out,"{\"statement\":"); write_location(out,statement,0);
    append(out,",\"owner\":"); write_location(out,owner,0);
    write_flow_index(out,"at",(int)index);
    append(out,",\"kind\":"); json_string(out,argument_kind(e,&number));
    append(out,",\"before\":"); write_expression(out,e);
}
static void scalar_visit(Expr *e, void *context) {
    ScalarCursor *c=context;
    if(e==c->skip) { c->skip=NULL; return; }
    Number number={0};
    if(equal(argument_kind(e,&number),"expression")) return;
    /* A directly signed integer occupies exactly one ordinal. */
    if(e->kind==EX_UNARY) c->skip=e->left;
    if(++c->index==c->want) c->chosen=e;
    if(!c->rows) return;
    if((*c->emitted)++) append(c->rows,",");
    scalar_item(c->rows,c->statement,c->owner,c->index,e);
    append(c->rows,"}");
    c->seen[c->owner->document_index]=1;
}
static Node *scalar_owner(Node *n) {
    while(n->parent) n=n->parent;
    return n;
}
static int scalar_list(Node *only,int uses) {
    Buffer out={0}; int emitted=0;
    int *seen=om_alloc((size_t)node_count*sizeof(*seen));
    append(&out,"{\"format\":\"omnis-value-sites/1\",\"packageId\":"); json_string(&out,package_id);
    append(&out,",\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"order\":\"statement-preorder-1\",\"sites\":[");
    for(int i=0;i<node_count;i++) {
        Node *n=nodes[i];
        if(!n->expr || (only && only!=n)) continue;
        ScalarCursor c={.statement=n,.owner=scalar_owner(n),.rows=&out,.emitted=&emitted,.seen=seen};
        visit_expressions(n->expr,scalar_visit,&c);
    }
    append(&out,"]");
    if(uses) {
        ImpactGraph g=impact_graph();
        append(&out,",\"usage\":[");
        int count=0;
        for(int i=0;i<node_count;i++) {
            Node *owner=nodes[i];
            if(!seen[owner->document_index]) continue;
            if(count++) append(&out,",");
            /* One verified trace per owning declaration. Discard the graph
               walk here, while preserving the previous rows and this row. */
            Allocation *base=allocations; size_t bytes=allocated;
            ImpactTrace trace=impact_trace(&g,owner);
            Buffer item={0}; append(&item,"{");
            describe_impact(&item,owner,&trace,0); append(&item,"}");
            char *row=retain_text(base,bytes,item.data);
            append(&out,row);
        }
        append(&out,"]");
    }
    append(&out,"}");arg_print(&out);return 0;
}
static int scalar_command(int argc,wchar_t **argv) {
    int list=argc>=2&&!wcscmp(argv[1],L"value-sites");
    int plan=argc>=2&&!wcscmp(argv[1],L"plan-value");
    int edit=argc>=2&&!wcscmp(argv[1],L"edit-value");
    int verify=argc>=2&&!wcscmp(argv[1],L"verify-value");
    if(!list&&!plan&&!edit&&!verify) {
        if(argc<2 || (argc==2&&!wcscmp(argv[1],L"--help"))) {
            SetConsoleOutputCP(CP_UTF8);
            puts("omnis value-sites 패키지 판본 [문장UUID] [--uses]");
            puts("omnis plan-value 패키지 판본 (문장UUID 순번 자료형 이전값 새값) ...");
            puts("omnis edit-value | verify-value 패키지 판본 후보 확인값 (문장UUID 순번 자료형 이전값 새값) ...");
        }
        return -1;
    }
    SetConsoleOutputCP(CP_UTF8); atexit(cleanup);
    int first=plan?4:6;
    int uses=list && argc>=5 && !wcscmp(argv[argc-1],L"--uses");
    if(list?(argc-uses<4 || argc-uses>5):(argc<first+5 || (argc-first)%5))
        om_fail("E_ARGUMENT","패키지·판본과 조회 또는 변경 인자를 확인하세요.");
    const char *file=utf8(argv[2]);
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    WordEntry *shared[MAX_NODES]={0};edit_words=shared;
    (void)edit_base(file,utf8(argv[3]));
    if(list) return scalar_list(argc-uses==5?impact_target(utf8(argv[4])):NULL,uses);
    int count=(argc-first)/5;
    ArgEdit *edits=om_alloc(sizeof(*edits)*(size_t)count);
    Buffer body={0};
    append(&body,"{\"format\":\"omnis-value-edit/1\",\"packageId\":"); json_string(&body,package_id);
    append(&body,",\"revision\":"); json_string(&body,loaded_revision);
    append(&body,",\"scope\":\"all-executions\",\"changes\":[");
    for(int i=0;i<count;i++) {
        diag_new_item(i+1); wchar_t **p=argv+first+5*i;
        Node *n=impact_target(utf8(p[0])); location(n);
        diag_step("at","ordinal"); ScalarCursor cursor={.want=item_position(utf8(p[1]))}; diag_ordinal(cursor.want);
        visit_expressions(n->expr,scalar_visit,&cursor);
        Expr *e=cursor.chosen;
        if(!e) om_fail("E_PATCH","이 문장에는 요청한 순번의 값이 없습니다.");
        diag_step("kind","type"); const char *type=canonical(identifier(utf8(p[2])));
        arg_prepare(edits,i,e,type,utf8(p[3]),utf8(p[4]));
        diag_new_item(0); if(equal(type,"text")) edits[i].replacement.value.length=(unsigned)strlen(edits[i].replacement.value.text);
        if(i) append(&body,",");
        scalar_item(&body,n,scalar_owner(n),cursor.want,e);
        append(&body,",\"after\":"); write_expression(&body,&edits[i].replacement); append(&body,"}");
    }
    append(&body,"]}");
    const char *ticket=revision_hash(body.data,body.length);
    Buffer out={0};
    if(plan) {
        append(&out,"{\"ticket\":"); json_string(&out,ticket);
        append(&out,",\"plan\":"); append(&out,body.data); append(&out,"}");
    } else {
        if(!equal(ticket,utf8(argv[5]))) om_fail("E_PATCH","검토한 판본·위치·값과 다릅니다.");
        for(int i=0;i<count;i++) *edits[i].location=edits[i].replacement;
        const char *candidate=utf8(argv[4]);
        tool_document_location(file);
        if(edit) return commit_edit(candidate);
        const char *expected=verified_edit(file);
        tool_document_location(candidate);
        size_t size=0;
        const char *actual=read_file_bytes(candidate,ONS_LIMIT,&size);
        if(size!=strlen(expected)||memcmp(actual,expected,size))
            om_fail("E_EDIT_MISMATCH","새 파일이 검토한 변경 전체와 일치하지 않습니다.");
        append(&out,"{\"verified\":true");write_flow_index(&out,"count",count);
        append(&out,",\"revision\":");json_string(&out,loaded_revision);append(&out,"}");
    }
    arg_print(&out);return 0;
}
