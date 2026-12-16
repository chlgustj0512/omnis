/* Only on the fault runner's include path. Exercise the upper file boundary
   without requiring a multi-exabyte volume. The two-byte fixture loses its
   length query. The three-byte fixture models the last addressable byte. */
static BOOL WINAPI probe_span_size(HANDLE handle,LARGE_INTEGER *size) {
    if(!GetFileSizeEx(handle,size)) return FALSE;
    if(size->QuadPart==2) {
        SetLastError(ERROR_READ_FAULT);
        return FALSE;
    }
    if(size->QuadPart==3) size->QuadPart=INT64_MAX;
    return TRUE;
}
static BOOL WINAPI probe_span_read(HANDLE handle,LPVOID bytes,DWORD size,LPDWORD count,LPOVERLAPPED at) {
    if(!at->OffsetHigh&&!at->Offset) {
        SetLastError(ERROR_INVALID_PARAMETER);
        return FALSE;
    }
    if(at->OffsetHigh==0x7fffffff && at->Offset==0xfffffffe && size==1) {
        *(unsigned char *)bytes=123; *count=1;
        return TRUE;
    }
    return ReadFile(handle,bytes,size,count,at);
}
#define GetFileSizeEx probe_span_size
#define ReadFile probe_span_read
#include "../../src/seed/file_resources.inc"
#undef ReadFile
#undef GetFileSizeEx
