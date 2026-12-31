#include "../../src/trace/memory_budget.inc"
#ifdef OMNIS_GENERATOR_EXPORT
/* Fault runner only. Pause after admission but before the host has supplied
   any storage. The other program tries to take the last bytes on its own
   thread. Never race the fault handler or the program's own allocation list. */
static TaskRuntime *probe_peer;
static size_t probe_bytes;
static unsigned probe_countdown;
static int probe_refused,probe_null;
static DWORD WINAPI probe_request(void *peer) {
    task_run=peer;
    jmp_buf caught;
    task_run->trap=&caught;
    int refused;
    if(setjmp(caught)) refused=1;
    else {
        (void)om_alloc(probe_bytes-sizeof(Allocation));
        refused=0;
    }
    task_run->trap=NULL;
    return refused;
}
static int probe_allocator(void) {
    if(!probe_countdown||--probe_countdown) return 0;
    HANDLE thread=CreateThread(NULL,0,probe_request,probe_peer,0,NULL);
    DWORD status;
    if(!thread||WaitForSingleObject(thread,15000)!=WAIT_OBJECT_0||
       !GetExitCodeThread(thread,&status)||!CloseHandle(thread)||status>1) abort();
    probe_refused=(int)status;
    return probe_null;
}
#define calloc(n,w) (probe_allocator()?NULL:calloc(n,w))
#define realloc(p,n) (probe_allocator()?NULL:realloc(p,n))
#endif
