/* Enabled explicitly for the fault runner. Exercise the upper file boundary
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
    /* Exercise the other Windows end-of-file path even on a file that
       would normally return data. Only this test runner reads the flag. */
    if(GetEnvironmentVariableA("OMNIS_TEST_HANDLE_EOF",NULL,0)) {
        *count=0;
        SetLastError(ERROR_HANDLE_EOF);
        return FALSE;
    }
    /* Test runner only. Fail a specific read, even in the middle of a
       sample. Match a canonical decimal offset without parsing user text. */
    char selected[24], actual[24];
    DWORD length=GetEnvironmentVariableA("OMNIS_TEST_FAIL_READ_AT",selected,sizeof(selected));
    if(length && length<sizeof(selected)) {
        unsigned long long offset=((unsigned long long)at->OffsetHigh<<32)|at->Offset;
        snprintf(actual,sizeof(actual),"%llu",offset);
        if(!strcmp(actual,selected)) {
            SetLastError(ERROR_READ_FAULT);
            return FALSE;
        }
    }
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
#include "../../src/seed/file_read_windows.inc"
#undef ReadFile
#undef GetFileSizeEx
