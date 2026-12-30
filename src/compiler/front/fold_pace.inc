/* Optional replay of a disk file at a fixed byte rate. Only this producer
   touches the file. It never enters the VM, allocator, diagnostics or GC.
   Empty/full semaphores transfer ownership of slots, never of VM values. */
enum { PACE_SLOTS=2 };
typedef struct {
    uint64_t wake, read, ready, start, done, gc_ticks;
    size_t cycles;
    int blocked;
} PaceSample;
typedef struct {
    uint64_t index;
    DWORD length;
    unsigned char data[FOLD_CHUNK_BYTES];
} PaceSlot;
typedef struct {
    HANDLE file, timer, stop, empty, full, thread;
    uint64_t size, count, rate, frequency, origin, fetched;
    PaceSample *samples;
    PaceSlot slots[PACE_SLOTS];
    int high_resolution;
} PaceSource;
static PaceSource *pace;
static uint64_t pace_rate;

#include "pace_clock.inc"
#include "cooperate.inc"

static OmCooperation fold_share;
static struct {
    uint64_t origin, elapsed, *commits, count;
} fold_progress;

static void fold_progress_prepare(uint64_t bytes) {
    if(!fold_share.trace || !bytes) return;
    uint64_t count=(bytes+FOLD_CHUNK_BYTES-1)/FOLD_CHUNK_BYTES;
    if(count>MEMORY_LIMIT/sizeof(uint64_t))
        om_fail("E_RESOURCE","조각별 진행 기록을 준비할 수 없습니다. 더 짧은 입력을 지정하세요.");
    fold_progress.commits=om_alloc((size_t)count*sizeof(uint64_t));
}

static void fold_progress_emit(void) {
    om_cooperation_emit(&fold_share);
    if(!fold_share.trace) return;
    printf(",\"progress\":{\"originTicks\":\"%llu\",\"elapsedTicks\":%llu,\"commitTicks\":[",
           fold_progress.origin,fold_progress.elapsed);
    for(uint64_t i=0;i<fold_progress.count;++i)
        printf("%s%llu",i?",":"",fold_progress.commits[i]);
    fputs("]}",stdout);
}

/* Calculate every boundary from the original clock, including after a late
   callback. The multiplication bound is checked before either thread starts. */
static uint64_t pace_target(const PaceSource *p,uint64_t index) {
    return pace_boundary(index,p->frequency,p->rate);
}
static int pace_elapsed(PaceSource *p,uint64_t *out) {
    LARGE_INTEGER now;
    if(!QueryPerformanceCounter(&now)||now.QuadPart<0||(uint64_t)now.QuadPart<p->origin) return 0;
    *out=(uint64_t)now.QuadPart-p->origin;
    return 1;
}
static DWORD pace_wait(PaceSource *p,HANDLE object) {
    HANDLE list[]={p->stop,object};
    return WaitForMultipleObjects(2,list,FALSE,INFINITE);
}
enum { PACE_CLOCK=1, PACE_IO, PACE_SYNC };
static DWORD WINAPI pace_produce(void *context) {
    PaceSource *p=context;
    LARGE_INTEGER origin;
    if(!QueryPerformanceCounter(&origin)||origin.QuadPart<0) return PACE_CLOCK;
    p->origin=(uint64_t)origin.QuadPart;
    for(uint64_t i=0;i<p->count;++i) {
        PaceSample *row=p->samples+i;
        uint64_t target=pace_target(p,i);
        for(;;) {
            if(!pace_elapsed(p,&row->wake)) return PACE_CLOCK;
            if(row->wake>=target) break;
            if(!pace_arm(p->timer,target-row->wake,p->frequency)) return PACE_CLOCK;
            DWORD state=pace_wait(p,p->timer);
            if(state==WAIT_OBJECT_0) return 0;
            if(state!=WAIT_OBJECT_0+1) return PACE_SYNC;
        }
        DWORD state=WaitForSingleObject(p->empty,0);
        if(state==WAIT_TIMEOUT) {
            row->blocked=1;
            state=pace_wait(p,p->empty);
            if(state==WAIT_OBJECT_0) return 0;
            if(state!=WAIT_OBJECT_0+1) return PACE_SYNC;
        } else if(state!=WAIT_OBJECT_0) return PACE_SYNC;
        if(WaitForSingleObject(p->stop,0)==WAIT_OBJECT_0) return 0;
        PaceSlot *slot=p->slots+i%PACE_SLOTS;
        uint64_t left=p->size-i*FOLD_CHUNK_BYTES;
        slot->length=(DWORD)(left<FOLD_CHUNK_BYTES?left:FOLD_CHUNK_BYTES);
        slot->index=i;
        if(!pace_elapsed(p,&row->read)) return PACE_CLOCK;
        for(DWORD n=0;n<slot->length;) {
            DWORD got=0;
            if(!ReadFile(p->file,slot->data+n,slot->length-n,&got,NULL)||!got) return PACE_IO;
            n+=got;
        }
        p->fetched+=slot->length;
        if(!pace_elapsed(p,&row->ready)) return PACE_CLOCK;
        if(!ReleaseSemaphore(p->full,1,NULL)) return PACE_SYNC;
    }
    return 0;
}

/* Registered after the file grant and heap handlers so that even a fatal
   evaluator exit joins the producer before releasing its file or memory. */
static int pace_release(void) {
    PaceSource *p=pace;
    if(!p||!p->stop) return 1;
    int ok=1;
    if(p->thread) {
        if(!SetEvent(p->stop)) ok=0;
        CancelSynchronousIo(p->thread);
        if(WaitForSingleObject(p->thread,INFINITE)!=WAIT_OBJECT_0) ok=0;
        if(!CloseHandle(p->thread)) ok=0;
    }
    if(p->timer&&!CloseHandle(p->timer)) ok=0;
    if(p->empty&&!CloseHandle(p->empty)) ok=0;
    if(p->full&&!CloseHandle(p->full)) ok=0;
    if(!CloseHandle(p->stop)) ok=0;
    p->stop=NULL;
    return ok;
}
static void pace_close(void) {
    if(!pace_release()) fprintf(stderr,"E_PACE_CLOSE\n");
}
static void pace_prepare(HANDLE file,uint64_t size) {
    if(!pace_rate) return;
    PaceSource *p=pace=om_alloc(sizeof(*p));
    p->file=file;
    p->size=size;
    p->count=(size+FOLD_CHUNK_BYTES-1)/FOLD_CHUNK_BYTES;
    p->frequency=fold_usage.frequency;
    p->rate=pace_rate;
    pace_validate(p->count,p->frequency,p->rate);
    if(p->count>MEMORY_LIMIT/sizeof(PaceSample))
        om_fail("E_RESOURCE","주기별 기록을 준비할 수 없습니다. 더 짧은 입력을 지정하세요.");
    if(!p->count) return;
    p->samples=om_alloc((size_t)p->count*sizeof(*p->samples));
    if(atexit(pace_close)) om_fail("E_PACE","주기 입력의 정리 절차를 등록하지 못했습니다.");
    p->stop=CreateEventW(NULL,TRUE,FALSE,NULL);
    if(!p->stop) om_fail("E_PACE","입력 중단 신호를 만들지 못했습니다.");
    p->empty=CreateSemaphoreW(NULL,PACE_SLOTS,PACE_SLOTS,NULL);
    p->full=CreateSemaphoreW(NULL,0,PACE_SLOTS,NULL);
    p->timer=pace_timer(&p->high_resolution);
    if(!p->empty||!p->full||!p->timer) om_fail("E_PACE","입력 보관함이나 타이머를 만들지 못했습니다.");
}

static void pace_start(void) {
    if(!pace||!pace->count) return;
    pace->thread=CreateThread(NULL,0,pace_produce,pace,0,NULL);
    if(!pace->thread) om_fail("E_PACE","주기 입력 작업을 시작할 수 없습니다.");
}
static void pace_take(uint64_t i) {
    HANDLE list[]={pace->full,pace->thread};
    DWORD state=WaitForMultipleObjects(2,list,FALSE,INFINITE);
    if(state!=WAIT_OBJECT_0) {
        DWORD code=0;
        if(state==WAIT_OBJECT_0+1 && GetExitCodeThread(pace->thread,&code)) {
            if(code==PACE_IO) om_fail("E_FILE_READ","주기 입력 파일을 끝까지 읽지 못했습니다.");
            if(code==PACE_CLOCK) om_fail("E_CLOCK","다음 조각의 시간을 확인하지 못했습니다.");
        }
        om_fail("E_PACE","입력 신호를 받기 전에 공급 작업이 멈췄습니다.");
    }
    PaceSample *row=pace->samples+i;
    row->start=fold_elapsed(pace->origin);
    row->cycles=task_run->gc.cycles;
    row->gc_ticks=fold_usage.collection;
}
static void pace_copy(uint64_t i,char *data,DWORD length) {
    PaceSlot *slot=pace->slots+i%PACE_SLOTS;
    if(slot->index!=i||slot->length!=length) om_fail("E_PACE","입력 조각의 번호나 길이가 다릅니다.");
    /* Reducers can retain any chunk across later calls. Never lend a reusable slot. */
    memcpy(data,slot->data,length);
    if(!ReleaseSemaphore(pace->empty,1,NULL)) om_fail("E_PACE","입력 칸을 반환하지 못했습니다.");
}
static void pace_done(uint64_t i) {
    PaceSample *row=pace->samples+i;
    row->done=fold_elapsed(pace->origin);
    row->cycles=task_run->gc.cycles-row->cycles;
    row->gc_ticks=fold_usage.collection-row->gc_ticks;
    if(row->wake<pace_target(pace,i)||row->read<row->wake||row->ready<row->read||
       row->start<row->ready||row->done<row->start||row->gc_ticks>row->done-row->start)
        om_fail("E_CLOCK","입력과 계산의 시간 순서가 맞지 않습니다.");
}
static void pace_emit(uint64_t chunks) {
    if(!pace) return;
    uint64_t misses=0,blocked=0,max_late=0;
    printf(",\"pace\":{\"bytesPerSecond\":%llu,\"blockBytes\":%d,\"slots\":%d,"
           "\"highResolution\":%s,\"fileBytes\":%llu,\"fetchedBytes\":%llu,\"samples\":[",
           pace->rate,FOLD_CHUNK_BYTES,PACE_SLOTS,pace->high_resolution?"true":"false",pace->size,pace->fetched);
    for(uint64_t i=0;i<chunks;++i) {
        PaceSample *r=pace->samples+i;
        uint64_t due=pace_target(pace,i+1);
        if(r->done>due) {
            ++misses;
            if(r->done-due>max_late) max_late=r->done-due;
        }
        blocked+=r->blocked;
        printf("%s{\"index\":%llu,\"release\":%llu,\"wake\":%llu,\"read\":%llu,"
               "\"ready\":%llu,\"start\":%llu,\"done\":%llu,\"deadline\":%llu,"
               "\"blocked\":%s,\"collections\":%zu,\"collectionTicks\":%llu}",
               i?",":"",i,pace_target(pace,i),r->wake,r->read,r->ready,r->start,r->done,due,
               r->blocked?"true":"false",r->cycles,r->gc_ticks);
    }
    printf("],\"blocked\":%llu,\"missed\":%llu,\"maxLateTicks\":%llu}",blocked,misses,max_late);
}
