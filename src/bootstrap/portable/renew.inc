/* Native file/CLI adapter. The recipe, file list and transformations live
   in Omnis. A fresh invocation of this exact executable isolates each VM.
   No shell, executable search, foreign tool or command from a file. */
#define RENEW_IMAGES 7
static const char *const renew_names[RENEW_IMAGES]={
    "첫조립.obc","조립.omni","조립.obc","generator.omni","generator.obc","contracts.omni","contracts.obc"
};
typedef struct {
    const char *dir,*file[RENEW_IMAGES];
    const wchar_t *created[RENEW_IMAGES],*folder;
    int owned;
} RenewStage;
static RenewStage renew_first,renew_again;
typedef struct { const char *name,*path; HANDLE file; const wchar_t *actual; } RenewSource;
static RenewSource renew_sources[3*MAX_FILE_GRANTS+1];
static int renew_count,renew_pass;
#ifdef OMNIS_SOURCE_COMPILER
static int renew_direct;
#define RENEW_USAGE "omnis rebuild 원본폴더 새폴더 [--sources] [--using 이전폴더]"
#else
#define renew_direct 0
#define RENEW_USAGE "omnis rebuild 원본폴더 새폴더 [--using 이전폴더]"
#endif
static const char *renew_root,*renew_exe;
static const wchar_t *renew_root_final;
static HANDLE renew_home;

static int renew_remove(RenewStage *s) {
    if(!s->owned) return 1;
    for(int i=0;i<RENEW_IMAGES;i++)
        if(s->created[i]) DeleteFileW(s->created[i]);
    if(!RemoveDirectoryW(s->folder)) return 0;
    s->owned=0;
    return 1;
}
static void renew_end(void) {
    for(int i=0;i<renew_count;i++) CloseHandle(renew_sources[i].file);
    if(renew_home && renew_home!=INVALID_HANDLE_VALUE) CloseHandle(renew_home);
    int second=renew_remove(&renew_again);
    if(!renew_remove(&renew_first) || !second)
        fputs("E_REBUILD_CLEANUP: 임시 조립 폴더를 모두 정리하지 못했습니다.\n",stderr);
}
static const char *renew_absolute(const wchar_t *path) {
    if(!*path) om_fail("E_ARGUMENT","빈 경로를 사용할 수 없습니다.");
    DWORD n=GetFullPathNameW(path,0,NULL,NULL);
    if(!n || n>=32768) om_fail("E_REBUILD_PATH","경로 길이를 확인하세요.");
    wchar_t *buf=om_alloc(n*sizeof(wchar_t));
    DWORD got=GetFullPathNameW(path,n,buf,NULL);
    if(!got||got>=n) om_fail("E_REBUILD_PATH","절대 경로를 확인할 수 없습니다.");
    return utf8(buf);
}
static const wchar_t *renew_final(HANDLE h) {
    DWORD n=GetFinalPathNameByHandleW(h,NULL,0,FILE_NAME_NORMALIZED);
    if(!n || n>=32768) om_fail("E_REBUILD_PATH","파일의 실제 위치를 확인할 수 없습니다.");
    wchar_t *w=om_alloc(n*sizeof(wchar_t));
    DWORD got=GetFinalPathNameByHandleW(h,w,n,FILE_NAME_NORMALIZED);
    if(!got || got>=n) om_fail("E_REBUILD_PATH","파일의 실제 위치가 바뀌었습니다.");
    return w;
}
static const char *renew_join(const char *dir,const char *name) {
    return join_text(dir,"\\",name);
}
static void renew_create(RenewStage *s,const char *dir) {
    s->dir=dir;
    s->folder=wide(dir);
    if(!CreateDirectoryW(s->folder,NULL)) om_fail("E_IO","새 조립 폴더를 만들 수 없습니다.");
    s->owned=1;
    for(int i=0;i<RENEW_IMAGES;i++) {
        if(renew_direct && (i&1)) continue; /* No concatenated text in source mode. */
        s->file[i]=renew_join(dir,renew_names[i]);
        s->created[i]=wide(s->file[i]);
    }
}
/* Limit recipe paths to regular .omni files within the root, including
   after Windows resolves any intervening junctions. Retain read grants
   until both passes have completed. */
static const char *renew_source(const char *name) {
    for(int i=0;i<renew_count;i++) if(equal(name,renew_sources[i].name)) return renew_sources[i].path;
    if(renew_pass>1) om_fail("E_REBUILD_PLAN","두 번째 조립에서 새로운 부품을 요구했습니다.");
    const char *ext=strrchr(name,'.');
    if(!ext || !equal(ext,".omni")||ext==name || *name=='/' || ext[-1]=='/' || strstr(name,"//"))
        om_fail("E_REBUILD_PATH","부품은 원본 폴더 아래의 .omni 파일이어야 합니다.");
    for(const char *p=name;p<ext;p++) {
        unsigned char c=(unsigned char)*p;
        if(!(c>=128 || isalnum(c)||c=='-'||c=='_'||c=='/'))
            om_fail("E_REBUILD_PATH","허용되지 않은 부품 경로입니다.");
    }
    if(renew_count>=OBC_COUNT(renew_sources)) om_fail("E_REBUILD_PLAN","부품 수가 한도를 넘습니다.");
    const char *path=renew_join(renew_root,name);
    HANDLE h=CreateFileW(wide(path),GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,
                         FILE_ATTRIBUTE_NORMAL|FILE_FLAG_OPEN_REPARSE_POINT,NULL);
    if(h==INVALID_HANDLE_VALUE) om_fail("E_FILE_GRANT","부품을 읽을 수 없습니다. %s",name);
    BY_HANDLE_FILE_INFORMATION info;
    if(GetFileType(h)!=FILE_TYPE_DISK || !GetFileInformationByHandle(h,&info) ||
       (info.dwFileAttributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)))
        om_fail("E_REBUILD_PATH","일반 파일이 필요합니다. %s",name);
    const wchar_t *actual=renew_final(h);
    size_t n=wcslen(renew_root_final);
    if(wcsncmp(actual,renew_root_final,n)|| (renew_root_final[n-1]!=L'\\' && actual[n]!=L'\\'))
        om_fail("E_REBUILD_PATH","원본 폴더를 벗어나는 부품입니다. %s",name);
    for(int i=0;i<renew_count;i++)
        if(!wcscmp(renew_sources[i].actual,actual))
            om_fail("E_REBUILD_PATH","한 부품을 여러 경로로 참조했습니다. %s",name);
    renew_sources[renew_count++]=(RenewSource){name,path,h,actual};
    return path;
}
static void renew_arg(Buffer *cmd,const char *s) {
    /* Only internal names and complete file names, never directory arguments. */
    size_t n=strlen(s);
    if(!n || s[n-1]=='\\'||strchr(s,'"')||strchr(s,'\r')||strchr(s,'\n'))
        om_fail("E_REBUILD_PATH","조립 명령의 인자를 확인하세요.");
    if(cmd->length) append(cmd," ");
    append(cmd,"\"");append(cmd,s);append(cmd,"\"");
}
static const char *renew_invoke(int n,const char *const *args) {
    Buffer cmd={0},out={0};
    renew_arg(&cmd,renew_exe);
    for(int i=0;i<n;i++) renew_arg(&cmd,args[i]);
    wchar_t *line=wide(cmd.data);
    if(wcslen(line)>=32767) om_fail("E_REBUILD_PATH","부품 경로의 전체 길이가 너무 깁니다.");
    SECURITY_ATTRIBUTES sa={sizeof(sa),NULL,TRUE};
    HANDLE rd,wr;
    if(!CreatePipe(&rd,&wr,&sa,0)||!SetHandleInformation(rd,HANDLE_FLAG_INHERIT,0))
        om_fail("E_REBUILD_IO","도구의 출력 통로를 만들 수 없습니다.");
    HANDLE in=CreateFileW(L"NUL",GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,&sa,OPEN_EXISTING,0,NULL);
    if(in==INVALID_HANDLE_VALUE) om_fail("E_REBUILD_IO","도구 입력을 준비하지 못했습니다.");
    STARTUPINFOW start={0}; PROCESS_INFORMATION child={0};
    start.cb=sizeof(start);start.dwFlags=STARTF_USESTDHANDLES;
    start.hStdInput=in;start.hStdOutput=wr;start.hStdError=wr;
    int ok=CreateProcessW(wide(renew_exe),line,NULL,NULL,TRUE,CREATE_NO_WINDOW,NULL,NULL,&start,&child);
    CloseHandle(in);CloseHandle(wr);
    if(!ok) om_fail("E_REBUILD_START","옴니스 재호출에 실패했습니다. %s",args[0]);
    CloseHandle(child.hThread);
    char buf[4096];DWORD got=0,exit_status=1;
    DWORD status=ERROR_SUCCESS;
    for(;;) {
        if(!ReadFile(rd,buf,sizeof(buf),&got,NULL)) { status=GetLastError(); break; }
        if(!got) break;
        append_bytes(&out,buf,got);
    }
    CloseHandle(rd);
    ok=WaitForSingleObject(child.hProcess,INFINITE)==WAIT_OBJECT_0 &&
       GetExitCodeProcess(child.hProcess,&exit_status);
    CloseHandle(child.hProcess);
    if(!ok||(status!=ERROR_SUCCESS&&status!=ERROR_BROKEN_PIPE)||exit_status||!out.length)
        om_fail("E_REBUILD_STEP","%d차 %s 실패. %s",renew_pass,args[0],out.data?out.data:"");
    while(out.length && space(out.data[out.length-1])) out.data[--out.length]=0;
    return out.data;
}

static void renew_build(const char *from,const char *source,const char *dest) {
    const char *args[7]={"build",source,dest};
    if(from) {
        args[3]="--generator";args[4]=renew_join(from,"generator.obc");
        args[5]="--checker";args[6]=renew_join(from,"contracts.obc");
    }
    (void)renew_invoke(from?7:3,args);
}
static const char *renew_list[3];
static int renew_sizes[3];
static const char *renew_compiler;
static void renew_fold(int step,const char *image,const char *dest) {
    static const char *const plans[]={"첫","생성기","검사기"};
    const char *prefix=plans[step],*fold=step?"조립":"첫";
    const char *request[]={"run",image,join_text(prefix,"","목록")};
    const char *list=renew_invoke(3,request),*cur=list;
    if(renew_pass==1) renew_list[step]=list;
    else if(!equal(list,renew_list[step]))
        om_fail("E_REBUILD_PLAN","두 차례의 %s 부품 순서가 다릅니다.",prefix);
    const char *args[7+2*MAX_FILE_GRANTS]={"fold-files",image,join_text(prefix,"","시작"),
                                          join_text(fold,"","누적"),join_text(fold,"","완료")};
    int count=0;
    if(*cur++!='[') om_fail("E_REBUILD_PLAN","부품 목록이 필요합니다.");
    for(;;) {
        while(*cur==' ') ++cur;
        if(*cur!='"'||count==MAX_FILE_GRANTS) om_fail("E_REBUILD_PLAN","부품 이름이나 수가 유효하지 않습니다.");
        const char *name=json_read_string(&cur);
        const char *path=renew_source(name);
        for(int i=0;i<count;i++) if(args[6+2*i]==path)
            om_fail("E_REBUILD_PLAN","같은 부품이 중복되었습니다. %s",name);
        args[5+2*count]="--read-file";args[6+2*count]=path;
        count++;
        if(*cur==']'&&!cur[1]) break;
        if(*cur++!=',') om_fail("E_REBUILD_PLAN","목록의 구분자를 확인하세요.");
    }
    renew_sizes[step]=count;
    if(renew_direct) {
        /* Use the very same ordered, held paths as fold-files. The current
           compiler reads each source as a separate unit, without renumbering. */
        const char *build[2*MAX_FILE_GRANTS+5]={"build",args[6],dest};
        int n=3;
        for(int i=1;i<count;i++) {
            build[n++]="--source";
            build[n++]=args[6+2*i];
        }
        if(renew_compiler) {
            build[n++]="--generator";build[n++]=renew_join(renew_compiler,"generator.obc");
            build[n++]="--checker";build[n++]=renew_join(renew_compiler,"contracts.obc");
        }
        (void)renew_invoke(n,build);
        return;
    }
    args[5+2*count]="--write-text";args[6+2*count]=dest;
    const char *report=renew_invoke(7+2*count,args);
    size_t size;
    const char *source=read_file_bytes(dest,ONS_LIMIT,&size);
    const char *tail=join_text("\"sha256\":\"",revision_hash(source,size),"\"}");
    size_t nr=strlen(report),nt=strlen(tail);
    if(nr<=nt || !equal(report+nr-nt,tail))
        om_fail("E_REBUILD_HASH","%s 조립 결과 지문이 다릅니다.",prefix);
}
static void renew_generate(RenewStage *stage,const char *from) {
    ++renew_pass;
    if(renew_direct) renew_compiler=from;
    renew_build(from,renew_source("lower/첫조립.omni"),stage->file[0]);
    for(int i=0;i<3;i++) {
        if(renew_direct) {
            renew_fold(i,stage->file[i?2:0],stage->file[i*2+2]);
            continue;
        }
        const char *source=stage->file[i*2+1];
        renew_fold(i,stage->file[i?2:0],source);
        renew_build(from,source,stage->file[i*2+2]);
    }
}
static int renew(const wchar_t *root,const wchar_t *target,const char *from) {
    if(atexit(renew_end)) om_fail("E_REBUILD_IO","정리 절차를 등록할 수 없습니다.");
    wchar_t path[32768];
    DWORD n=GetModuleFileNameW(NULL,path,32768);
    if(!n||n>=32768) om_fail("E_REBUILD_PATH","옴니스 실행 파일을 찾을 수 없습니다.");
    renew_exe=utf8(path);
    renew_root=renew_absolute(root);
    renew_home=CreateFileW(wide(renew_root),FILE_READ_ATTRIBUTES,FILE_SHARE_READ|FILE_SHARE_WRITE,
                           NULL,OPEN_EXISTING,FILE_FLAG_BACKUP_SEMANTICS,NULL);
    if(renew_home==INVALID_HANDLE_VALUE) om_fail("E_REBUILD_PATH","부품 폴더를 확인하세요.");
    renew_root_final=renew_final(renew_home);
    const char *destination=renew_absolute(target);
    if(GetFileAttributesW(wide(destination))!=INVALID_FILE_ATTRIBUTES || GetLastError()!=ERROR_FILE_NOT_FOUND)
        om_fail("E_IO","기존 폴더 안에 새 결과 폴더 이름을 지정하세요.");
    renew_create(&renew_first,join_text(destination,".omnis-",fresh_uuid()));
    renew_generate(&renew_first,from);
    renew_create(&renew_again,join_text(destination,".omnis-",fresh_uuid()));
    renew_generate(&renew_again,renew_first.dir);
    Buffer report={0}; char header[240];
    snprintf(header,sizeof(header),renew_direct?
             "{\"format\":\"omnis-rebuild-sources/1\",\"passes\":2,\"sources\":%d,\"plans\":[%d,%d,%d],\"files\":{":
             "{\"format\":\"omnis-rebuild/1\",\"passes\":2,\"sources\":%d,\"plans\":[%d,%d,%d],\"files\":{",
             renew_count,renew_sizes[0],renew_sizes[1],renew_sizes[2]);
    append(&report,header);
    for(int i=0;i<RENEW_IMAGES;i++) {
        if(renew_direct && (i&1)) continue;
        size_t a,b;
        const char *x=read_file_bytes(renew_first.file[i],ONS_LIMIT,&a);
        const char *y=read_file_bytes(renew_again.file[i],ONS_LIMIT,&b);
        if(a!=b || memcmp(x,y,a)) om_fail("E_REBUILD_MISMATCH","두 차례의 출력이 다릅니다. %s",renew_names[i]);
        if(i) append(&report,",");
        json_string(&report,renew_names[i]);append(&report,":");json_string(&report,revision_hash(x,a));
    }
    if(renew_direct) {
        append(&report,"},\"order\":[");
        for(int i=0;i<3;i++) {
            if(i) append(&report,",");
            append(&report,renew_list[i]);
        }
        append(&report,"],\"inputs\":{");
        for(int i=0;i<renew_count;i++) {
            size_t size;
            const char *data=read_file_bytes(renew_sources[i].path,ONS_LIMIT,&size);
            if(i) append(&report,",");
            json_string(&report,renew_sources[i].name);append(&report,":");
            json_string(&report,revision_hash(data,size));
        }
    }
    append(&report,"}}");
    if(!renew_remove(&renew_again)) om_fail("E_REBUILD_CLEANUP","대조 폴더를 정리하지 못했습니다.");
    if(!MoveFileExW(renew_first.folder,wide(destination),MOVEFILE_WRITE_THROUGH))
        om_fail("E_IO","결과를 저장할 수 없습니다. 기존 폴더는 덮어쓰지 않습니다.");
    renew_first.owned=0;
    if(puts(report.data)==EOF||fflush(stdout)) om_fail("E_IO","저장한 결과의 지문을 출력할 수 없습니다.");
    return 0;
}
static int portable_info(void) {
    size_t gc,cc;
    const char *g=om_builtin_generator(&gc),*c=om_builtin_contracts(&cc);
    printf("{\"format\":\"omnis-portable/1\",\"generator.obc\":\"%s\",\"contracts.obc\":\"%s\"}\n",
           revision_hash(g,gc),revision_hash(c,cc));
    return 0;
}
static const char *profile_bool(int n) { return n?"true":"false"; }
/* Report only the first verified witness for each feature. Type indices
   and PCs are image-local, never edit handles. Do not dump payloads. */
static void profile_reasons(Buffer *b) {
    static const char *const keys[]={"fixed","bits","tasks","scope","listReplace","arrays","textRead","textBuild"};
    _Static_assert(OBC_COUNT(keys)==OM_REQ_TOTAL,"profile reason keys");
    BodyEvidence *e=&body_evidence;
    obc_expect(om_body_ready());
    append(b,",\"bodyFacts\":");integer_text(b,e->count);
    append(b,",\"reasons\":{");
    int comma=0;
    for(int i=0;i<OM_REQ_TOTAL;++i) {
        int pos=e->result.at[i];
        if(!pos) continue;
        obc_expect(pos>0 && pos<=e->count);
        BodySite s=e->sites[pos-1];
        OmBodyFact f=e->facts[pos-1];
        if(comma++) append(b,",");
        json_string(b,keys[i]);
        if(s.type) {
            append(b,":{\"type\":");integer_text(b,s.type);
            append(b,",\"family\":");json_string(b,f.name);
            if(channel_end(types[s.type].family) && channel_choice(types[s.type].first)) {
                append(b,",\"itemFamily\":\"option\",\"payloadFamily\":");json_string(b,f.detail);
            } else if(*f.detail) { append(b,",\"itemFamily\":");json_string(b,f.detail); }
            if(f.width) {
                append(b,",\"width\":");integer_text(b,bit_width(s.type)?bit_width(s.type):abs(f.width));
                if(fixed(s.type)) { append(b,",\"signed\":");append(b,profile_bool(f.width<0)); }
            }
        } else {
            CoreInst *ins=&core_functions[s.slot-1].code[s.pc-1];
            append(b,":{\"slot\":");integer_text(b,s.slot);
            append(b,",\"pc\":");integer_text(b,s.pc);
            append(b,",\"operation\":");json_string(b,f.name);
            if(*f.detail) { append(b,",\"operator\":");json_string(b,f.detail); }
            append(b,",\"instructionLine\":");integer_text(b,ins->line);
            layout_show_node(b,ins->source);
        }
        append(b,"}");
    }
    append(b,"}");
}
#include "type_view.inc"
static int portable_profile(const char *path,int mode) {
    size_t size,reader_size;
    tool_document_location(path);
    const char *image=read_file_bytes(path,ONS_LIMIT,&size);
    const char *reader=om_builtin_profile(&reader_size);
    om_profile_open();
    /* Authenticate the digest, parse all bodies and check their contracts
       before printing any fields. No entry point is dispatched. */
    load_obc(image,size);
    OmWireProfile p=decoded_profile;
    Buffer more={0};
    if(mode==1) profile_reasons(&more);
    if(mode==2) profile_types(&more,image);
    if(mode==3) profile_functions(&more,image);
    printf("{\"format\":\"omnis-profile/1\",\"sha256\":\"%s\",\"readerSha256\":\"%s\","
           "\"bytes\":%zu,\"prefixBytes\":%d,\"version\":%d,\"fixed\":%s,\"bits\":%s,"
           "\"tasks\":%s,\"scope\":%d,\"listReplace\":%s,\"arrays\":%s,"
           "\"textRead\":%s,\"textBuild\":%s%s}\n",
           revision_hash(image,size),revision_hash(reader,reader_size),size,p.used,p.version,
           profile_bool(p.machine&1),profile_bool(p.machine&2),profile_bool(p.tasks),p.scope,
           profile_bool(p.replaceable),profile_bool(p.arrays),profile_bool(p.text&1),profile_bool(p.text&2),mode?more.data:"");
    return 0;
}
#include "list_edit.inc"
#include "project_items.inc"
int wmain(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    if(argc>=2 && !wcscmp(argv[1],L"items")) return portable_items(argc,argv,PROJECT_LIST,0);
    if(argc>=2 && !wcscmp(argv[1],L"preview-items")) return portable_items(argc,argv,PROJECT_PLAN,0);
    if(argc>=2 && !wcscmp(argv[1],L"save-items")) return portable_items(argc,argv,PROJECT_WRITE,0);
    if(argc>=2 && !wcscmp(argv[1],L"literals")) return portable_items(argc,argv,PROJECT_LIST,1);
    if(argc>=2 && !wcscmp(argv[1],L"preview-literals")) return portable_items(argc,argv,PROJECT_PLAN,1);
    if(argc>=2 && !wcscmp(argv[1],L"save-literals")) return portable_items(argc,argv,PROJECT_WRITE,1);
    if(argc>=2 && !wcscmp(argv[1],L"preview-item")) return portable_replace_item(argc,argv,1);
    if(argc>=2 && !wcscmp(argv[1],L"replace-item")) return portable_replace_item(argc,argv,0);
    if(argc>=2 && !wcscmp(argv[1],L"profile")) {
        int mode=argc==3?0:argc==4&&!wcscmp(argv[3],L"--why")?1:argc==4&&!wcscmp(argv[3],L"--types")?2:
                 argc==4&&!wcscmp(argv[3],L"--functions")?3:-1;
        if(mode<0) om_fail("E_ARGUMENT","omnis profile 실행용파일.obc [--why | --types | --functions]");
        atexit(cleanup);
        return portable_profile(utf8(argv[2]),mode);
    }
    if(argc>=2 && !wcscmp(argv[1],L"layout")) return standalone_build(argc,argv);
    if(argc>=2 && !wcscmp(argv[1],L"go")) return portable_go(argc,argv);
    if(argc>=2 && !wcscmp(argv[1],L"lock")) {
        if(argc<6 || argc%3) om_fail("E_ARGUMENT","omnis lock 새잠금파일 라이브러리 모듈 별명 [라이브러리 모듈 별명 ...]");
        return om_run_image(argc,argv);
    }
    if(argc==2 && !wcscmp(argv[1],L"builtins")) {
        atexit(cleanup);return portable_info();
    }
    if(argc<2||(argc==2&&!wcscmp(argv[1],L"--help"))) {
        puts("omnis go 원본 [함수] [--lock 잠금 --library 패키지] [--arg 값 | --read-file 파일 ...]\n"
             "omnis lock 새잠금파일 패키지 모듈 별명 [패키지 모듈 별명 ...]\nomnis builtins\nomnis profile 실행용파일.obc [--why | --types | --functions]\n" RENEW_USAGE "\n"
             "omnis layout 원본 [--lock 잠금 --library 패키지] [--summary | --why 함수ID | --callers 함수ID | --operands 함수ID | --index 함수ID | --signatures 함수ID | --find 함수ID 지문 결과번호 입력목록 값 | --find-many 함수ID 지문 개수 (결과번호 입력목록 값)...]\n"
             "omnis preview-item 원본.ons 판본 문장UUID 이전정수 새정수 [--at 순번]\n"
             "omnis replace-item 원본.ons 판본 새파일.ons 문장UUID 이전정수 새정수 [--at 순번] [--expect 검토한새판본]\n"
             "omnis items 사용처 --lock 잠금 --library 패키지 ... [--alias 별명] [--match 정수] 또는 [--session 지문 --read 번호 시작 개수] 또는 [--context 첫번호 개수]\n"
             "omnis preview-items 사용처 --lock 잠금 --library 패키지 ... --session 지문 (--set 번호 이전정수 새정수 | --add 번호 이전정수 증감량) [--at 순번] ...\n"
             "omnis save-items 사용처 --lock 잠금 --library 패키지 ... --session 지문 (--set 번호 이전정수 새정수 | --add 번호 이전정수 증감량) [--at 순번] ... --expect 검토지문 --out 새폴더\n"
             "omnis literals | preview-literals | save-literals  계산식 속 정수 조회와 변경. items 계열과 같은 인자를 사용하며 --at은 한 문장 안의 정수 순번입니다.\n"
             "검산  preview-items, save-items, preview-literals, save-literals 에 [--probe 함수 [--arg 값 ...] [--keep | --want 기대값]] ... 을 추가하세요.\n"
             "omnis build 원본 새파일 [--using 재조립폴더]");
    }
    if(argc>=2&&!wcscmp(argv[1],L"rebuild")) {
#ifdef OMNIS_SOURCE_COMPILER
        if(argc>4 && !wcscmp(argv[4],L"--sources")) {
            renew_direct=1;
            if(argc!=5 && (argc!=7||wcscmp(argv[5],L"--using")||!*argv[6]))
                om_fail("E_ARGUMENT",RENEW_USAGE);
            atexit(cleanup);
            return renew(argv[2],argv[3],argc==7?renew_absolute(argv[6]):NULL);
        }
#endif
        if(argc!=4 && (argc!=6||wcscmp(argv[4],L"--using")||!*argv[5]))
            om_fail("E_ARGUMENT",RENEW_USAGE);
        atexit(cleanup);
        return renew(argv[2],argv[3],argc==6?renew_absolute(argv[5]):NULL);
    }
    return om_compiler_cli(argc,argv);
}
