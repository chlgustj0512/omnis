/* In the negative-control build only, pause one scan after indexing its
   heap. Collect a different, suspended program on a real worker before
   resuming. The two sweeps never update the command budget concurrently. */
#ifdef OMNIS_GENERATOR_EXPORT
#define gc_begin ordinary_gc_begin
#define gc_core_roots probe_worker_roots
#endif
#include "../../../src/seed/gc.inc"
#ifdef OMNIS_GENERATOR_EXPORT
#undef calloc
#undef realloc
#undef gc_begin
#undef gc_core_roots
static void gc_core_roots(GcScan *scan);
static TaskRuntime *probe_suspended;
/* Reject a rival that asks for one byte too many during creation of
   the separate cells, then fail the host allocation itself. */
static void probe_failed_list(size_t left) {
    probe_bytes=left-sizeof(Allocation)-sizeof(ListStorage)-2*sizeof(int32_t)+1;
    probe_countdown=2;
    probe_null=1;
    jmp_buf caught;
    task_run->trap=&caught;
    if(!setjmp(caught)) {
        (void)dense_storage(1,2,sizeof(int32_t));
        abort();
    }
    task_run->trap=NULL;
    if(probe_countdown||!probe_refused) abort();
}
static void probe_reservation(void) {
    if(!probe_peer) { probe_peer=task_run; return; }
    if(!om_policy||!om_policy->split||probe_peer==task_run||!probe_peer->private_heap||
       !probe_peer->head||probe_peer->failure||probe_peer->trap||probe_peer->temps||
       *allocation_head()||task_run->trap) abort();
    size_t before=allocated,left=om_policy->run_limit-(before-om_policy->run_base);
    size_t count=om_policy->allocations,peak=om_policy->run_peak;
    probe_failed_list(left);
    if(*allocation_head()||image_memory()->live||allocated!=before||available_bytes()!=left||
       om_policy->allocations!=count||om_policy->run_peak!=peak) abort();

    /* A peer can take exactly the unreserved remainder. Failing realloc
       must preserve its allocation, our original cells and our next try. */
    ListStorage *s=dense_storage(1,2,sizeof(int32_t));
    Allocation *a=(Allocation *)s-1,*mark=probe_peer->memory.head;
    int32_t *cells=a->cells;
    cells[0]=71;
    probe_bytes=left-sizeof(Allocation)-sizeof(ListStorage)-4*sizeof(int32_t);
    probe_countdown=1;
    if(resize_list_buffer(s,4)||probe_countdown||probe_refused||a->cells!=cells||
       s->capacity!=2||cells[0]!=71||available_bytes()!=2*sizeof(int32_t)) abort();
    if(!resize_list_buffer(s,4)||s->capacity!=4||((int32_t *)a->cells)[0]!=71||
       available_bytes()||allocated!=before+left) abort();
    TaskRuntime *current=task_run;
    task_run=probe_peer;
    release_scratch(mark);
    task_run=current;
    release_scratch(NULL);
    if(allocated!=before||available_bytes()!=left) abort();

    /* Neither program may spend the same final bytes twice. */
    probe_bytes=left;
    probe_countdown=1;
    probe_null=0;
    (void)om_alloc(left-sizeof(Allocation));
    if(probe_countdown||!probe_refused||allocated!=before+left) abort();
    release_scratch(NULL);
    if(allocated!=before||available_bytes()!=left) abort();
}
static void gc_begin(void) {
    ordinary_gc_begin();
    if(image_memory()&&worker_partition()) {
        /* Fill each quota exactly before dispatch. Hold both at the
           barrier to distinguish overlapping peaks from successive ones. */
        size_t cap=image_memory()->limit;
        int fill=GetEnvironmentVariableA("OMNIS_TEST_WORKER_PEAK",NULL,0)!=0;
        if(fill) {
            if(*allocation_head()||cap<=sizeof(Allocation)) abort();
            (void)om_alloc(cap-sizeof(Allocation));
            if(image_memory()->live!=cap||available_bytes()) abort();
        }
        if(GetEnvironmentVariableA("OMNIS_TEST_WORKER_PAIR",NULL,0)) {
            static _Atomic unsigned arrived;
            ++arrived;
            for(int i=0;arrived!=2;++i) {
                if(i==5000) abort();
                Sleep(1);
            }
        }
        if(fill) {
            release_scratch(NULL);
            if(image_memory()->live||available_bytes()!=cap) abort();
        }
    }
    if(image_memory()&&GetEnvironmentVariableA("OMNIS_TEST_RESERVATION",NULL,0)) probe_reservation();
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
