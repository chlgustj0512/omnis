/* Source provenance over the checked package. A candidate is a set of
   definitions, not permission to reorder or move any code. */
typedef struct {
    Node **needed;
    Node **body;
    unsigned char *selected;
    int count;
} ProducerScan;

static void producer_read(Expr *e,void *context) {
    if(e->kind==EX_REF) {
        ProducerScan *scan=context;
        Node *declaration=e->ref.declaration;
        scan->needed[declaration->document_index]=declaration;
    }
}
static Node *producer_conditional_write(Node *parent,const ProducerScan *scan) {
    for(Node *n=parent->child;n;n=n->next) {
        if(n->kind==K_SET&&scan->needed[n->target_site.declaration->document_index]) return n;
        if(n->child) {
            Node *nested=producer_conditional_write(n,scan);
            if(nested) return nested;
        }
    }
    return NULL;
}
static void write_producers(Buffer *out,Node *sink,int chain) {
    ProducerScan scan={.needed=om_alloc((size_t)node_count*sizeof(Node *)),
                       .body=om_alloc((size_t)node_count*sizeof(Node *)),
                       .selected=om_alloc((size_t)node_count)};
    for(Node *n=sink->parent->child;n&&n!=sink;n=n->next)
        scan.body[scan.count++]=n;
    visit_expressions(sink->expr,producer_read,&scan);
    Node *blocked=NULL;
    int first=-1,last=-1;
    /* Walk backwards. A plain assignment kills its older definition. For a
       self-update, add its reads only after removing that write. Never follow
       control-dependent writes as if they were unconditional. */
    for(int i=scan.count-1;i>=0;i--) {
        Node *n=scan.body[i];
        if(n->child) {
            blocked=producer_conditional_write(n,&scan);
            if(blocked) break;
        }
        if(n->kind!=K_CONST&&n->kind!=K_VAR&&n->kind!=K_SET) continue;
        Node *dest=n->kind==K_SET?n->target_site.declaration:n;
        if(!scan.needed[dest->document_index]) continue;
        scan.needed[dest->document_index]=NULL;
        scan.selected[i]=1;
        first=i;
        if(last<0) last=i;
        if(chain) visit_expressions(n->expr,producer_read,&scan);
    }
    const char *state=blocked?"conditional":first<0?"empty":"ready";
    if(!blocked&&first>=0) {
        for(int i=first;i<=last;i++) if(!scan.selected[i]) {
            blocked=scan.body[i]; state="gap"; break;
        }
    }
    append(out,"{\"status\":"); json_string(out,state);
    if(blocked) { append(out,",\"barrier\":");write_location(out,blocked,0); }
    append(out,",\"statements\":[");
    /* A partial path across an unresolved branch must never look selectable. */
    if(equal(state,"ready")) for(int i=first;i<=last;i++) {
        if(i!=first) append(out,",");
        write_location(out,scan.body[i],0);
    }
    append(out,"]}");
}
static int producer_report(const char *path,const char *selector,const char *revision) {
    (void)edit_base(path,revision);
    Node *sink=read_site_statement(selector);
    if(!sink->parent||!sink->expr||(sink->kind!=K_CONST&&sink->kind!=K_VAR&&
       sink->kind!=K_SET&&sink->kind!=K_RETURN&&sink->kind!=K_CALL&&sink->kind!=K_IF&&
       sink->kind!=K_MATCH&&sink->kind!=K_LOOP))
        om_fail("E_VIEW","값을 읽는 실행 문장을 지정하세요.");
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-producers/1\",\"packageId\":"); json_string(&out,package_id);
    append(&out,",\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"sink\":"); write_location(&out,sink,0);
    append(&out,",\"direct\":"); write_producers(&out,sink,0);
    append(&out,",\"chain\":"); write_producers(&out,sink,1);
    append(&out,"}"); arg_print(&out);
    return 0;
}
static int value_sources_command(int argc,wchar_t **argv) {
    if(argc<2||wcscmp(argv[1],L"value-flow")) {
        if(argc<2||(argc==2&&!wcscmp(argv[1],L"--help"))) {
            puts("omnis value-flow 원본.ons [--downstream | --file-offset] 문장번호또는ID");
            puts("omnis value-flow 원본.ons --producers 문장번호또는ID --expect-revision 판본");
        }
        return -1;
    }
    SetConsoleOutputCP(CP_UTF8);
    if(atexit(cleanup)) om_fail("E_RESOURCE","메모리 정리를 준비할 수 없습니다.");
    int producers=argc==7&&!wcscmp(argv[3],L"--producers")&&!wcscmp(argv[5],L"--expect-revision");
    int offset=argc==5&&!wcscmp(argv[3],L"--file-offset");
    int downstream=argc==5&&!wcscmp(argv[3],L"--downstream");
    if(argc!=4&&!offset&&!downstream&&!producers)
        om_fail("E_ARGUMENT","value-flow 원본.ons [--downstream | --file-offset] 문장 또는 --producers 문장 --expect-revision 판본");
    const char *path=utf8(argv[2]);
    tool_document_location(path);
    open_standalone_checker(NULL,NULL);
    if(producers) return producer_report(path,utf8(argv[4]),utf8(argv[6]));
    return report_value_flow(path,utf8(argv[argc-1]),offset,downstream);
}
