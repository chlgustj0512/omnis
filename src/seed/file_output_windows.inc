/* Check the spelling before Win32 removes trailing dots or spaces.
   A colon can name an alternate stream. Even a failed CREATE_NEW on
   such a path can leave an empty base file behind. The only supported
   colon is the drive separator, including extended drive paths. */
static int file_host_output_name(const wchar_t *path) {
    const wchar_t *p=path;
    if(!wcsncmp(p,L"\\\\?\\",4)) p+=4;
    if(((*p>=L'A'&&*p<=L'Z')||(*p>=L'a'&&*p<=L'z'))&&p[1]==L':') p+=2;
    for(const wchar_t *part=p;;++p) {
        if(*p==L':') return 0;
        if(*p&&*p!=L'\\'&&*p!=L'/') continue;
        size_t n=(size_t)(p-part);
        if(!n) {
            if(!*p) return 0;
        } else if(p[-1]==L' '||p[-1]==L'.') {
            /* Allow relative directory navigation, never as a file. */
            if(!*p||!((n==1&&*part==L'.')||(n==2&&*part==L'.'&&part[1]==L'.'))) return 0;
        }
        if(!*p) return 1;
        part=p+1;
    }
}

/* A short successful write is progress. Never publish after zero progress. */
static int file_host_write_all(HANDLE file,const char *data,DWORD size) {
    while(size) {
        DWORD used;
        if(!WriteFile(file,data,size,&used,NULL)) return 0;
        if(!used||used>size) { SetLastError(ERROR_WRITE_FAULT); return 0; }
        data+=used;
        size-=used;
    }
    return 1;
}

/* Return -1 on I/O failure. Only an actual byte difference is a conflict. */
static int file_host_matches(HANDLE h,const char *data,size_t size,unsigned *error) {
    while(size) {
        char chunk[8192];
        DWORD got,n=size>sizeof(chunk)?(DWORD)sizeof(chunk):(DWORD)size;
        if(!ReadFile(h,chunk,n,&got,NULL)) { *error=GetLastError(); return -1; }
        if(!got||got>n) { *error=ERROR_READ_FAULT; return -1; }
        if(memcmp(chunk,data,got)) return 0;
        data+=got;
        size-=got;
    }
    return 1;
}
static const char output_bom[]="\xef\xbb\xbf";
static int file_host_compare(const wchar_t *path,const char *text,size_t size,int bom,unsigned *error) {
    /* Another process can see the published name before the Windows rename
       handle is released. An unreadable file is not a content conflict. */
    HANDLE h; ULONGLONG deadline=GetTickCount64()+1000;
    for(;;) {
        h=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
        if(h!=INVALID_HANDLE_VALUE) break;
        DWORD err=GetLastError();
        if((err!=ERROR_SHARING_VIOLATION&&err!=ERROR_LOCK_VIOLATION)||GetTickCount64()>=deadline) {
            *error=err;
            return -1;
        }
        Sleep(5);
    }
    LARGE_INTEGER length;
    int same=-1;
    if(GetFileSizeEx(h,&length)) {
        same=length.QuadPart==(LONGLONG)size+(bom?3:0);
        if(same&&bom) same=file_host_matches(h,output_bom,3,error);
        if(same==1) same=file_host_matches(h,text,size,error);
    } else *error=GetLastError();
    if(!CloseHandle(h)&&same>=0) { *error=GetLastError(); return -1; }
    return same;
}

/* Small complete images use a write-through move. A competing publisher
   may have won. The caller decides whether identical bytes suffice. */
typedef enum { OUTPUT_SAVED, OUTPUT_PRESENT, OUTPUT_CREATE, OUTPUT_FAILED, OUTPUT_CLEANUP } FileOutput;
static FileOutput file_host_publish(const wchar_t *destination,const wchar_t *temporary,
                                    const char *text,DWORD size,int bom,unsigned *error) {
    HANDLE h=CreateFileW(temporary,GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if(h==INVALID_HANDLE_VALUE) { *error=GetLastError(); return OUTPUT_CREATE; }
    int ok=(!bom||file_host_write_all(h,output_bom,3))&&file_host_write_all(h,text,size)&&FlushFileBuffers(h);
    if(!ok) *error=GetLastError();
    if(!CloseHandle(h)&&ok) { *error=GetLastError(); ok=0; }
    if(ok) {
        if(MoveFileExW(temporary,destination,MOVEFILE_WRITE_THROUGH)) return OUTPUT_SAVED;
        *error=GetLastError();
    }
    if(!DeleteFileW(temporary)) {
        DWORD cleanup=GetLastError();
        if(cleanup!=ERROR_FILE_NOT_FOUND) { *error=cleanup; return OUTPUT_CLEANUP; }
    }
    if(ok) {
        DWORD attr=GetFileAttributesW(destination);
        if(attr!=INVALID_FILE_ATTRIBUTES&&!(attr&FILE_ATTRIBUTE_DIRECTORY)) return OUTPUT_PRESENT;
    }
    return OUTPUT_FAILED;
}
