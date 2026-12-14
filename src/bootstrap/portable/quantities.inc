/* Optional, read-only projection. Resolve two independently dimensioned
   integer inputs of one function. No execution of the target program. */
extern const char *om_quantity_code(size_t *);
static void quantity_bad(void) {
    om_fail("E_QUANTITY_WORDS","이름표에 서로 다른 두 입력의 고정 ID, 단위, 겹치지 않는 이름을 차례로 적으세요.");
}
static int quantity_base(UnitCheck *u,UnitSite *s) {
    int at=-1;
    for(int i=0;i<u->bases;i++) if(s->powers[i]) {
        if(s->powers[i]!=1 || at>=0) quantity_bad();
        at=i;
    }
    if(at<0) quantity_bad();
    return at;
}
static int quantity_decide(const char *path,Buffer *data,Buffer *out) {
    reset_document();
    prepare_commands=NULL;core_function_count=0;obc_proof_work=0;steps=0;
    tool_document_location(path);
    size_t bytes;
    const char *image=om_quantity_code(&bytes);
    load_obc(image,bytes);
    append(out,",\"engine\":");json_string(out,revision_hash(image,bytes));
    int fn=find_callable("수량::결정");
    if(functions[fn].params!=3) quantity_bad();
    Expr *literals[MAX_PARAMS]={0};
    int slots[MAX_PARAMS];Value args[MAX_PARAMS]={0};
    for(int i=0;i<3;i++) {
        slots[i]=i;
        literals[i]=entry_data(data[i].data,functions[fn].inputs[i]->declared);
    }
    (void)prepare_entry(fn,1,args,literals);
    Value result=run_prepared_entry(fn,1,args,slots);
    Buffer b={0};render_value(&b,result,0);
    if(b.length!=1||b.data[0]<'0'||b.data[0]>'6') quantity_bad();
    return b.data[0]-'0';
}
static int portable_quantities(int argc,wchar_t **argv) {
    if((argc!=9&&argc!=11)||wcscmp(argv[3],L"--check")||wcscmp(argv[5],L"--words")||
       wcscmp(argv[7],L"--basis")||(argc==11&&wcscmp(argv[9],L"--expect")))
        om_fail("E_ARGUMENT","omnis quantities 꾸러미.ons --check 단위표 --words 이름표 --basis 적용구절 [--expect 이름표지문]");
    const char *path=utf8(argv[2]),*contract=utf8(argv[4]),*dict=utf8(argv[6]),*phrase=utf8(argv[8]);
    if(!*phrase||strlen(phrase)>1536||!equal(identifier(phrase),phrase)) quantity_bad();
    for(const char *s=phrase;*s;s++) if((unsigned char)*s<32) quantity_bad();
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    int packed=0;
    (void)standalone_source(path,&packed,NULL,0,NULL);
    if(!packed||!package_id||!loaded_revision) om_fail("E_UNIT_PACKAGE","정규 .ons 꾸러미가 필요합니다.");
    steps=0;
    UnitCheck *u=om_alloc(sizeof(*u));
    u->one=num_literal("1");u->zero=num_literal("0");
    unit_walk(u,1);
    tool_document_location(contract);
    char *raw=read_source(contract);
    const char *digest=revision_hash(raw,strlen(raw));
    unit_read(u,raw);unit_walk(u,0);unit_solve(u);
    tool_document_location(dict);
    char *p=read_source(dict);
    const char *words=revision_hash(p,strlen(p));
    if(argc==11&&!equal(utf8(argv[10]),words)) om_fail("E_QUANTITY_STALE","이름표 지문이 다릅니다.");
    const char *ids[16];int used=0,rows=0,base[2]={0};
    Node *fn=NULL,*next=NULL;
    Buffer data[3]={0},out={0},hits[5]={0};
    json_string(data,phrase);
    append(&out,"{\"format\":\"omnis-quantities/1\",\"package\":");json_string(&out,package_id);
    append(&out,",\"revision\":");json_string(&out,loaded_revision);
    append(&out,",\"contract\":");json_string(&out,digest);
    append(&out,",\"dictionary\":");json_string(&out,words);
    append(&out,",\"basis\":");json_string(&out,phrase);
    append(&out,",\"axes\":[");
    while(*p) {
        char *line=p;
        while(*p&&*p!='\n') p++;
        if(*p) *p++=0;
        char *key=unit_field(&line);
        if(!key) continue;
        char *unit=unit_field(&line);
        if(!unit) quantity_bad();
        if(!rows) {
            char *rev=unit_field(&line);
            char *hash=unit_field(&line);
            if(!equal(key,"omnis-quantities/1")||!rev||!hash||unit_field(&line)) quantity_bad();
            if(!equal(unit,package_id)||!equal(rev,loaded_revision)||!equal(hash,digest))
                om_fail("E_QUANTITY_STALE","이름표의 꾸러미·판본·단위표 지문이 다릅니다.");
            rows++;continue;
        }
        if(rows>2) quantity_bad();
        UnitSite *s=unit_find(u,key,"-");
        if(rows==1) {fn=unit_owner(s->node);next=fn->child;}
        while(next&&next->kind!=K_INPUT) next=next->next;
        if(!next||next!=s->node||next->declared!=TY_INTEGER) quantity_bad();
        next=next->next;
        base[rows-1]=quantity_base(u,s);
        if(!equal(unit,u->base[base[rows-1]])) quantity_bad();
        if(rows==2) append(&out,",");
        append(&out,"{\"id\":");json_string(&out,key);
        append(&out,",\"name\":");json_string(&out,s->node->name);
        append(&out,",\"unit\":");json_string(&out,unit);
        append(&data[rows],"[");
        int count=0;
        for(char *w=unit;w;w=unit_field(&line)) {
            if(count>=8||strlen(w)>96||!equal(identifier(w),w)) quantity_bad();
            for(wchar_t *it=wide(w);*it;it++)
                if(!((*it>=L'a'&&*it<=L'z')||(*it>=L'A'&&*it<=L'Z')||(*it>=0xac00&&*it<=0xd7a3))) quantity_bad();
            for(int j=0;j<used;j++) if(equal(ids[j],w)) quantity_bad();
            ids[used++]=w;
            if(count++) append(&data[rows],",");
            json_string(&data[rows],w);
        }
        append(&data[rows],"]");
        append(&out,",\"words\":");append(&out,data[rows].data);append(&out,"}");
        rows++;
    }
    if(rows!=3||base[0]==base[1]) quantity_bad();
    for(;next;next=next->next) if(next->kind==K_INPUT) quantity_bad();
    Node *result=unit_result(fn);
    if(result->declared!=TY_INTEGER) quantity_bad();
    UnitSite *ret=unit_find(u,result->id,"-");
    int currency=quantity_base(u,ret);
    if(currency==base[0]||currency==base[1]) quantity_bad();
    append(&out,"],\"output\":");json_string(&out,u->base[currency]);
    append(&out,",\"functionId\":");json_string(&out,fn->id);
    for(int i=0;i<u->count;i++) {
        UnitSite *s=u->sites+i;
        if(!s->atom||unit_owner(s->node)!=fn||!integer_atom(s->atom)) continue;
        for(int k=1;k<=4;k++) {
            int want[U_BASES]={0};want[currency]=1;
            if((k-1)&1) want[base[0]]=-1;
            if((k-1)&2) want[base[1]]=-1;
            if(memcmp(want,s->powers,sizeof(want))) continue;
            Buffer *h=hits+k;
            if(h->length) append(h,",");
            append(h,"{\"id\":");json_string(h,s->node->id);
            append(h,",\"path\":");json_string(h,s->path);
            append(h,",\"value\":");json_string(h,unit_value(s->atom));append(h,"}");
        }
    }
    /* All references into the application are serialized before VM reset. */
    int code=quantity_decide(dict,data,&out);
    int rule=code>4?code-3:code;
    append(&out,",\"rule\":");integer_text(&out,rule);
    append(&out,",\"excluded\":");integer_text(&out,code==5?2:code==6?1:0);
    append(&out,",\"candidates\":[");
    if(hits[rule].length) append(&out,hits[rule].data);
    append(&out,"]}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","수량 근거를 출력할 수 없습니다.");
    return 0;
}
