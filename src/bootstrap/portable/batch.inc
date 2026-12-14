/* A verified image, a list of independent data-only calls, one atomic report.
   Reuse the goal/probe evaluator, including its typed result serialization.
   No effectful images or file grants. No results printed on a failing case. */
static _Noreturn void batch_usage(void) {
    om_fail("E_ARGUMENT","omnis run-many 파일.obc [--expect 파일지문] --case 함수 [--arg 값 ...] [--case 함수 ...]");
}
static int portable_batch(int argc,wchar_t **argv) {
    if(argc<5) batch_usage();
    const char *path=utf8(argv[2]);
    int at=3;
    const char *expected=NULL;
    if(!wcscmp(argv[at],L"--expect")) {
        if(at+2>=argc) batch_usage();
        expected=utf8(argv[at+1]);
        at+=2;
    }
    Probes *batch=om_alloc(sizeof(*batch));
    while(at<argc) {
        if(wcscmp(argv[at++],L"--case")||at>=argc||!*argv[at]||!wcsncmp(argv[at],L"--",2)) batch_usage();
        const wchar_t *entry=argv[at++];
        probe_parse(batch,entry,argc,argv,&at);
        Probe *r=batch->rows+batch->count-1;
        if(r->keep||r->want) batch_usage();
    }
    if(!batch->count) batch_usage();
    tool_document_location(path);
    size_t size;
    const char *image=read_file_bytes(path,ONS_LIMIT,&size);
    const char *hash=revision_hash(image,size);
    if(expected&&!equal(expected,hash))
        om_fail("E_EXPECT","검산할 실행 파일의 지문이 달라졌습니다.");
    open_standalone_checker(NULL,NULL);
    /* The embedded contracts VM already owns this checker instance. */
    load_obc(image,size);
    /* The source effect graph is not carried by an OBC. Only allow images
       whose verified feature set excludes tasks and all resource lifetimes. */
    if(task_types_present()||scope_features_present())
        om_fail("E_BATCH_EFFECT","작업이나 외부 자원을 사용하는 실행 파일은 개별 실행으로 검산하세요.");
    for(int i=0;i<batch->count;++i) {
        Probe *r=batch->rows+i;
        int fn=find_callable(r->entry);
        if(functions[fn].params!=r->argc)
            om_fail("E_ENTRY","%d번째 검산의 입력 수가 맞지 않습니다.",i+1);
    }
    probes_run(batch,0);
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-batch/1\",\"imageSha256\":");json_string(&out,hash);
    append(&out,",\"results\":[");
    for(int i=0;i<batch->count;++i) {
        Probe *r=batch->rows+i;
        if(i) append(&out,",");
        append(&out,"{\"entry\":");json_string(&out,r->entry);
        append(&out,",\"args\":[");
        for(int j=0;j<r->argc;++j) {
            if(j) append(&out,",");
            json_string(&out,r->args[j]);
        }
        append(&out,"],\"type\":");json_string(&out,r->type);
        append(&out,",\"value\":");json_string(&out,r->before);
        append(&out,",\"state\":");json_string(&out,project_hash(r->state));
        append(&out,"}");
    }
    append(&out,"]}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","묶음 실행 결과를 출력하지 못했습니다.");
    return 0;
}
