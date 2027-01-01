#include <stdatomic.h>
/* Enabled explicitly for the fault runner. Exercise the upper file boundary
   without requiring a multi-exabyte volume. The two-byte fixture loses its
   length query. The three-byte fixture models the last addressable byte. */
static int probe_close_enabled(void) {
    return GetEnvironmentVariableA("OMNIS_TEST_FAIL_LEASE_CLOSE",NULL,0)!=0;
}
static int probe_grant_close_enabled(void) {
    return GetEnvironmentVariableA("OMNIS_TEST_FAIL_GRANT_CLOSE",NULL,0)!=0;
}
/* Grant admission is sequential. Workers may retire independent grants
   concurrently, and Windows may reuse their numbers for later leases. */
/* Up to 16 images are admitted before dispatch. MAX_FILE_GRANTS
   only bounds one table, not the host's set of pending inputs. */
enum { PROBE_GRANTS=16*MAX_PARAMS };
_Static_assert(PROBE_GRANTS>=MAX_FILE_GRANTS,"stable inputs must fit");
static _Atomic(HANDLE) probe_grants[PROBE_GRANTS];
static unsigned probe_grant_count;
static HANDLE WINAPI probe_grant_open(LPCWSTR path,DWORD access,DWORD sharing,
                                      LPSECURITY_ATTRIBUTES security,DWORD creation,
                                      DWORD attributes,HANDLE template_file) {
    HANDLE handle=CreateFileW(path,access,sharing,security,creation,attributes,template_file);
    if(handle==INVALID_HANDLE_VALUE) return handle; /* preserve GetLastError */
    if(sharing==FILE_SHARE_READ||probe_close_enabled()||probe_grant_close_enabled()||
       GetEnvironmentVariableA("OMNIS_TEST_REJECT_GRANT",NULL,0)) {
        if(probe_grant_count==PROBE_GRANTS) abort();
        probe_grants[probe_grant_count++]=handle;
    }
    return handle;
}
static DWORD WINAPI probe_grant_type(HANDLE handle) {
    char target[2];
    if(GetEnvironmentVariableA("OMNIS_TEST_REJECT_GRANT",target,sizeof(target))==1&&
       probe_grant_count==(unsigned)(target[0]-'0')) return FILE_TYPE_CHAR;
    return GetFileType(handle);
}
#ifdef OMNIS_GENERATOR_EXPORT
/* Run a real allocation on the suspended reader after its neighbour has
   reserved a closer but before that reservation is rolled back. */
static TaskRuntime *probe_reader;
static BOOL WINAPI probe_duplicate(HANDLE from,HANDLE source,HANDLE to,HANDLE *lease,
                                   DWORD access,BOOL inherit,DWORD flags) {
    if(GetEnvironmentVariableA("OMNIS_TEST_PEER_ALLOCATION",NULL,0)) {
        if(!task_run->private_heap) abort();
        if(!probe_reader) probe_reader=task_run;
        else if(task_run!=probe_reader) {
            if(!probe_reader->private_heap) abort();
            TaskRuntime *requester=task_run;
            task_run=probe_reader;
            (void)om_alloc(16384);
            task_run=requester;
            SetLastError(ERROR_TOO_MANY_OPEN_FILES);
            return FALSE;
        }
    }
    return DuplicateHandle(from,source,to,lease,access,inherit,flags);
}
#define DuplicateHandle probe_duplicate
#endif
static BOOL WINAPI probe_file_close(HANDLE handle) {
    for(unsigned i=0;i<probe_grant_count;++i) if(probe_grants[i]==handle) {
        if(!i&&probe_grant_close_enabled()) {
            static _Atomic int refused_grant;
            if(refused_grant++) abort();
            SetLastError(ERROR_ACCESS_DENIED);
            return FALSE;
        }
        probe_grants[i]=NULL;
        if(!CloseHandle(handle)) abort();
        if(GetEnvironmentVariableA("OMNIS_TEST_REJECT_GRANT",NULL,0))
            fprintf(stderr,"closed grant %u\n",i+1);
        return TRUE;
    }
    /* Leave the first handle open until process exit, so a second attempt
       is unambiguous even if the application opens another reader. */
    static _Atomic(HANDLE) refused;
    if(handle==refused) abort();
    HANDLE empty=NULL;
    if(probe_close_enabled()&&atomic_compare_exchange_strong(&refused,&empty,handle)) {
        DWORD bits;
        if(!GetHandleInformation(handle,&bits)||GetFileType(handle)!=FILE_TYPE_DISK) abort();
        refused=handle;
        SetLastError(ERROR_GEN_FAILURE);
        return FALSE;
    }
    return CloseHandle(handle);
}
static BOOL WINAPI probe_span_size(HANDLE handle,LARGE_INTEGER *size) {
    if(!GetFileSizeEx(handle,size)) return FALSE;
    /* The synthetic upper boundary belongs to a positioned reader.
       A stable input still reports its actual length (including 2 or 3). */
    for(unsigned i=0;i<probe_grant_count;++i) if(probe_grants[i]==handle) return TRUE;
    if(probe_close_enabled()) return TRUE;
    if(size->QuadPart==2) {
        SetLastError(ERROR_READ_FAULT);
        return FALSE;
    }
    if(size->QuadPart==3) size->QuadPart=INT64_MAX;
    return TRUE;
}
static BOOL WINAPI probe_span_read(HANDLE handle,LPVOID bytes,DWORD size,LPDWORD count,LPOVERLAPPED at) {
    if(!at) return ReadFile(handle,bytes,size,count,NULL);
#ifdef OMNIS_GENERATOR_EXPORT
    if(probe_reader) return ReadFile(handle,bytes,size,count,at);
#endif
    if(probe_close_enabled()||probe_grant_close_enabled()) return ReadFile(handle,bytes,size,count,at);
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
#define CreateFileW probe_grant_open
#define GetFileType probe_grant_type
#define CloseHandle probe_file_close
#include "../../src/seed/file_read_windows.inc"
#ifdef OMNIS_GENERATOR_EXPORT
#undef DuplicateHandle
#endif
#undef CloseHandle
#undef GetFileType
#undef CreateFileW
#undef ReadFile
#undef GetFileSizeEx
