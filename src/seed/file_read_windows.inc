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
/* Only the duplicated reader is closed here. The input grant has its
   own lifetime, independent of any task that borrowed it. */
static int file_host_close(HANDLE handle,unsigned *error) {
    if(CloseHandle(handle)) return 1;
    *error=GetLastError();
    return 0;
}
