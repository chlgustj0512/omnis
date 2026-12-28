/* A bound list of explicit read grants, one pure reducer, one new UTF-8 file.
   No callback receives a host path or chooses where to publish. Even an empty
   file supplies exactly one final chunk, so boundaries cannot disappear. */
static void fold_files_signature(const int *entries) {
    Function *step=&functions[entries[1]],*end=&functions[entries[2]];
    Type state=functions[entries[0]].result;
    if(step->params!=4||end->params!=1||step->inputs[0]->declared!=state||end->inputs[0]->declared!=state||
       types[step->inputs[1]->declared].family!=F_FILE_CHUNK||
       step->inputs[2]->declared!=TY_INTEGER||step->inputs[3]->declared!=TY_BOOLEAN||
       types[step->result].family!=F_RESULT||types[step->result].first!=state||types[step->result].second!=TY_TEXT||
       types[end->result].family!=F_RESULT||types[end->result].first!=TY_TEXT||types[end->result].second!=TY_TEXT)
        om_fail("E_FOLD_TYPE","누적(상태,파일.바이트조각,정수,판정)은 결과<상태,글자>, 완료(상태)는 결과<글자,글자>여야 합니다.");
}

static int fold_files(int argc,char **argv,wchar_t **wide_args) {
    if(argc<10||argc%2||!equal(argv[argc-2],"--write-text")||!argv[argc-1][0])
        om_fail("E_ARGUMENT","fold-files 프로그램 시작 누적 완료 --read-file 파일 ... --write-text 새파일");
    int count=(argc-8)/2;
    if(count>MAX_FILE_GRANTS) om_fail("E_ARGUMENT","입력 파일 수가 한도를 넘었습니다.");
    for(int i=0;i<count;++i)
        if(!equal(argv[6+2*i],"--read-file")||!argv[7+2*i][0])
            om_fail("E_ARGUMENT","입력마다 --read-file과 파일 이름이 필요합니다.");
    tool_document_location(argv[2]);
    size_t size; int package=0;
    char *program=read_file_bytes(argv[2],ONS_LIMIT,&size);
    if(obc_input(argv[2],program,size)) load_obc(program,size);
    else { check_text_document(source_text(program,size),&package); compile_core(-1); }
    int entries[]={find_entry(argv[3]),find_callable(argv[4]),find_callable(argv[5])};
    Function *step=&functions[entries[1]];
    fold_files_signature(entries);
    fold_require_pure(entries,3);
    if(atexit(file_exit_grants)) om_fail("E_FILE_GRANT","파일 종료 처리를 준비할 수 없습니다.");
    uint64_t lengths[MAX_FILE_GRANTS],total=0,chunks=0;
    for(int i=0;i<count;++i) {
        HANDLE file=file_open_grant(i,wide_args[7+2*i],FILE_SHARE_READ);
        LARGE_INTEGER length;
        if(!GetFileSizeEx(file,&length)||length.QuadPart<0||(uint64_t)length.QuadPart>UINT64_MAX-total)
            om_fail("E_FILE_GRANT","파일 크기 합계를 확인할 수 없습니다.");
        lengths[i]=(uint64_t)length.QuadPart;
        total+=lengths[i];
    }
    fold_begin();
    Value args[4]={0},answer={0}; GcRoot keep;
    gc_push(&keep,args,4);
    args[0]=fold_call(entries[0],NULL);
    unsigned long long read_total=0;
    int index=0;
    for(;index<count;++index) {
        uint64_t left=lengths[index];
        args[2]=(Value){.type=TY_INTEGER,.number={.word=1,.sign=1,.n=(unsigned)index+1,.d=1}};
        do {
            DWORD wanted=(DWORD)(left<FOLD_CHUNK_BYTES?left:FOLD_CHUNK_BYTES);
            fold_entry_room(entries[1],wanted?wanted:1);
            char *data=om_alloc(wanted?wanted:1);
            for(DWORD used=0;used<wanted;) {
                DWORD got=0;
                if(!ReadFile(host_files.grants[index],data+used,wanted-used,&got,NULL)||!got)
                    om_fail("E_FILE_READ","%d번째 파일의 본문이 예상보다 짧거나 읽을 수 없습니다.",index+1);
                used+=got;
            }
            left-=wanted; read_total+=wanted; ++chunks;
            args[1]=(Value){.type=step->inputs[1]->declared,.text=data,.length=wanted};
            args[3]=(Value){.type=TY_BOOLEAN,.boolean=left==0};
            answer=fold_call_slots(entries[1],args,(int[]){0,1,2,3});
            if(answer.tag==V_ERR) break;
            core_require(answer.tag==V_OK);
            args[0]=unwrap(answer); args[1]=(Value){0};
        } while(left);
        if(answer.tag==V_ERR) break;
    }
    if(index==count) {
        fold_entry_room(entries[2],0);
        answer=fold_call(entries[2],args);
    }
    gc_pop(&keep);
    fold_collect_result(answer);
    DWORD failure=file_release_grants();
    if(failure) om_fail("E_FILE_GRANT_CLOSE","파일을 닫지 못했습니다 (Win32 %lu).",failure);
    if(answer.tag==V_ERR) {
        Buffer err={0};json_string(&err,unwrap(answer).text);
        printf("{\"format\":\"omnis-fold-files/1\",\"phase\":\"%s\",\"file\":%d,\"bytesRead\":%llu,\"error\":%s}\n",
               index==count?"finish":"step",index==count?0:index+1,read_total,err.data);
        return 1;
    }
    core_require(answer.tag==V_OK&&read_total==total);
    Value text=unwrap(answer);
    unsigned len=text_bytes(text);
    const char *sha=revision_hash(text.text,len);
    publish_bytes(argv[argc-1],text.text,len,0,0);
    printf("{\"format\":\"omnis-fold-files/1\",\"phase\":\"finish\",\"files\":%d,\"bytesRead\":%llu,"
           "\"chunks\":%llu,\"bytesWritten\":%u,\"sha256\":\"%s\"}\n",count,read_total,(unsigned long long)chunks,len,sha);
    return 0;
}
