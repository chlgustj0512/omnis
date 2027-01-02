/* Only discard the plans when the next input cannot reuse their
   expression and flow indices. Document storage is owned by the caller. */
static inline void reset_planned_input(void) {
    reset_core_input();
    memset(programs,0,sizeof(programs));
    memset(flow_programs,0,sizeof(flow_programs));
    memset(plans,0,sizeof(plans));
}

/* Single-process edit/run path. Generate the same checked portable code as
   build, then decode the actual bytes in memory. No temporary output file,
   shell, or separately implemented expression interpreter. */
static int portable_go(int argc,wchar_t **argv) {
    atexit(cleanup);
#ifdef OMNIS_APP_INPUTS
    int listed=take_input_list(&argc,argv);
#endif
    if(argc<3) om_fail("E_ARGUMENT","omnis go 원본 [함수] [--lock 잠금 --library 패키지] [--arg 값 | --read-file 파일 ...]");
    const char *path=utf8(argv[2]);
    int at=3;
#ifdef OMNIS_TASK_TURNS
    if(!wcscmp(argv[1],L"trace-tasks")) at=task_trace_options(argc,argv);
#endif
    const char *entry=at<argc && wcsncmp(argv[at],L"--",2)?utf8(argv[at++]):NULL;
#ifdef OMNIS_APP_INPUTS
    ExpectedInputs expected={0};
#endif
    if((argc-at)%2) {
#ifdef OMNIS_APP_INPUTS
        /* Let the snapshot parser diagnose an unpaired source or key. */
        app_snapshot_option(argv[argc-1],NULL,argc,&expected);
#endif
#ifdef OMNIS_TASK_TURNS
        if(!wcscmp(argv[argc-1],L"--task-quantum")) om_fail("E_ARGUMENT","차례당 명령 수를 지정하세요.");
#endif
        om_fail("E_ENTRY","함수 입력의 수와 값을 확인하세요.");
    }
    int offsets[MAX_PARAMS],count=0,grants=0,lib_count=0;
    char **libs=om_alloc((size_t)argc*sizeof(*libs));
    const char *lock_path=NULL;
    for(int i=at;i<argc;i+=2) {
#ifdef OMNIS_APP_INPUTS
        if(app_snapshot_option(argv[i],argv[i+1],argc,&expected)) continue;
#endif
        if(!wcscmp(argv[i],L"--lock")&&!lock_path) { lock_path=utf8(argv[i+1]);continue; }
        if(!wcscmp(argv[i],L"--library")) { libs[lib_count++]=utf8(argv[i+1]);continue; }
#ifdef OMNIS_TASK_TURNS
        if(wcscmp(argv[i],L"--read-file")&&wcscmp(argv[i],L"--arg")) {
            if(task_execution_option(utf8(argv[i]),utf8(argv[i+1]),1)) continue;
            om_fail("E_ARGUMENT","지원하는 실행 옵션과 중복 여부를 확인하세요.");
        }
#endif
        if(!wcscmp(argv[i],L"--read-file")) ++grants;
        else if(wcscmp(argv[i],L"--arg")) om_fail("E_ARGUMENT","--lock, --library, --arg, --read-file 옵션을 확인하세요.");
        if(count==MAX_PARAMS) om_fail("E_ENTRY","함수 입력의 수와 값을 확인하세요.");
        offsets[count++]=i;
    }

#ifdef OMNIS_APP_INPUTS
    if(listed) read_input_list(&path,&lock_path,&lib_count,&libs);
#endif
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    int packed=0,sites=0;
#ifdef OMNIS_APP_INPUTS
    /* Without a manifest or key, keep the original single-file diagnostic
       owner set by build_source, including for an unpinned library. */
    if(app_source_count || expected.source) {
        check_input_shape(expected,lock_path);
        check_input_libraries(expected,lock_path,lib_count);
    }
    char *source=build_source(path,&packed,lock_path,lib_count,libs,expected,NULL);
#else
    char *source=standalone_source(path,&packed,lock_path,lib_count,libs);
#endif
#ifdef OMNIS_SOURCE_COMPILER
    /* Keep checked source, arguments and diagnostic owners below the mark.
       Only a one-shot run may retire lowering once it owns the OBC bytes. */
    Allocation *checked=allocations;
    size_t checked_bytes=allocated;
#endif
    (void)generate_program(source,&sites);
    Buffer image=encode_obc(path);
#ifdef OMNIS_APP_INPUTS
    /* From here on, even the source directory must come from the image. */
    clear_review_inputs();
#endif

    /* Type numbers for the source declarations belong to the compiler.
       Re-enter via the ordinary verifier and its independent proof budget. */
    reset_document();
#ifdef OMNIS_SOURCE_COMPILER
    /* Unlink just the completed output buffer. Its payload can contain
       embedded zeroes. No second copy or uncharged staging allocation. */
    tool_document_location(path);
    reset_planned_input();
    core_records=NULL; core_functions=NULL; active_lock=NULL;
    Allocation **link=&allocations;
    while(*link!=checked && (void *)(*link+1)!=image.data) link=&(*link)->next;
    if(*link==checked) om_fail("E_INTERNAL","제작한 실행 파일의 저장 공간을 찾지 못했습니다.");
    Allocation *output=*link;
    *link=output->next;
    release_since(checked,checked_bytes);
    output->next=allocations; allocations=output; allocated+=output->bytes;
#endif
    prepare_commands=NULL;
#ifndef OMNIS_SOURCE_COMPILER
    reset_core_input();
#endif
    tool_document_location(path);
    load_obc(image.data,image.length);
    tool_document_location(path);
    int fn=count?find_callable(entry):find_entry(entry);
    if(functions[fn].params!=count) om_fail("E_ENTRY","시작 함수의 입력 수와 지정한 인자 수가 다릅니다.");
    Expr *literals[MAX_PARAMS]={0};
    int slots[MAX_PARAMS];Value args[MAX_PARAMS]={0};
    for(int i=0;i<count;i++) {
        int offset=offsets[i];
        Type t=functions[fn].inputs[i]->declared;
        slots[i]=i;
        if(!wcscmp(argv[offset],L"--arg")) literals[i]=entry_data(utf8(argv[offset+1]),t);
        else if(types[t].family!=F_FILE_SOURCE)
            om_fail("E_ENTRY","--read-file은 파일.읽기권한 입력에만 전달할 수 있습니다.");
    }
    if(grants) file_begin_inputs();
    for(int i=0;i<count;i++) if(!literals[i])
        args[i]=file_grant(functions[fn].inputs[i]->declared,i,argv[offsets[i]+1]);
    (void)prepare_entry(fn,1,args,literals);
#ifdef OMNIS_TASK_TURNS
    begin_task_trace();
#endif
    Value result=run_prepared_entry(fn,1,count?args:NULL,count?slots:NULL);
    file_end_inputs();
    Buffer out={0};render_value(&out,result,0);
#ifdef OMNIS_TASK_TURNS
    if(task_trace) {
        fputs("{\"event\":\"result\"",stdout);
        trace_execution_result(out.data,0);
        if(fflush(stdout)==EOF||ferror(stdout)) om_fail("E_IO","작업 기록을 출력할 수 없습니다.");
        return 0;
    }
#endif
    if(puts(out.data?out.data:"")==EOF||fflush(stdout)) om_fail("E_IO","실행 결과를 출력할 수 없습니다.");
    return 0;
}
