/* Link once. Read every document's dimension declarations in its own
   identifier namespace, then solve the entire checked call graph together. */
static void project_unit_usage(void) {
    om_fail("E_ARGUMENT","omnis project-units 앱 --lock 잠금 --library 꾸러미 ... (--template 새앱단위표 | --app 앱단위표 --check 꾸러미단위표 ...)");
}
static void project_unit_scope(UnitCheck *part,UnitCheck *all,int unit) {
    memset(part,0,sizeof(*part));
    part->bases=all->bases;
    memcpy(part->base,all->base,sizeof(part->base));
    for(int i=0;i<all->count;i++) {
        UnitSite s=all->sites[i];
        if(s.node->unit==unit) {
            part->sites[part->count++]=s;
            if(s.variable>=0) part->vars++;
        }
    }
    /* For a report the count describes this part. For a contract the
       unknowns are local until merged and the array starts empty. */
}
static int portable_project_units(int argc,wchar_t **argv) {
    if(argc<9 || !(argc%2)) project_unit_usage();
    const char *source=utf8(argv[2]),*lock=NULL,*app=NULL,*sample=NULL;
    char **libs=om_alloc(sizeof(*libs)*(size_t)argc);
    const char **files=om_alloc(sizeof(*files)*(size_t)argc);
    int count=0,tables=0;
    for(int i=3;i<argc;i+=2) {
        const wchar_t *key=argv[i];
        char *val=utf8(argv[i+1]);
        if(!*val) project_unit_usage();
        if(!wcscmp(key,L"--lock")&&!lock) lock=val;
        else if(!wcscmp(key,L"--library")) libs[count++]=val;
        else if(!wcscmp(key,L"--check")) files[++tables]=val;
        else if(!wcscmp(key,L"--app")&&!app) app=val;
        else if(!wcscmp(key,L"--template")&&!sample) sample=val;
        else project_unit_usage();
    }
    if(!lock||!count||(sample?(app||tables):(!app||count!=tables))) project_unit_usage();
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    int packed=0;
    char *src=standalone_source(source,&packed,lock,count,libs);
    ImportLock *links=active_lock;
    const char *revision=revision_hash(src,strlen(src));
    /* Unpinned consumer paths are private to the exact source revision.
       Never publish them as UUIDs, and never modify the input document. */
    for(int i=0;i<node_count;i++) if(!nodes[i]->unit&&!nodes[i]->id)
        nodes[i]->id=join_text("app-",nodes[i]->path_text,"");
    steps=0;
    UnitCheck *all=om_alloc(sizeof(*all)),*part=om_alloc(sizeof(*part));
    all->zero=num_literal("0");all->one=num_literal("1");
    unit_walk(all,1);
    package_id="app";loaded_revision=revision;
    if(sample) {
        project_unit_scope(part,all,0);
        unit_template(part,sample);return 0;
    }
    files[0]=app;
    char **raw=om_alloc(sizeof(*raw)*(size_t)(count+1));
    const char **digests=om_alloc(sizeof(*digests)*(size_t)(count+1));
    const char **by_unit=om_alloc(sizeof(*by_unit)*(size_t)(count+1));
    for(int i=0;i<=count;i++) {
        tool_document_location(files[i]);
        char *s=read_source(files[i]);
        if(source_has_bom) om_fail("E_UNIT_SYNTAX","단위표 앞의 UTF-8 표식을 제거하세요.");
        int u=0;
        if(i) {
            /* Inspect only a scratch copy of the header. unit_read repeats
               the full syntax and revision checks on the original buffer. */
            char *copy=om_copy(s,strlen(s)),*id=NULL;
            while(*copy&&!id) {
                char *line=copy;
                while(*copy&&*copy!='\n') copy++;
                if(*copy) *copy++=0;
                char *head=unit_field(&line);
                if(!head) continue;
                if(!equal(head,"omnis-units/1")||!(id=unit_field(&line))) unit_syntax();
            }
            if(!id) unit_syntax();
            for(u=1;u<=count&&!equal(links->libs[u].id,id);u++) {}
            if(u>count) om_fail("E_UNIT_STALE","잠금에 없는 꾸러미 단위표입니다.");
        }
        if(raw[u]) om_fail("E_UNIT_DUPLICATE","같은 꾸러미의 단위표가 두 번 지정됐습니다.");
        raw[u]=s;by_unit[u]=files[i];digests[u]=revision_hash(s,strlen(s));
    }
    /* Visit in lock order even if the caller permutes the command line. */
    for(int u=0;u<=count;u++) {
        tool_document_location(by_unit[u]);
        if(u) {package_id=links->libs[u].id;loaded_revision=links->libs[u].revision;}
        project_unit_scope(part,all,u);
        unit_read(part,raw[u]);
        all->bases=part->bases;memcpy(all->base,part->base,sizeof(all->base));
        int j=0;
        for(int i=0;i<all->count;i++) {
            UnitSite *s=all->sites+i;
            if(s->node->unit!=u) continue;
            *s=part->sites[j++];
            if(s->variable>=0) {
                if(all->vars==U_VARS) unit_limit();
                s->variable=all->vars;
                all->unknown[all->vars++]=s;
            }
        }
    }
    all->width=all->bases+all->vars;
    tool_document_location(source);
    unit_walk(all,0);unit_solve(all);
    Buffer b={0};
    append(&b,"{\"format\":\"omnis-project-units/1\",\"lock\":");
    json_string(&b,revision_hash(links->text,strlen(links->text)));
    append(&b,",\"documents\":[");
    for(int u=0;u<=count;u++) {
        package_id=u?links->libs[u].id:"app";
        loaded_revision=u?links->libs[u].revision:revision;
        project_unit_scope(part,all,u);
        Buffer report=unit_report(part,digests[u]);
        if(u) append(&b,",");
        append(&b,report.data);
    }
    append(&b,"]}");
    if(puts(b.data)==EOF||fflush(stdout)) om_fail("E_IO","프로젝트 단위 검사 결과를 출력하지 못했습니다.");
    return 0;
}
