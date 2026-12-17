/* Compare pinned ONS snapshots. Keep only canonical identities, contracts
   and owned probe strings across VM loads. No transfers of Value or Type. */
typedef struct {
    const char *package,*revision,*image,*contracts;
    const char *ids[OM_ITEM_LIMIT];
    Probes calls;
} RevisionSample;

static _Noreturn void compare_usage(void) {
    om_fail("E_ARGUMENT","omnis compare-revisions 원본.ons 원판본 사본.ons 새판본 --case 함수 [--arg 값 ...] [--keep | --change] ...");
}

/* The name of a record is not its layout. Record the reachable fields in
   declaration order, including their UUIDs. Do not constrain unrelated types. */
static void compare_type(Buffer *b,Type t,unsigned char *seen) {
    if(!t || seen[t]) return;
    seen[t]=1;
    Family family=types[t].family;
    if(family==F_PLAIN) return;
    if(family==F_RECORD) {
        Node *n=record_decls[t];
        append(b,"[");json_string(b,n->id);write_attributes(b,n);
        for(Node *p=n->child;p;p=p->next) {
            json_string(b,p->id);write_attributes(b,p);
            compare_type(b,p->declared,seen);
        }
        append(b,"]");
    } else {
        compare_type(b,types[t].first,seen);
        compare_type(b,types[t].second,seen);
    }
}
static const char *compare_contract(RevisionSample *s) {
    Buffer b={0};
    unsigned char *seen=om_alloc((size_t)type_count);
    for(int i=0;i<s->calls.count;++i) {
        Function *f=functions+find_callable(s->calls.rows[i].entry);
        Node *n=f->node;
        s->ids[i]=n->id;
        append(&b,"[");json_string(&b,n->id);write_attributes(&b,n);
        for(Node *p=n->child;p;p=p->next) if(p->kind==K_INPUT||p->kind==K_OUTPUT) {
            json_string(&b,p->id);write_attributes(&b,p);
            compare_type(&b,p->declared,seen);
        }
        write_type(&b,f->result);compare_type(&b,f->result,seen);
        append(&b,"]");
    }
    return b.data;
}
static void sample_revision(RevisionSample *s,const char *file,const char *expected,const RevisionSample *base) {
    prepare_commands=keep_expression;
    int packed=0;
    char *source=standalone_source(file,&packed,NULL,0,NULL);
    tool_document_location(file);
    if(!packed||!package_id||!loaded_revision)
        om_fail("E_PACKAGE","판본이 있는 정규 패키지를 지정하세요.");
    if(!equal(loaded_revision,expected)) om_fail("E_REVISION","대조할 판본이 다릅니다.");
    if(base&&!equal(package_id,base->package)) om_fail("E_IDENTITY","다른 패키지의 판본입니다.");
    s->package=package_id;s->revision=loaded_revision;
    unsigned long initial=steps;
    EffectGraph effects=effect_graph();
    probes_check(&s->calls,&effects);
    s->contracts=compare_contract(s);
    if(base&&!equal(s->contracts,base->contracts))
        om_fail("E_CONTRACT","비교할 함수의 고정 식별자 또는 입출력 계약이 바뀌었습니다.");
    steps=initial;
/* Fixed-capacity hosts can trace too. Allocate by the loaded document. */
#ifdef OM_PROBE_OBSERVERS
    if(om_visits) {
        om_visits->origins=node_count;
        om_visits->statements=om_alloc((size_t)node_count*sizeof(*om_visits->statements));
    }
#endif
    Buffer image=verified_image(source,join_text(s->revision,".ons",""));
    s->image=revision_hash(image.data,image.length);
    probes_run(&s->calls,0);
}

static int compare_command(int argc,wchar_t **argv) {
    if(argc<2||wcscmp(argv[1],L"compare-revisions")) {
        if(argc<2||(argc==2&&!wcscmp(argv[1],L"--help")))
            puts("omnis compare-revisions 원본.ons 원판본 사본.ons 새판본 --case 함수 [--arg 값 ...] [--keep | --change] ...");
        return -1;
    }
    SetConsoleOutputCP(CP_UTF8);atexit(cleanup);
    if(argc<8||!*argv[2]||!*argv[3]||!*argv[4]||!*argv[5]) compare_usage();
    RevisionSample *a=om_alloc(sizeof(*a)),*b=om_alloc(sizeof(*b));
    int changed[OM_ITEM_LIMIT]={0},i=6;
    while(i<argc) {
        if(wcscmp(argv[i++],L"--case")||i>=argc||!*argv[i]||!wcsncmp(argv[i],L"--",2)) compare_usage();
        const wchar_t *entry=argv[i++];
        probe_parse(&a->calls,entry,argc,argv,&i);
        int k=a->calls.count-1;
        Probe *r=a->calls.rows+k;
        if(r->want) compare_usage();
        if(i<argc&&!wcscmp(argv[i],L"--change")) {
            if(r->keep) compare_usage();
            ++i;changed[k]=1;
        }
    }
    b->calls=a->calls;
    open_standalone_checker(NULL,NULL);
    sample_revision(a,utf8(argv[2]),utf8(argv[3]),NULL);
    loaded_obc=portable_core=packed_constructors=core_function_count=0;
    steps=obc_proof_work=0;
    memset(programs,0,sizeof(programs));memset(flow_programs,0,sizeof(flow_programs));
    memset(plans,0,sizeof(plans));
    reset_document();active_lock=NULL;
    sample_revision(b,utf8(argv[4]),utf8(argv[5]),a);

    Buffer out={0};
    append(&out,"{\"format\":\"omnis-compare-revisions/1\",\"packageId\":");json_string(&out,a->package);
    append(&out,",\"beforeRevision\":");json_string(&out,a->revision);
    append(&out,",\"afterRevision\":");json_string(&out,b->revision);
    append(&out,",\"beforeImageSha256\":");json_string(&out,a->image);
    append(&out,",\"afterImageSha256\":");json_string(&out,b->image);
    append(&out,",\"results\":[");
    int count=0,failed=0,checks=0;
    for(int k=0;k<a->calls.count;++k) {
        Probe *x=a->calls.rows+k,*y=b->calls.rows+k;
        if(!equal(x->type,y->type)) om_fail("E_CONTRACT","결과 자료형이 변경됐습니다.");
        int same=equal(x->state,y->state);
        int pass=changed[k]?!same:!x->keep||same;
        count+=!same; failed+=!pass; checks+=changed[k]||x->keep;
        if(k) append(&out,",");
        append(&out,"{\"entry\":");json_string(&out,x->entry);
        append(&out,",\"id\":");json_string(&out,a->ids[k]);
        append(&out,",\"args\":");goal_fields(&out,x->argc,x->args);
        append(&out,",\"type\":");json_string(&out,x->type);
        append(&out,",\"before\":");json_string(&out,x->before);
        append(&out,",\"after\":");json_string(&out,y->before);
        append(&out,",\"beforeState\":");json_string(&out,project_hash(x->state));
        append(&out,",\"afterState\":");json_string(&out,project_hash(y->state));
        append(&out,",\"changed\":");append(&out,same?"false":"true");
        append(&out,",\"rule\":");json_string(&out,changed[k]?"change":x->keep?"keep":"observe");
        append(&out,",\"pass\":");append(&out,changed[k]||x->keep?(pass?"true":"false"):"null");
        append(&out,"}");
    }
    append(&out,"]");
    write_flow_index(&out,"changed",count);
    write_flow_index(&out,"checks",checks);
    write_flow_index(&out,"failed",failed);
    append(&out,"}");
    arg_print(&out);
    return failed?3:0;
}
