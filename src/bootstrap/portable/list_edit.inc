/* Edit a checked list at a statement UUID. Never cross expression boundaries
   or infer a runtime value from a call, reference or calculation. */
static Number item_integer(const char *s) {
    const char *digits=s+(*s=='-');
    if((*digits=='0' && (digits!=s || digits[1])) || *s=='+')
        om_fail("E_PATCH","정수는 앞의 0이나 더하기 기호 없이 적으세요.");
    return edit_integer(s);
}
static unsigned item_position(const char *s) {
    unsigned i=0;
    if(*s<'1'||*s>'9') om_fail("E_INDEX","순번은 1부터 시작하는 십진 정수입니다.");
    for(;*s;++s) {
        unsigned d=(unsigned)(*s-'0');
        if(d>9 || i>(UINT_MAX-d)/10) om_fail("E_INDEX","목록 순번을 확인하세요.");
        i=i*10+d;
    }
    return i;
}
static Expr *integer_atom(Expr *e) {
    int sign=e->kind==EX_UNARY&&(equal(e->name,"-")||equal(e->name,"+"));
    Expr *atom=sign?e->left:e;
    return atom->kind==EX_VALUE&&atom->value.type==TY_INTEGER?atom:NULL;
}
static Number item_literal(Expr *e) {
    Expr *atom=integer_atom(e);
    if(!atom) om_fail("E_PATCH","모든 칸에 정수가 직접 적혀 있어야 합니다. 식이나 이름은 계산하지 않습니다.");
    Number v=atom->value.number;
    return atom!=e&&equal(e->name,"-")?num_neg(v):v;
}
static int integer_list(Expr *list) {
    return list && list->kind==EX_LIST && types[list->type].family==F_LIST && types[list->type].first==TY_INTEGER;
}
static OmItemFact item_facts(Node *n,unsigned site,Number old,Number value,unsigned requested) {
    location(n);
    if(!integer_list(n->expr)) om_fail("E_PATCH","문장에 직접 적힌 정수 목록이 필요합니다.");
    OmItemFact r={.site=site,.want=requested,.same=!num_compare(old,value)};
    for(Expr *e=n->expr->elements;e;e=e->next_element) {
        ++r.size;
        Number actual=item_literal(e);
        if((!requested || r.size==requested) && !num_compare(actual,old)) {
            ++r.hits;r.chosen=r.size;
        }
    }
    return r;
}
static void item_positions(Node **nodes_in,OmItemFact *rows,int count,unsigned *out) {
    int failed=-1;
    const char *error=om_item_plan(rows,count,out,&failed);
    if(!error) return;
    Node *n=nodes_in[failed];
    location(n);
    if(equal(error,"E_MULTIPLE")) om_fail(error,"같은 값이 여러 곳에 있습니다. --at으로 한 칸을 지정하세요.");
    if(equal(error,"E_INDEX")) om_fail(error,"목록 범위를 벗어난 순번입니다.");
    if(equal(error,"E_PRIOR")) om_fail(error,"지정한 칸의 기존 값이 다릅니다.");
    if(equal(error,"E_MISSING")) om_fail(error,"목록에 기존 값이 없습니다.");
    if(equal(error,"E_SAME")) om_fail(error,"기존 값과 새 값이 같습니다.");
    om_fail(error,"%d번째 요청이 앞에서 선택한 칸과 겹칩니다.",failed+1);
}
static void write_item(Node *n,unsigned position,Number prior,Number value) {
    location(n);
    if(integer_list(n->expr)) {
        unsigned k=0;
        for(Expr *e=n->expr->elements;e;e=e->next_element) {
            if(++k!=position) continue;
            if(num_compare(item_literal(e),prior)) break;
            put_integer(e,value);
            return;
        }
    }
    om_fail("E_PRIOR","정규 패키지에서 확인한 칸과 이전 값이 다릅니다.");
}
static Buffer verified_image(const char *source,const char *path) {
    int sites=0;
    (void)generate_program(source,&sites);
    Buffer image=encode_obc(path);
    reset_document();active_lock=NULL;prepare_commands=NULL;core_function_count=0;obc_proof_work=0;steps=0;
    tool_document_location(path);
    load_obc(image.data,image.length);
    return image;
}
static int portable_replace_item(int argc,wchar_t **argv,int preview) {
    atexit(cleanup);
    int first=preview?4:5,end=first+3;
    const char *expect=NULL;
    if(!preview && argc>=end+2 && !wcscmp(argv[argc-2],L"--expect")) {
        expect=utf8(argv[argc-1]); argc-=2;
    }
    if(argc!=end && (argc!=end+2 || wcscmp(argv[end],L"--at")))
        om_fail("E_ARGUMENT",preview?
            "omnis preview-item 원본.ons 판본 문장UUID 이전정수 새정수 [--at 순번]":
            "omnis replace-item 원본.ons 판본 새파일.ons 문장UUID 이전정수 새정수 [--at 순번] [--expect 검토한새판본]");
    const char *path=utf8(argv[2]),*base=utf8(argv[3]),*out=preview?path:utf8(argv[4]);
    const char *id=utf8(argv[first]),*old=utf8(argv[first+1]),*value=utf8(argv[first+2]);
    open_standalone_checker(NULL,NULL);
    (void)edit_base(path,base);
    Node *n=node_with_id(validate_id(id));
    if(!n) om_fail("E_ID","이 판본에 해당 문장의 고정 번호가 없습니다.");
    location(n);
    unsigned requested=argc>end?item_position(utf8(argv[end+1])):0;
    Number prior=item_integer(old),next=item_integer(value);
    OmItemFact fact=item_facts(n,1,prior,next,requested);
    unsigned at;item_positions(&n,&fact,1,&at);
    write_item(n,at,prior,next);

    /* Round trip ONS1, compile the candidate and verify its actual image.
       No entry point, data argument or file grant is supplied. */
    char *stored=serialize_package();
    reset_document();tool_document_location(out);
    prepare_commands=keep_expression;
    char *source=load_package(stored);
    const char *rev=loaded_revision;
    if(equal(base,rev)) om_fail("E_PATCH","수정 후 판본이 바뀌지 않았습니다.");
    (void)verified_image(source,out);
    if(expect && !equal(expect,rev)) om_fail("E_EXPECT","검토한 새 판본과 계산한 수정본이 다릅니다.");
    if(!preview) save_new_file(out,stored,0);
    printf("{\"revision\":\"%s\",\"id\":\"%s\",\"position\":%u,\"old\":\"%s\",\"new\":\"%s\"}\n",
           rev,id,at,old,value);
    return 0;
}
