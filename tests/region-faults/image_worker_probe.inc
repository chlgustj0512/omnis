/* In the fault runner only, stop one file reader at the lease boundary.
   Run the next image on an OS thread while the reader still owns its
   grant and heap. The outer command must survive long enough to join. */
typedef struct { RunSlot **jobs; unsigned slice; _Atomic int *stop; } WorkerProbe;
static DWORD WINAPI probe_image_thread(void *context) {
    WorkerProbe *work=context;
    image_worker(work->jobs,1,work->slice,work->stop);
    return task_run!=&primary_tasks||image_boundary!=NULL;
}
static unsigned probe_worker_run(RunSlot **jobs,unsigned count,unsigned slice,_Atomic int *stop) {
    if(sharing_budget==BUDGET_PARTITIONED) {
        /* The older fault probes borrow a suspended neighbour. They
           cannot be armed when that neighbour runs independently. */
        if(GetEnvironmentVariableA("OMNIS_TEST_WORKER_STOP",NULL,0)||
           GetEnvironmentVariableA("OMNIS_TEST_PEER_ALLOCATION",NULL,0)||
           GetEnvironmentVariableA("OMNIS_TEST_FAIL_LEASE_CLOSE",NULL,0)||
           GetEnvironmentVariableA("OMNIS_TEST_RESERVATION",NULL,0)||
           GetEnvironmentVariableA("OMNIS_TEST_WORKER_GC",NULL,0)||
           GetEnvironmentVariableA("OMNIS_TEST_PARTIAL_START",NULL,0)) abort();
        if(GetEnvironmentVariableA("OMNIS_TEST_WORKER_PAIR",NULL,0)) {
            static _Atomic unsigned arrived;
            ++arrived;
            for(int i=0;arrived!=2;++i) {
                if(i==5000) abort();
                Sleep(1);
            }
        }
    }
    if(!GetEnvironmentVariableA("OMNIS_TEST_WORKER_STOP",NULL,0))
        return image_worker(jobs,count,slice,stop);
    if(count!=2||image_advance(jobs[0],slice)) abort();
    ImageRun *reader=(ImageRun *)jobs[0];
    Allocation *head=reader->tasks.memory.head;
    FileTable *files=reader->tasks.io.files;
    if(!head||!files||!reader->tasks.private_heap) abort();
    WorkerProbe work={jobs+1,slice,stop};
    HANDLE thread=CreateThread(NULL,0,probe_image_thread,&work,0,NULL);
    DWORD status;
    if(!thread||WaitForSingleObject(thread,15000)!=WAIT_OBJECT_0||
       !GetExitCodeThread(thread,&status)||status||!CloseHandle(thread)) abort();
    DWORD flags;
    unsigned leases=0;
    /* A different worker must observe the stop before taking a turn. */
    unsigned long pc=reader->tasks.budget.instructions;
    if(!*stop||image_worker(jobs,1,slice,stop)||jobs[0]->turns||reader->tasks.budget.instructions!=pc||
       reader->tasks.memory.head!=head||!head->bytes||files!=reader->tasks.io.files||
       !GetHandleInformation(files->grants[0],&flags)) abort();
    for(int i=0;i<TASK_SLOTS;i++) if(files->leases[i].serial) {
        if(!GetHandleInformation(files->leases[i].handle,&flags)) abort();
        ++leases;
    }
    fprintf(stderr,"joined worker, live leases=%u\n",leases);
    return 0;
}
#define image_worker probe_worker_run

/* Leave one real worker waiting at the start gate. Its entry into
   probe_worker_run would abort instead of returning the host error. */
static HANDLE probe_create_thread(LPTHREAD_START_ROUTINE start,void *context) {
    static unsigned calls;
    if(GetEnvironmentVariableA("OMNIS_TEST_PARTIAL_START",NULL,0)&&++calls==2) return NULL;
    return CreateThread(NULL,0,start,context,0,NULL);
}
#define CreateThread(a,b,f,c,d,e) probe_create_thread(f,c)
