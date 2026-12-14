/* Only compare embedded bytes until every component, including the diagnostic
   program itself, matches the build manifest. No folder data is executable. */
extern const char *om_doctor_data(size_t *);
extern const char *om_address_data(size_t *);
extern const char *om_logic_code(size_t *);
typedef struct {
    const wchar_t *leaf;
    const char *file,*label;
    size_t count;
    const char *sha;
    const char *(*read)(size_t *);
} OmComponent;
static const OmComponent om_parts[]={
#include "component_ids.h"
};
enum { OM_PARTS=sizeof(om_parts)/sizeof(*om_parts) };
typedef struct {
    unsigned observation;
    unsigned long long count;
    const char *sha;
    unsigned status;
} OmResult;

static unsigned om_observe(const OmComponent *spec,OmResult *r,const wchar_t *dir) {
    size_t size=0;
    const char *bytes=NULL;
    if(!dir) {
        bytes=spec->read(&size);
        r->count=size;
    } else {
        size_t len=wcslen(dir)+wcslen(spec->leaf)+2;
        wchar_t *path=om_alloc(len*sizeof(*path));
        if(swprintf(path,len,L"%ls\\%ls",dir,spec->leaf)<0) return 4;
        HANDLE file=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,
            FILE_FLAG_OPEN_REPARSE_POINT|FILE_FLAG_BACKUP_SEMANTICS,NULL);
        if(file==INVALID_HANDLE_VALUE) {
            DWORD e=GetLastError();
            return e==ERROR_FILE_NOT_FOUND||e==ERROR_PATH_NOT_FOUND?1:4;
        }
        BY_HANDLE_FILE_INFORMATION info;
        LARGE_INTEGER actual;
        if(GetFileType(file)!=FILE_TYPE_DISK||!GetFileInformationByHandle(file,&info)||
           (info.dwFileAttributes&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT))||
           !GetFileSizeEx(file,&actual)||actual.QuadPart<0) {
            CloseHandle(file);
            return 4;
        }
        r->count=(unsigned long long)actual.QuadPart;
        if(r->count==spec->count) {
            size=spec->count;
            char *buf=om_alloc(size);
            DWORD got=0;
            if(!ReadFile(file,buf,(DWORD)size,&got,NULL)||got!=size) {
                CloseHandle(file);
                return 4;
            }
            bytes=buf;
        }
        CloseHandle(file);
    }
    if(r->count==spec->count) r->sha=revision_hash(bytes,size);
    return 0;
}

static int om_scan(OmResult *all,const wchar_t *dir) {
    int errors=0;
    for(int i=0;i<OM_PARTS;i++) {
        OmResult *r=&all[i];
        const OmComponent *spec=&om_parts[i];
        r->observation=om_observe(spec,r,dir);
        r->status=r->observation?r->observation:r->count!=spec->count?2u:
                  strcmp(r->sha,spec->sha)?3u:0u;
        if(r->status) errors++;
    }
    return errors;
}

static void om_verify_rules(const OmResult *all) {
    size_t size;
    const char *image=om_doctor_data(&size);
    tool_document_location("<omnis>/doctor.obc");
    open_standalone_checker(NULL,NULL);
    load_obc(image,size);
    int fn=find_callable("상태판정");
    fold_require_pure(&fn,1);
    gc_begin();
    for(int i=0;i<OM_PARTS;i++) {
        const OmResult *r=&all[i];
        const OmComponent *spec=&om_parts[i];
        unsigned n=r->observation;
        Value args[]={
            {.type=TY_INTEGER,.number={.word=1,.sign=n!=0,.n=n,.d=1}},
            {.type=TY_BOOLEAN,.boolean=r->count==spec->count},
            {.type=TY_TEXT,.text=spec->sha},
            {.type=TY_TEXT,.text=r->sha?r->sha:""}
        };
        GcRoot root;
        gc_push(&root,args,4);
        Value result=run_core_args(fn,args,(const int[]){0,1,2,3});
        unsigned code;
        if(result.type!=TY_INTEGER||!num_bounded_unsigned(result.number,5,&code)||code!=r->status)
            om_fail("E_COMPONENT_RULE","구성 검사 결과가 일치하지 않습니다.");
        gc_pop(&root);
    }
}
static int om_startup(int argc,wchar_t **argv) {
    Allocation *base=allocations;
    size_t before=allocated;
    OmResult built[OM_PARTS]={0},external[OM_PARTS]={0};
    const OmResult *all=built;
    int errors=om_scan(built,NULL);
    int doctor=argc>=2&&!wcscmp(argv[1],L"doctor");
    if(!doctor&&!errors) {
        release_since(base,before);
        if(argc<2||(argc==2&&!wcscmp(argv[1],L"--help"))) {
            SetConsoleOutputCP(CP_UTF8);
            puts("omnis doctor [--json] [--dir 폴더]");
        }
        return -1;
    }
    SetConsoleOutputCP(CP_UTF8);
    atexit(cleanup);
    if(!doctor) om_fail("E_COMPONENT","내장 구성에 오류가 있습니다. omnis doctor로 확인하세요.");
    int json=0;
    const wchar_t *dir=NULL;
    for(int i=2;i<argc;i++) {
        if(!json&&!wcscmp(argv[i],L"--json")) json=1;
        else if(!dir&&!wcscmp(argv[i],L"--dir")&&i+1<argc&&*argv[i+1]&&wcsncmp(argv[i+1],L"--",2))
            dir=argv[++i];
        else om_fail("E_ARGUMENT","omnis doctor [--json] [--dir 폴더]");
    }
    int trusted=!errors;
    if(!trusted) dir=NULL;
    if(dir) {
        errors=om_scan(external,dir);
        all=external;
    }
    if(trusted) om_verify_rules(all);
    const char *states[]={"ok","missing","size","changed","unreadable"};
    const char *labels[]={"일치","없음","크기 다름","내용 다름","읽기 실패"};
    if(json) printf("{\"format\":\"omnis-doctor/1\",\"ok\":%s,\"mode\":\"%s\",\"engine\":\"%s\",\"items\":[",
                    errors?"false":"true",dir?"folder":"embedded",trusted?"omnis":"native");
    else printf("%s 구성 검사 · %d개 중 %d개 일치\n",dir?"폴더":"내장",OM_PARTS,OM_PARTS-errors);
    for(int i=0;i<OM_PARTS;i++) {
        const OmResult *r=&all[i];
        const OmComponent *spec=&om_parts[i];
        if(!json) {
            printf("  %s  %s  %s\n",spec->label,spec->file,labels[r->status]);
            continue;
        }
        printf("%s{\"file\":\"%s\",\"label\":\"%s\",\"expectedBytes\":%zu,\"actualBytes\":",
               i?",":"",spec->file,spec->label,spec->count);
        if(r->observation) fputs("null",stdout);
        else printf("%llu",r->count);
        printf(",\"expectedSha256\":\"%s\",\"actualSha256\":",spec->sha);
        if(r->sha) printf("\"%s\"",r->sha);
        else fputs("null",stdout);
        printf(",\"state\":\"%s\"}",states[r->status]);
    }
    if(json) puts("]}");
    if(ferror(stdout)||fflush(stdout)) om_fail("E_IO","구성 검사 결과를 출력하지 못했습니다.");
    if(errors) fprintf(stderr,"E_COMPONENT 구성 오류 %d개\n",errors);
    return errors?1:0;
}
