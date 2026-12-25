/* A numeric path belongs to one file. Do not reinterpret it as a
   package path or take the first match in a concatenated document. */
#define OM_READERS_USAGE "omnis review-readers 첫원문 [함수ID | 구조번호 --app-file 파일명] [--source 추가원문 ...] [--lock 잠금 --library 패키지 ...] [--expect-inputs inputKey] (단일 원문은 구조번호와 --app-file 지정)\nomnis review-readers --inputs 목록 [함수ID | 구조번호 --app-file 파일명] [--expect-inputs inputKey]"

static Node *app_reader_selection(const char *selector,const char *file) {
    if(!selector) return NULL;
    const char *id=strlen(selector)==36?validate_id(selector):NULL;
    if(!id&&!file)
        om_fail("E_ID","여러 원문의 구조번호에는 --app-file 파일명이 필요합니다. 고정 ID로도 선택할 수 있습니다.");
    Node *selected=NULL;
    for(int i=0;i<node_count;i++) {
        Node *n=nodes[i];
        if(file&&(n->unit||!equal(obc_basename(n->filename),file))) continue;
        if(id?(!n->id||!equal(n->id,id)):!equal(n->path_text,selector)) continue;
        if(selected) om_fail("E_ID","선택한 선언이 여러 곳에 있습니다.");
        selected=n;
    }
    if(!selected) om_fail("E_ID","검토할 함수의 원문 파일명과 구조번호 또는 고정 ID를 확인하세요.");
    return selected;
}

static int app_reader_review(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    atexit(cleanup);
    int listed=take_input_list(&argc,argv);
    const char *path=utf8(argv[2]),*selector=NULL,*file=NULL,*lock=NULL;
    ExpectedInputs expected={0};
    int count=0,packed=0;
    char **libs=om_alloc((size_t)argc*sizeof(*libs));
    for(int i=3;i<argc;i++) {
        const wchar_t *arg=argv[i];
        if(wcsncmp(arg,L"--",2)) {
            if(selector||!*arg) om_fail("E_ARGUMENT",OM_READERS_USAGE);
            selector=utf8(arg);
            continue;
        }
        if(!wcscmp(arg,L"--recheck-libraries")&&!recheck_libraries) {
            recheck_libraries=1;
            continue;
        }
        if(++i>=argc||!*argv[i]||!wcsncmp(argv[i],L"--",2)) om_fail("E_ARGUMENT",OM_READERS_USAGE);
        if(app_snapshot_option(arg,argv[i],argc,&expected)) continue;
        char *value=utf8(argv[i]);
        if(!wcscmp(arg,L"--app-file")&&!file) file=value;
        else if(!wcscmp(arg,L"--lock")&&!lock) lock=value;
        else if(!wcscmp(arg,L"--library")) libs[count++]=value;
        else om_fail("E_ARGUMENT",OM_READERS_USAGE);
    }
    if(listed) read_input_list(&path,&lock,&count,&libs);
    if((!listed&&!app_source_count&&!lock&&!file)||(file&&!selector)) om_fail("E_ARGUMENT",OM_READERS_USAGE);
    check_input_shape(expected,lock);
    check_input_libraries(expected,lock,count);
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    AppManifest report={.list_files=1};
    (void)build_source(path,&packed,lock,count,libs,expected,&report);
    tool_document_location(path);
    Node *focus=app_reader_selection(selector,file);

    /* Unit zero covers the whole manifest. Its first file alone would
       not identify this application. Library units follow linker order. */
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-app-readers/1\"");
    optional_property(&out,"inputKey",report.key);
    append(&out,",\"sources\":["); append(&out,report.files.data); append(&out,"]");
    optional_property(&out,"lockSha256",report.lock_hash);
    append(&out,",\"units\":[{\"kind\":\"consumer\"}");
    if(lock) for(int unit=1;unit<=active_lock->units;unit++) {
        Library *lib=active_lock->libs+unit;
        append(&out,",{\"kind\":\"package\"");
        optional_property(&out,"packageId",lib->id);
        optional_property(&out,"revision",lib->revision);
        append(&out,"}");
    }
    append(&out,"],");
    return write_reader_review(&out,focus);
}
