/* Each synchronous callback is an ordinary bounded computation. Only progress
   through one open, write-excluded disk file can trigger another update. */
enum { FOLD_CHUNK_BYTES=512 };

static void fold_require_pure(const int *entries,int entry_count) {
    unsigned char *seen=om_alloc((size_t)function_count);
    int *queue=om_alloc((size_t)function_count*sizeof(*queue));
    int count=0;
    for(int k=0;k<entry_count;++k) if(!seen[entries[k]]) {
        seen[entries[k]]=1; queue[count++]=entries[k];
    }
    for(int n=0;n<count;++n) {
        CoreFunction *f=&core_functions[queue[n]];
        for(int pc=0;pc<f->count;++pc) {
            CoreInst *i=&f->code[pc];
            if(i->op==IR_CALL&&!seen[i->a]) { seen[i->a]=1; queue[count++]=i->a; }
            if(i->op>=IR_START&&i->op!=IR_CHUNK_LENGTH&&i->op!=IR_CHUNK_AT&&
               i->op!=IR_FILE_CODE&&i->op!=IR_FILE_OS_CODE)
                om_fail("E_FOLD_EFFECT","누적 함수는 전달받은 값과 조각만 처리할 수 있습니다.");
        }
    }
}

static Value fold_call(int entry,const Value *values) {
    static const int slots[]={0,1};
    steps=0; obc_dispatches=0;
    return run_core_args(entry,values,slots);
}

static int fold_file(char **argv,const wchar_t *path,int require_ok) {
    int package=0;
    tool_document_location(argv[2]);
    size_t size; char *program=read_file_bytes(argv[2],ONS_LIMIT,&size);
    if(obc_input(argv[2],program,size)) load_obc(program,size);
    else { check_text_document(source_text(program,size),&package); compile_core(-1); }
    int entries[]={find_entry(argv[3]),find_callable(argv[4]),find_callable(argv[5])};
    Function *step=&functions[entries[1]],*end=&functions[entries[2]];
    Type state=functions[entries[0]].result;
    if(step->params!=2||end->params!=1||step->inputs[0]->declared!=state||end->inputs[0]->declared!=state||
       types[step->inputs[1]->declared].family!=F_FILE_CHUNK||types[step->result].family!=F_RESULT||
       types[step->result].first!=state||types[end->result].family!=F_RESULT||types[end->result].second!=types[step->result].second)
        om_fail("E_FOLD_TYPE","시작() → 상태, 누적(상태,파일.바이트조각) → 결과<상태,오류>, 완료(상태) → 결과<값,오류>가 필요합니다.");
    fold_require_pure(entries,3);
    /* Normal file grants permit writers. This operation needs a single stable
       byte sequence and therefore acquires its own read-only share. */
    if(atexit(file_exit_grants)) om_fail("E_FILE_GRANT","파일 종료 처리를 준비할 수 없습니다.");
    HANDLE file=file_open_grant(0,path,FILE_SHARE_READ);
    LARGE_INTEGER length;
    if(!GetFileSizeEx(file,&length)||length.QuadPart<0)
        om_fail("E_FILE_GRANT","누적 입력에는 크기가 있는 일반 파일을 지정하세요.");
    uint64_t total=(uint64_t)length.QuadPart,offset=0,chunks=0;
#ifdef OMNIS_FOLD_BUDGET
    om_memory_begin(); /* One execution budget for start, all chunks and finish. */
#endif
    gc_begin();
    Value args[2]={0},answer={0};
    GcRoot keep;
    gc_push(&keep,args,2);
    args[0]=fold_call(entries[0],NULL);
    while(offset<total) {
        DWORD wanted=(DWORD)(total-offset<FOLD_CHUNK_BYTES?total-offset:FOLD_CHUNK_BYTES);
        char *data=om_alloc(wanted);
        DWORD used=0;
        while(used<wanted) {
            DWORD got=0;
            if(!ReadFile(file,data+used,wanted-used,&got,NULL))
                om_fail("E_FILE_READ","누적 입력을 읽지 못했습니다 (Win32 %lu).",GetLastError());
            if(!got) om_fail("E_FILE_READ","검사한 파일 크기보다 먼저 끝에 도달했습니다.");
            used+=got;
        }
        args[1]=(Value){.type=step->inputs[1]->declared,.text=data,.length=wanted};
        answer=fold_call(entries[1],args);
        offset+=wanted; ++chunks;
        if(answer.tag==V_ERR) {
            answer.type=end->result; /* The error payload has the identical type. */
            break;
        }
        core_require(answer.tag==V_OK);
        args[0]=unwrap(answer);
        args[1]=(Value){0};
    }
    int completed=answer.tag!=V_ERR;
    if(completed) answer=fold_call(entries[2],args);
    gc_pop(&keep);
    DWORD error=file_release_grants();
    if(error) om_fail("E_FILE_GRANT_CLOSE","누적 입력을 닫지 못했습니다 (Win32 %lu).",error);
    Buffer out={0},scalar={0};
    result_tree_node(&out,&scalar,answer,package,0);
    printf("{\"format\":\"omnis-fold-file/1\",\"phase\":\"%s\",\"bytesRead\":%llu,\"chunks\":%llu,\"root\":%s}\n",
           completed?"finish":"step",(unsigned long long)offset,(unsigned long long)chunks,out.data);
    return require_ok&&answer.tag==V_ERR;
}
