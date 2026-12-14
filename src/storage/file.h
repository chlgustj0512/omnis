/* The OS handle is the process lock. The test build alone can inject
   short writes, I/O failures and process termination at numbered events. */
#ifdef OMNIS_STORE_TESTING
static int event;
static const char *fault(const char *operation) {
    ++event;
    if (getenv("OMNIS_STORE_TRACE")) fprintf(stderr,"@%d %s\n",event,operation);
    const char *s=getenv("OMNIS_STORE_FAULT");
    if (!s) return "";
    char *end;
    long pos=strtol(s,&end,10);
    return pos==event && *end==':' ? end+1 : "";
}
static void stop(void) {
    TerminateProcess(GetCurrentProcess(),73);
    ExitProcess(73);
}
#endif
static HANDLE open_db(const wchar_t *path,int backup) {
    HANDLE h=CreateFileW(path,backup ? GENERIC_READ : (GENERIC_READ|GENERIC_WRITE),0,NULL,OPEN_EXISTING,
                         FILE_FLAG_OPEN_REPARSE_POINT,NULL);
    if (h==INVALID_HANDLE_VALUE)
        fail(GetLastError()==ERROR_SHARING_VIOLATION ? "E_BUSY":"E_OPEN");
    BY_HANDLE_FILE_INFORMATION info;
    if (GetFileType(h)!=FILE_TYPE_DISK || !GetFileInformationByHandle(h,&info) ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)))
        fail("E_FILE_TYPE");
#ifdef OMNIS_STORE_TESTING
    if (getenv("OMNIS_STORE_HOLD")) {
        puts("locked"); fflush(stdout);
        (void)getchar();
    }
#endif
    return h;
}
static uint64_t length(HANDLE h) {
    LARGE_INTEGER n;
    if (!GetFileSizeEx(h,&n) || n.QuadPart<0) fail("E_SIZE");
    return (uint64_t)n.QuadPart;
}
static void position(HANDLE h,uint64_t at) {
    LARGE_INTEGER v;
    v.QuadPart=(LONGLONG)at;
    if (!SetFilePointerEx(h,v,NULL,FILE_BEGIN)) fail("E_SEEK");
}
static void read_at(HANDLE h,uint64_t at,Byte *dest,uint32_t n) {
    position(h,at);
    DWORD got=0;
    if (!ReadFile(h,dest,n,&got,NULL)) fail("E_READ");
    if (got!=n) fail("E_TRUNCATED");
}
static Span read_file(const wchar_t *path,uint32_t max) {
    HANDLE h=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,NULL);
    BY_HANDLE_FILE_INFORMATION info;
    if (h==INVALID_HANDLE_VALUE || GetFileType(h)!=FILE_TYPE_DISK ||
        !GetFileInformationByHandle(h,&info) || (info.dwFileAttributes&FILE_ATTRIBUTE_REPARSE_POINT))
        fail("E_INPUT");
    uint64_t n=length(h);
    if (n>max) fail("E_CAPACITY");
    Byte *p=alloc((size_t)n,1);
    if (n) read_at(h,0,p,(uint32_t)n);
    CloseHandle(h);
    return (Span){p,(uint32_t)n};
}
static void write_at(HANDLE h,uint64_t at,const Byte *src,uint32_t n,const char *label) {
    position(h,at);
    DWORD done=0;
#ifdef OMNIS_STORE_TESTING
    const char *action=fault(label);
    if (!strcmp(action,"space")) fail("E_DISK_FULL");
    if (!strncmp(action,"cut",3)) {
        unsigned k=(unsigned)strtoul(action+3,NULL,10);
        if (k>=n) fail("E_BAD_CUT");
        if (k && (!WriteFile(h,src,k,&done,NULL) || done!=k)) fail("E_WRITE");
        stop();
    }
#else
    (void)label;
#endif
    if (n && (!WriteFile(h,src,n,&done,NULL) || done!=n))
        fail(GetLastError()==ERROR_DISK_FULL ? "E_DISK_FULL" : "E_WRITE");
#ifdef OMNIS_STORE_TESTING
    if (!strcmp(action,"stop")) stop();
#endif
}
static void sync_file(HANDLE h,const char *label) {
#ifdef OMNIS_STORE_TESTING
    const char *action=fault(label);
    if (!strcmp(action,"flush")) fail("E_FLUSH");
#else
    (void)label;
#endif
    if (!FlushFileBuffers(h)) fail("E_FLUSH");
#ifdef OMNIS_STORE_TESTING
    if (!strcmp(action,"stop")) stop();
#endif
}
static void close_file(HANDLE h) {
    if (!CloseHandle(h)) fail("E_CLOSE");
}
/* Stage in the destination directory. Never replace an existing output. */
static HANDLE create_new(const wchar_t *path) {
    Byte id[16]; random_bytes(id,16);
    size_t n=wcslen(path);
    wchar_t *name=alloc(n+40,sizeof(wchar_t));
    wcscpy(name,path);
    wcscat(name,L".tmp-");
    for (unsigned i=0;i<16;++i) {
        name[n+5+2*i]=hexdigit(id[i]>>4);
        name[n+6+2*i]=hexdigit(id[i]);
    }
    temporary=name;
    staged=CreateFileW(name,GENERIC_READ|GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if (staged==INVALID_HANDLE_VALUE) fail("E_CREATE");
    return staged;
}
static void publish(const wchar_t *path) {
    sync_file(staged,"publish-sync");
    HANDLE f=staged;
    staged=INVALID_HANDLE_VALUE;
    close_file(f);
    if (!MoveFileExW(temporary,path,MOVEFILE_WRITE_THROUGH)) {
        DeleteFileW(temporary);
        fail("E_DESTINATION");
    }
}
