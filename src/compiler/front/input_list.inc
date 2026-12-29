/* A list names only build inputs. No recursive lists, command expansion,
   execution options, data grants, outputs or implicit directory discovery. */
static const char *renew_absolute(const wchar_t *path);
static const wchar_t *renew_final(HANDLE h);
static const wchar_t *input_folder;

/* A module entry gives otherwise unscoped declarations an app-local
   namespace. Keep it off the source and off every legacy source key. */
static const char **app_modules,**app_module_names;
static int app_module_count;

static int compare_app_modules(const void *a,const void *b) {
    return strcmp(*(const char *const *)a,*(const char *const *)b);
}

static const char *source_module(int i) {
    return app_modules?app_modules[i]:NULL;
}

#include "instances.inc"

static const wchar_t *app_member_location(HANDLE h,const wchar_t *root) {
    if(h!=INVALID_HANDLE_VALUE&&GetFileType(h)==FILE_TYPE_DISK) {
        const wchar_t *actual=renew_final(h);
        size_t n=wcslen(root);
        if(!wcsncmp(actual,root,n)&&(root[n-1]==L'\\'||actual[n]==L'\\')) return actual;
    }
    return NULL;
}

static void check_app_input_file(FILE *file) {
    if(app_member_location((HANDLE)_get_osfhandle(_fileno(file)),app_read_root)) return;
    fclose(file);
    om_fail("E_INPUT_PATH","입력 목록의 폴더 안에 있는 일반 파일만 읽을 수 있습니다.");
}

/* Leave every positional argument (including trace options) in its usual
   slot. File names in the list never enter the command-line parser. */
static int take_input_list(int *argc,wchar_t **argv) {
    if(*argc<3||wcscmp(argv[2],L"--inputs")) return 0;
    if(*argc<4||!*argv[3]||!wcsncmp(argv[3],L"--",2))
        om_fail("E_ARGUMENT","--inputs 뒤에 입력 목록 파일을 지정하세요.");
    memmove(argv+2,argv+3,(size_t)(*argc-2)*sizeof(*argv));
    --*argc;
    return 1;
}

static const char *input_member(const char *folder,char *name,const char *suffix) {
    const char *part=name;
    for(char *p=name;;++p) {
        if(*p=='/') *p='\\';
        if(!*p||*p=='\\') {
            if(p==part||*part==' '||p[-1]=='.'||p[-1]==' ')
                om_fail("E_INPUT_PATH","빈 폴더 이름과 상위 경로, 끝의 점·공백은 사용할 수 없습니다.");
            if(!*p) break;
            part=p+1;
        } else if((unsigned char)*p<32||strchr(":*?\"<>|",*p))
            om_fail("E_INPUT_PATH","입력 목록에는 폴더 안의 상대 경로를 적어 주세요.");
    }
    const char *ext=strrchr(part,'.');
    if(!ext||ext==part||_stricmp(ext,suffix))
        om_fail("E_INPUT_PATH","이 항목에는 %s 파일이 필요합니다.",suffix);
    return join_text(folder,"",name);
}

static void read_input_list(const char **path,const char **lock_path,int *count,char ***libs) {
    if(app_source_count||*lock_path||*count)
        om_fail("E_ARGUMENT","--inputs와 --source, --lock, --library를 함께 사용할 수 없습니다.");
    tool_document_location(*path);
    const char *absolute=renew_absolute(wide(*path));
    const char *slash=strrchr(absolute,'\\');
    if(!slash) om_fail("E_INPUT_PATH","입력 목록 폴더를 확인하세요.");
    const char *folder=om_copy(absolute,(size_t)(slash-absolute)+1);
    HANDLE dir=CreateFileW(wide(folder),FILE_READ_ATTRIBUTES,FILE_SHARE_READ|FILE_SHARE_WRITE,
                           NULL,OPEN_EXISTING,FILE_FLAG_BACKUP_SEMANTICS,NULL);
    if(dir==INVALID_HANDLE_VALUE) om_fail("E_INPUT_PATH","입력 목록 폴더를 열 수 없습니다.");
    input_folder=renew_final(dir);
    CloseHandle(dir);
    char *line=read_source(absolute);
    int capacity=1;
    for(char *p=line;*p;++p) if(*p=='\n'&&capacity<MAX_NODES) ++capacity;
    *libs=om_alloc((size_t)capacity*sizeof(**libs));
    const char *first=NULL;
    for(int number=1;line;number++) {
        task_run->site.line=number;
        char *next=strchr(line,'\n');
        if(next) {
            if(next>line&&next[-1]=='\r') next[-1]=0;
            *next++=0;
        }
        if(number==1) {
            if(!equal(line,"omnis-inputs/1")) om_fail("E_INPUT_LIST","첫 줄에 omnis-inputs/1을 적어 주세요.");
        } else if(*line) {
            char *name=strpbrk(line," \t");
            if(!name) om_fail("E_INPUT_LIST","종류 뒤에 입력 파일 경로가 필요합니다.");
            *name++=0;
            name+=strspn(name," \t");
            if(equal(line,"원문")||equal(line,"source")) {
                const char *file=input_member(folder,name,".omni");
                if(!first) first=file;
                else add_app_source(file,capacity);
            } else if(equal(line,"모듈")||equal(line,"module")||equal(line,"구체화")||equal(line,"instance")) {
                if(!first) om_fail("E_INPUT_LIST","앱의 첫 원문을 지정한 뒤 모듈을 추가하세요.");
                char *file=strpbrk(name," \t");
                if(!file) om_fail("E_INPUT_LIST","모듈 이름 뒤에 원문 파일 경로가 필요합니다.");
                *file++=0;
                file+=strspn(file," \t");
                Parser p=lex(name,number,0);
                if(p.n!=1||p.t[0].kind!=T_NAME)
                    om_fail("E_INPUT_MODULE","모듈에는 한 단어 이름을 사용하세요.");
                if(!app_modules) {
                    app_modules=om_alloc((size_t)capacity*sizeof(*app_modules));
                    app_module_names=om_alloc((size_t)capacity*sizeof(*app_module_names));
                }
                char *args=NULL;
                if(equal(line,"구체화")||equal(line,"instance")) {
                    args=file;
                    file=strpbrk(args," \t");
                    if(!file) om_fail("E_INPUT_BINDING","모듈 이름, 빈칸 지정, 원문 파일 경로가 필요합니다.");
                    *file++=0;
                    file+=strspn(file," \t");
                }
                add_app_source(input_member(folder,file,".omni"),capacity);
                if(args) add_instance(app_source_count-1,capacity,args,number);
                app_modules[app_source_count-1]=p.t[0].s;
                app_module_names[app_module_count++]=p.t[0].s;
            } else if(equal(line,"잠금")||equal(line,"lock")) {
                if(*lock_path) om_fail("E_INPUT_LIST","잠금 파일을 한 번만 지정하세요.");
                *lock_path=input_member(folder,name,".lock");
            } else if(equal(line,"패키지")||equal(line,"library")) {
                if(*count>=capacity) om_fail("E_RESOURCE","패키지 수가 한도를 넘었습니다.");
                (*libs)[(*count)++]=(char *)input_member(folder,name,".ons");
            } else om_fail("E_INPUT_LIST","원문(source), 모듈(module), 구체화(instance), 잠금(lock), 패키지(library)만 지정할 수 있습니다.");
        }
        line=next;
    }
    if(!first) om_fail("E_INPUT_LIST","입력 목록에 원문이 필요합니다.");
    if(!!*count!=!!*lock_path) om_fail("E_INPUT_LIST","잠금과 패키지를 함께 지정하세요.");
    if(app_module_count) qsort(app_module_names,app_module_count,sizeof(*app_module_names),compare_app_modules);
    /* Each instance is a closed module. Do not let another file
       acquire access to it by joining its namespace. */
    if(app_instances) for(int i=1;i<app_source_count;++i) if(source_instance(i)) {
        const char *module=source_module(i);
        const char **match=bsearch(&module,app_module_names,app_module_count,sizeof(*app_module_names),compare_app_modules);
        if(!match||(match>app_module_names&&equal(match[-1],module))||
           (match+1<app_module_names+app_module_count&&equal(match[1],module))) {
            task_run->site.line=source_instance(i)->line;
            om_fail("E_INPUT_MODULE","구체화한 모듈 이름이 겹칩니다: %s",module);
        }
    }
    *path=first;
    tool_document_location(first);
}
