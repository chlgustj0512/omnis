/* In the negative-control build only, pause one scan after indexing its
   heap. Collect a different, suspended program on a real worker before
   resuming. The two sweeps never update the command budget concurrently. */
#ifdef OMNIS_GENERATOR_EXPORT
#define gc_begin ordinary_gc_begin
#define gc_core_roots probe_worker_roots
#endif
#include "../../../src/seed/gc.inc"
#ifdef OMNIS_GENERATOR_EXPORT
#undef gc_begin
#undef gc_core_roots
static void gc_core_roots(GcScan *scan);
static TaskRuntime *probe_suspended;
static void gc_begin(void) {
    ordinary_gc_begin();
    if(image_memory()&&GetEnvironmentVariableA("OMNIS_TEST_WORKER_GC",NULL,0))
        probe_suspended=task_run;
}
static DWORD WINAPI probe_collect(void *peer) {
    if(task_run!=&primary_tasks) return 1;
    task_run=peer;
    gc_collect();
    return 0;
}
static void probe_worker_roots(GcScan *scan) {
    if(probe_suspended&&probe_suspended!=task_run) {
        TaskRuntime *current=task_run,*peer=probe_suspended;
        probe_suspended=NULL;
        if(!peer->private_heap||!peer->head||peer->failure||peer->trap||peer->temps) abort();
        HANDLE thread=CreateThread(NULL,0,probe_collect,peer,0,NULL);
        DWORD status;
        if(!thread||WaitForSingleObject(thread,15000)!=WAIT_OBJECT_0||
           !GetExitCodeThread(thread,&status)||!CloseHandle(thread)) abort();
        if(status||task_run!=current) om_fail("E_INTERNAL","회수 중 다른 작업자의 프로그램이 선택됐습니다.");
    }
    gc_core_roots(scan);
}
#endif
