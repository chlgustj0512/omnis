/* Read-only preflight. Share the verified image runtime with fold jobs.
   There is no data path, output path, or callback execution in this command. */
typedef struct {
    const char *key,*label;
} DriverInput;
static DriverInput driver_input(DriverKind kind,int phase,int slot,int sources) {
    if(!phase) {
        if(kind==DRIVER_ROWS && !slot) return (DriverInput){"header","표 머리글"};
        return (DriverInput){"argument","--arg"};
    }
    if(!slot) return (DriverInput){"state","직전 상태"};
    if(kind==DRIVER_ROWS) return (DriverInput){"row","표 한 행"};
    if(slot<=sources) return (DriverInput){"chunk","파일 조각"};
    if(kind==DRIVER_FILES && slot==2) return (DriverInput){"file-number","파일 순번 (1부터)"};
    return (DriverInput){"last","해당 파일의 마지막 조각 여부"};
}
static const char *driver_phase;
static int driver_contract(int argc,char **argv,wchar_t **wide) {
    static ReviewFailure error;
    int json=argc>=4 && equal(argv[argc-1],"--json");
    if(json) --argc;
    const char *driver=argc>=4?argv[3]:"";
    driver_phase="arguments";
    if(setjmp(error.jump)) {
        task_run->failure=NULL;
        if(!json) fprintf(stderr,"%s:%d [%s] %s: %s\n",error.file,error.line,error.path,error.code,error.message);
        else {
            Buffer out={0};
            append(&out,"{\"format\":\"omnis-driver-contract/1\",\"accepted\":false,\"executed\":false,\"dataOpened\":false");
            optional_property(&out,"driver",driver);
            optional_property(&out,"phase",driver_phase);
            append(&out,",\"error\":{\"code\":"); json_string(&out,error.code);
            optional_property(&out,"message",error.message);
            optional_property(&out,"file",error.file);
            optional_property(&out,"path",error.path);
            optional_property(&out,"id",error.id);
            append(&out,"}}"); puts(out.data);
        }
        return equal(error.code,"E_RESOURCE")?3:2;
    }
    task_run->failure=&error;
    if(argc<4) om_fail("E_ARGUMENT","check-driver 프로그램 명령과 호출할 함수를 지정하세요.");
    DriverKind kind=file_driver(wide[3]);
    if(kind==DRIVER_NONE) om_fail("E_ARGUMENT","파일이나 표 누적, 변환 명령을 지정하세요.");
    int direct=argc>4&&stream_result_form(kind,wide[4]);
    char separator=argc>4?stream_separator(kind,wide[4]):0;
    int names=direct||separator?5:4,nentries=direct?1:3;
    int arg=names+nentries,sources=direct?0:1;
    if(argc<arg || (argc-arg)%2)
        om_fail("E_ARGUMENT","check-driver 프로그램 명령 (시작 누적 완료 [--stream-inputs 원본수] | --result 함수 | --csv 또는 --tsv 시작 처리 완료) [--arg 값 ...] [--json]");
    if(!direct&&!separator&&stream_driver(kind)&&argc>arg&&equal(argv[arg],"--stream-inputs")) {
        const char *value=argv[arg+1];
        size_t n=strlen(value);
        if(!n||n>2||value[0]=='0'||strspn(value,"0123456789")!=n)
            om_fail("E_ARGUMENT","변환 원본 수는 양의 정수로 지정하세요.");
        sources=atoi(value);
        arg+=2;
    }
    int count=(argc-arg)/2,first=kind==DRIVER_ROWS||separator;
    if(count>MAX_PARAMS-first || (count && kind==DRIVER_FILES))
        om_fail("E_ARGUMENT","시작 함수에 직접 전달할 입력 수를 확인하세요.");
    for(int k=0;k<count;k++) if(!equal(argv[arg+2*k],"--arg"))
        om_fail("E_ARGUMENT","직접 전달하는 값마다 --arg를 지정하세요. 데이터 파일은 열지 않습니다.");
    driver_phase="program";
    const char *path=argv[2];
    tool_document_location(path);
    if(kind==DRIVER_ROWS||kind==DRIVER_FILES) {
        const wchar_t *ext=wcsrchr(wide[2],L'.');
        if(!ext||_wcsicmp(ext,L".obc")) om_fail("E_ARGUMENT","실행이나 검사에는 빌드한 .obc 파일을 지정하세요.");
    }
    size_t bytes;
    char *data=read_file_bytes(path,ONS_LIMIT,&bytes);
    int packed=0;
    if(obc_input(path,data,bytes)) load_obc(data,bytes);
    else {
        if(stream_driver(kind)) om_fail("E_STREAM_PROGRAM","빌드된 프로그램이 필요합니다.");
        check_text_document(source_text(data,bytes),&packed);
        compile_core(-1);
    }
    driver_phase="selection";
    int entries[3];
    entries[0]=kind==DRIVER_FILE?fold_file_entry(argv[names],count):
               kind==DRIVER_FILES?find_entry(argv[names]):find_callable(argv[names]);
    for(int k=1;k<nentries;k++) entries[k]=find_callable(argv[names+k]);
    driver_phase="signature";
    Type output=TY_NONE;
    int selective=0;
    switch(kind) {
        case DRIVER_FILE: fold_file_signature(entries); break;
        case DRIVER_FILES: fold_files_signature(entries); break;
        case DRIVER_ROWS: (void)fold_rows_signature(entries,count+first); break;
        case STREAM_PLAN: case STREAM_SAVE: case STREAM_VERIFY:
            output=stream_signature(entries,count,sources,separator!=0,&selective); break;
        case DRIVER_NONE: om_fail("E_INTERNAL","실행 명령을 확인하지 못했습니다.");
    }
    driver_phase="effects";
    fold_require_pure(entries,nentries);
    driver_phase="arguments";
    for(int k=0;k<count;k++)
        (void)entry_data(argv[arg+2*k+1],functions[entries[0]].inputs[k+first]->declared);
    task_run->failure=NULL;
    Buffer out={0};
    if(json) {
        append(&out,"{\"format\":\"omnis-driver-contract/1\",\"accepted\":true,\"executed\":false,\"dataOpened\":false,\"phase\":\"ready\"");
        optional_property(&out,"driver",driver);
        optional_property(&out,"programSha256",revision_hash(data,bytes));
        if(output!=TY_NONE) optional_property(&out,"streamOutput",types[output].spelling);
        if(separator) optional_property(&out,"streamRows",separator==','?"csv":"tsv");
        if(selective) optional_property(&out,"streamOrder","selected");
        if(sources!=1) {
            char buf[48]; snprintf(buf,sizeof(buf),",\"streamInputs\":%d",sources); append(&out,buf);
        }
        if(packed) {
            optional_property(&out,"packageId",package_id);
            optional_property(&out,"revision",loaded_revision);
        }
        if(!first&&!direct) {
            char buf[48]; snprintf(buf,sizeof(buf),",\"chunkBytes\":%u",FOLD_CHUNK_BYTES); append(&out,buf);
        }
        append(&out,",\"entries\":[");
    } else {
        printf("%s · 호출 형식과 입력 검사 통과 (데이터를 열거나 함수를 실행하지 않음)\n",driver);
        if(output!=TY_NONE) printf("출력 자료형 · %s\n",types[output].spelling);
        if(selective) puts("1번부터 한 원본씩 읽습니다. 다음 번호는 결과의 셋째 칸으로 지정하고 모두 읽은 뒤 0을 반환하세요.");
    }
    const char *const roles[]={direct?"result":"start","step","finish"};
    const char *const labels[]={direct?"결과":"시작","처리","완료"};
    for(int k=0;k<nentries;k++) {
        Function *fn=functions+entries[k];
        if(json) {
            append(&out,k?",{\"role\":" : "{\"role\":"); json_string(&out,roles[k]);
            optional_property(&out,"name",fn->node->name);
            optional_property(&out,"module",fn->node->module);
            optional_property(&out,"functionId",fn->node->id);
            optional_property(&out,"result",types[fn->result].spelling);
            append(&out,",\"inputs\":[");
        } else printf("%s · %s → %s\n",labels[k],argv[names+k],types[fn->result].spelling);
        for(int i=0;i<fn->params;i++) {
            Node *n=fn->inputs[i];
            DriverInput from=driver_input(separator?DRIVER_ROWS:kind,k,i,sources);
            if(selective&&k==1&&i>=1&&i<=sources)
                from=(DriverInput){"selected-chunk","이번 원본의 조각, 다른 칸은 없음"};
            if(json) {
                char buf[36]; snprintf(buf,sizeof(buf),"%s{\"slot\":%d",i?",":"",i);
                append(&out,buf);
                optional_property(&out,"name",n->name);
                optional_property(&out,"id",n->id);
                optional_property(&out,"type",types[n->declared].spelling);
                optional_property(&out,"provider",from.key);
                append(&out,"}");
            } else printf("  %d. %s → %s %s\n",i+1,from.label,n->name?n->name:"",types[n->declared].spelling);
        }
        if(json) append(&out,"]}");
    }
    if(json) { append(&out,"]}"); puts(out.data); }
    return 0;
}
