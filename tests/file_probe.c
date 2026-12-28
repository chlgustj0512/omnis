/* Test-only observation boundary: execute the regular CLI in this process.
   Check the actual kernel handle immediately after a successful close. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

static HANDLE watched[64];
static const wchar_t *fault;
static unsigned acquired,attempted,closed,reads,failed_closes;
static unsigned reservation_step;
static unsigned host_sha_attempts;
static NTSTATUS WINAPI probe_open_algorithm(BCRYPT_ALG_HANDLE *out,LPCWSTR algorithm,LPCWSTR provider,ULONG flags) {
    if(!wcscmp(fault,L"no-host-sha")&&!wcscmp(algorithm,BCRYPT_SHA256_ALGORITHM)) {
        ++host_sha_attempts;
        return (NTSTATUS)0xC00000BBL; /* STATUS_NOT_SUPPORTED */
    }
    return BCryptOpenAlgorithmProvider(out,algorithm,provider,flags);
}
static void *probe_calloc(size_t count,size_t size);
static void note_read_buffer(void *data,DWORD size);
static void probe_free(void *address);
static int selected(HANDLE h) {
    for(int i=0;i<64;++i) if(watched[i]==h&&h) return i;
    return -1;
}
static BOOL WINAPI probe_copy(HANDLE a,HANDLE source,HANDLE b,HANDLE *out,DWORD access,BOOL inherit,DWORD flags) {
    ++attempted;
    if(!wcscmp(fault,L"barrier")&&attempted==1) {
        fputs("GRANT-READY\n",stderr); fflush(stderr);
        if(getchar()!='1') abort();
    }
    if(!wcscmp(fault,L"copy")) { SetLastError(ERROR_TOO_MANY_OPEN_FILES); return FALSE; }
    if(!DuplicateHandle(a,source,b,out,access,inherit,flags)) return FALSE;
    DWORD bits;
    if(!GetHandleInformation(*out,&bits)||GetFileType(*out)!=FILE_TYPE_DISK) abort();
    for(int i=0;i<64;++i) if(!watched[i]) { watched[i]=*out; ++acquired; return TRUE; }
    abort();
}
static int folding;
static BOOL WINAPI row_interrupt(DWORD signal);
static HANDLE WINAPI probe_open(LPCWSTR path,DWORD access,DWORD share,LPSECURITY_ATTRIBUTES security,
                                DWORD creation,DWORD flags,HANDLE template_file) {
    HANDLE h=CreateFileW(path,access,share,security,creation,flags,template_file);
    if(folding&&share==FILE_SHARE_READ&&access==GENERIC_READ&&h!=INVALID_HANDLE_VALUE) {
        unsigned slot=0;
        if(folding==2) while(slot<64&&watched[slot]) ++slot;
        if(slot==64||watched[slot]) abort();
        watched[slot]=h; ++acquired;
    }
    return h;
}
static BOOL WINAPI probe_read(HANDLE h,LPVOID bytes,DWORD size,LPDWORD count,LPOVERLAPPED offset) {
    if(selected(h)>=0) {
        ++reads;
        if(folding&&!wcscmp(fault,L"barrier")&&reads==1) {
            fputs("FOLD-READY\n",stderr); fflush(stderr);
            if(getchar()!='1') abort();
        }
        if(folding&&!wcscmp(fault,L"row-cancel")&&reads==2) row_interrupt(CTRL_BREAK_EVENT);
        if(folding&&!wcscmp(fault,L"single-byte")) size=1;
        if(folding&&!wcscmp(fault,L"early-end")&&reads==2) { *count=0; return TRUE; }
        if(!wcscmp(fault,L"chunk-audit")) note_read_buffer(bytes,size);
        if(!wcscmp(fault,L"read")||(!wcscmp(fault,L"read-second")&&reads==2)) {
            SetLastError(ERROR_READ_FAULT); return FALSE;
        }
        if(!wcscmp(fault,L"short-chunks")&&size>7) size=7;
    }
    return ReadFile(h,bytes,size,count,offset);
}
static BOOL WINAPI probe_close(HANDLE h) {
    int slot=selected(h);
    if(slot<0) return CloseHandle(h);
    if(!wcscmp(fault,L"close")&&!failed_closes) {
        ++failed_closes; SetLastError(ERROR_GEN_FAILURE); return FALSE;
    }
    DWORD bits;
    if(!GetHandleInformation(h,&bits)||!CloseHandle(h)) abort();
    if(GetHandleInformation(h,&bits)||GetLastError()!=ERROR_INVALID_HANDLE) abort();
    watched[slot]=NULL; ++closed;
    return TRUE;
}
#define DuplicateHandle probe_copy
#define CreateFileW probe_open
#define BCryptOpenAlgorithmProvider probe_open_algorithm
#define ReadFile probe_read
#define CloseHandle probe_close
#define calloc probe_calloc
#define free probe_free
#define wmain seed_command
#include "../src/seed/main.c"
#undef wmain
#undef CloseHandle
#undef calloc
#undef free
/* Independent of the runtime's marking and budget counters. Record the
   actual allocation handed to ReadFile and its matching host free. */
typedef struct ObservedBuffer {
    void *address;
    size_t bytes;
    struct ObservedBuffer *next;
} ObservedBuffer;
static ObservedBuffer *observed_buffers;
static size_t observed_bytes,observed_peak;
static unsigned heap_reads,scratch_reads;
static void note_read_buffer(void *data,DWORD size) {
    if(!allocations||(void *)(allocations+1)!=data) { ++scratch_reads; return; }
    if(allocations->bytes!=sizeof(Allocation)+size) abort();
    ObservedBuffer *b=malloc(sizeof(*b)); if(!b) abort();
    *b=(ObservedBuffer){allocations,allocations->bytes,observed_buffers}; observed_buffers=b;
    observed_bytes+=b->bytes; ++heap_reads;
    if(observed_bytes>observed_peak) observed_peak=observed_bytes;
}
static void probe_free(void *address) {
    ObservedBuffer **link=&observed_buffers;
    while(*link&&(*link)->address!=address) link=&(*link)->next;
    if(*link) {
        ObservedBuffer *b=*link; *link=b->next;
        observed_bytes-=b->bytes; free(b);
    }
    free(address);
}
static void *probe_calloc(size_t count,size_t size) {
    if(!wcscmp(fault,L"channel-deny-after-open")&&task_run->channel_serial&&task_run->head) {
        ++reservation_step; return NULL;
    }
    if(!wcscmp(fault,L"channel-space")&&task_resource_trap&&size==sizeof(Allocation)+sizeof(Channel)&&!reservation_step) {
        ++reservation_step; return NULL;
    }
    if(!wcsncmp(fault,L"reserve",7)&&task_run->actor==1&&task_resource_trap&&
       (reservation_step||size==sizeof(Allocation)+sizeof(CoreMachine))) {
        ++reservation_step;
        if(reservation_step==(unsigned)(fault[7]-L'0')) return NULL;
    }
    return calloc(count,size);
}

static void report_kernel_counts(void) {
    if(!wcscmp(fault,L"no-host-sha"))
        fprintf(stderr,"{\"hostShaAttempts\":%u}\n",host_sha_attempts);
    if(!wcscmp(fault,L"chunk-audit"))
        fprintf(stderr,"{\"headerBytes\":%zu,\"observedPeakBytes\":%zu,\"remainingBytes\":%zu,\"heapReads\":%u,\"scratchReads\":%u}\n",
                sizeof(Allocation),observed_peak,observed_bytes,heap_reads,scratch_reads);
    if(!wcscmp(fault,L"channel-deny-after-open"))
        fprintf(stderr,"{\"deniedAfterOpen\":%u,\"valueBytes\":%zu,\"blockHeader\":%zu,\"storageHeader\":%zu}\n",
                reservation_step,sizeof(Value),sizeof(Allocation),sizeof(ListStorage));
    unsigned remaining=0;
    for(int i=0;i<64;++i) if(watched[i]) {
        DWORD bits;
        if(!GetHandleInformation(watched[i],&bits)||!CloseHandle(watched[i])) abort();
        ++remaining;
    }
    fprintf(stderr,"{\"copy_attempts\":%u,\"acquired\":%u,\"reads\":%u,\"closed\":%u,\"close_failures\":%u,\"remaining\":%u}\n",
            attempted,acquired,reads,closed,failed_closes,remaining);
}
int wmain(int argc,wchar_t **argv) {
    if(argc<4) return 4;
    fault=argv[1];
    folding=!wcscmp(argv[2],L"fold-file")||!wcscmp(argv[2],L"fold-rows");
    if(!wcscmp(argv[2],L"fold-files")) folding=2;
    if(atexit(report_kernel_counts)) return 4;
    return seed_command(argc-1,argv+1);
}
