/* Windows owns the path encoding, sharing flags and handle representation.
   Live reads follow the original open file even after rename. Stable inputs
   exclude writers and deletion for the lifetime of the source grant. */
typedef HANDLE FileHandle;
typedef wchar_t FilePath;
#define FILE_HOST_NAME "Win32"
static FileHandle file_host_open(const FilePath *path,FileAccess access,unsigned *error) {
    DWORD sharing=FILE_SHARE_READ;
    if(access==FILE_INPUT_LIVE) sharing|=FILE_SHARE_WRITE|FILE_SHARE_DELETE;
    HANDLE file=CreateFileW(path,GENERIC_READ,sharing,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(file!=INVALID_HANDLE_VALUE) return file;
    *error=GetLastError();
    return NULL;
}
static int file_host_regular(FileHandle file) {
    BY_HANDLE_FILE_INFORMATION info;
    return GetFileType(file)==FILE_TYPE_DISK && GetFileInformationByHandle(file,&info) &&
           !(info.dwFileAttributes&FILE_ATTRIBUTE_DIRECTORY);
}
static int file_host_size(FileHandle file,uint64_t *length) {
    LARGE_INTEGER size;
    if(!GetFileSizeEx(file,&size)||size.QuadPart<0) return 0;
    *length=(uint64_t)size.QuadPart;
    return 1;
}
/* Sequential input is reserved for a single consumer of a stable file.
   Duplicated live readers always specify their own position below. */
static FileRead file_host_next(FileHandle file,unsigned char *data,unsigned size) {
    DWORD count;
    if(!ReadFile(file,data,size,&count,NULL)) return (FileRead){.error=GetLastError()};
    return (FileRead){.count=count};
}
/* The host returns an independently closable lease or the original
   system error. No VM allocation is permitted after duplication. */
static int file_host_acquire(HANDLE grant,HANDLE *lease,unsigned *error) {
    if(DuplicateHandle(GetCurrentProcess(),grant,GetCurrentProcess(),lease,0,FALSE,DUPLICATE_SAME_ACCESS)) return 1;
    *error=GetLastError();
    return 0;
}
/* Read from the live open file, never a path or cached length.
   The caller has checked the start and supplied a nonempty buffer. */
static FileRead file_host_read(HANDLE handle,uint64_t offset,unsigned char *buffer,unsigned capacity) {
    DWORD request=capacity;
    if(request>(uint64_t)INT64_MAX-offset) {
        /* The exclusive end would overflow a signed file position. Any
           nonempty suffix here is strictly shorter than the buffer. */
        LARGE_INTEGER size;
        if(!GetFileSizeEx(handle,&size)) return (FileRead){.error=GetLastError()};
        if(size.QuadPart<=(int64_t)offset) return (FileRead){0};
        request=(DWORD)(size.QuadPart-(int64_t)offset);
    }
    OVERLAPPED at={0};
    at.Offset=(DWORD)offset; at.OffsetHigh=(DWORD)(offset>>32);
    DWORD count=0;
    if(!ReadFile(handle,buffer,request,&count,&at)) {
        DWORD error=GetLastError();
        return (FileRead){.error=error==ERROR_HANDLE_EOF?0:error};
    }
    return (FileRead){.count=count};
}
/* The same primitive closes grants and readers. The owner decides when. */
static int file_host_close(HANDLE handle,unsigned *error) {
    if(CloseHandle(handle)) return 1;
    *error=GetLastError();
    return 0;
}
