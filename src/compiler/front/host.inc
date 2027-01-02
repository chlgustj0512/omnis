#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <ctype.h>
#include <setjmp.h>
#include <limits.h>
#include <fcntl.h>
#include <io.h>
#include "number.h"
#include "context_rules.h"
#ifdef OMNIS_BOOTSTRAP_BIND
#include "bootstrap/bind/local_vm.h"
#endif
#ifdef OMNIS_BOOTSTRAP_NATIVE
#include "bootstrap/lower/generator_vm.h"
#endif

/* MAX_NODES still bounds type handles and individual lookup batches.
   Function tables use the validated declaration count within a document. */
#define MAX_NODES 4096
#define OM_GROW_DOCUMENT 1
#define MAX_TOKENS 8192
#define OM_PATH_DEPTH 16
#define MAX_PARAMS 16
/* Result masks are relative to a single value. Neither this bound nor
   the legacy bytecode layout limits the number of pending declarations. */
#define OM_WIDE_LOCALS 1
#define OM_LEGACY_LOCAL_SLOTS 256
#define OM_RESULT_FIELDS 256
#define MAX_DEPTH 64
#define MEMORY_LIMIT (128u * 1024u * 1024u)
typedef struct Allocation {
    _Alignas(max_align_t) struct Allocation *next;
    size_t bytes;
    struct Allocation *bucket,*gray;
    /* Only growable lists in a limited run have a separate buffer. Keep
       the header stable. A scan never exceeds the 27-bit list capacity. */
    void *cells;
    unsigned mark:3,queued:1,scanned:28,visible;
} Allocation;
_Static_assert(sizeof(Allocation)==48 && MEMORY_LIMIT<(1u<<28),"allocation layout");
static void release_allocation(Allocation *p) {
    if(p->cells) free(p->cells);
    free(p);
}
#define OM_LIST_BUFFERS 1
static Allocation *allocations;
static size_t allocated;
/* Only a shared schedule needs reservations against its neighbours.
   A partitioned worker has already been admitted for the sum of its
   images' limits. Its optional meter observes usage, never grants it. */
typedef struct {
    _Atomic size_t *live;
    size_t peak,allocations,bytes;
} WorkerUsage;
#ifdef OMNIS_GENERATOR_EXPORT
typedef struct {
    _Atomic int *stop;
    WorkerUsage *partition;
    jmp_buf jump;
} ImageBoundary;
static _Thread_local ImageBoundary *image_boundary;
static inline WorkerUsage *worker_partition(void) {
    return image_boundary?image_boundary->partition:NULL;
}
#else
static inline WorkerUsage *worker_partition(void) { return NULL; }
#endif
static _Atomic size_t remaining_budget;
/* The driver sets this once before scheduling and clears it after all
   workers stop. No allocator, collector or jump runs under this lock. */
#ifdef OMNIS_GENERATOR_EXPORT
static int sharing_budget;
static SRWLOCK budget_lock=SRWLOCK_INIT;
static inline void budget_enter(void) { if(sharing_budget) AcquireSRWLockExclusive(&budget_lock); }
static inline void budget_leave(void) { if(sharing_budget) ReleaseSRWLockExclusive(&budget_lock); }
#else
enum { sharing_budget=0 };
static inline void budget_enter(void) {}
static inline void budget_leave(void) {}
#endif
static inline void cancel_storage(size_t bytes) {
    if(sharing_budget) atomic_fetch_add_explicit(&remaining_budget,bytes,memory_order_relaxed);
}
static inline void return_shared(size_t bytes) {
    WorkerUsage *worker=worker_partition();
    if(worker) {
        if(worker->live) atomic_fetch_sub_explicit(worker->live,bytes,memory_order_relaxed);
        return;
    }
    budget_enter();
    allocated-=bytes;
    budget_leave();
    cancel_storage(bytes);
}
#ifdef OMNIS_GENERATOR_EXPORT
static size_t retained_code_bytes;
#else
#define OM_REUSE_LIBRARY 1
static size_t retained_code_bytes,readback_reserved,unit_reserved;
static void drop_idle_units(void);
static char *keep_unit(Allocation *base,size_t bytes,const char *body);
typedef struct CheckedUnit CheckedUnit;
static CheckedUnit *pending_unit;
static void readback_drop(void);
#endif
static void discard_idle_code(void);
#ifndef OMNIS_GENERATOR_EXPORT
#define OMNIS_TYPE_ORIGINS
#define OM_REGION_CELLS 1
enum { BLOCK_NOTICE_BYTES=512 };
#endif
typedef struct {
    jmp_buf jump;
    const char *code;
    char *message;
    const char *file,*path,*id;
    int line,keep_contract;
    const struct Node *contract;
    const char *type_problem;
#ifdef OMNIS_TYPE_ORIGINS
    struct OutputOrigin *outputs;
#endif
} ReviewFailure;
#include "seed/execution.inc"
#include "memory_budget.inc"
/* Idle compiler caches can only be evicted during serial use. A soft
   query is a snapshot, never an entitlement to the space it saw. */
static size_t shared_available(void) {
    /* The private cap alone controls collection and growth. Never read
       host totals or spend a peer's unused allowance during a worker turn. */
    if(worker_partition()) return SIZE_MAX;
    if(sharing_budget) return atomic_load_explicit(&remaining_budget,memory_order_relaxed);
#ifdef OMNIS_GENERATOR_EXPORT
    return om_available(retained_code_bytes);
#else
    return om_available(retained_code_bytes+readback_reserved+unit_reserved);
#endif
}
static size_t available_bytes(void) {
    size_t shared=shared_available(),local=om_image_remaining();
    return local<shared?local:shared;
}
static void make_room(size_t required) {
    if(sharing_budget||worker_partition()) return;
#ifndef OMNIS_GENERATOR_EXPORT
    if(unit_reserved && required>available_bytes()) drop_idle_units();
    if(readback_reserved && required>available_bytes()) readback_drop();
#endif
    if(retained_code_bytes && required>available_bytes()) discard_idle_code();
}
static size_t room_for(size_t required) {
    make_room(required);
    return available_bytes();
}
#ifdef OMNIS_GENERATOR_EXPORT
/* Additional input location for a synchronous table callback. Zero
   outside it. The ordinary instruction still owns the source and ID. */
static uint64_t executing_record;
/* Space prepared per image, not taken from another worker on failure. */
enum { IMAGE_NOTICE_BYTES=512 };
#endif
/* A fatal exit may interrupt any program. The command frees only its
   own list here, without consulting a potentially unwound task stack. */
static void cleanup(void) { release_list(&allocations,NULL); allocated=0; }
/* Read-only checks may trap a refusal. Only a handler reporting before
   document teardown can borrow a declaration. Allocation and internal
   failures still abort the command. */
struct Node;
static const struct Node *checking_contract;
#ifndef OMNIS_GENERATOR_EXPORT
typedef struct { const char *text,*json; } TypeDetail;
static TypeDetail take_type_detail(int explain,int json);
#endif
static void print_contract(FILE *stream,const struct Node *n);
_Noreturn void om_fail(const char *code, const char *format, ...) {
    ReviewFailure *failure=task_run->failure;
#ifdef OM_REGION_CELLS
    /* Parallel blocks share the checked document, never the host's
       diagnostic stack or allocator. The host reports after all joins. */
    if(task_run!=&primary_tasks) {
        va_list args; va_start(args,format);
        int n=vsnprintf(failure->message,BLOCK_NOTICE_BYTES,format,args); va_end(args);
        failure->code=code;
        if(n<0 || n>=BLOCK_NOTICE_BYTES) {
            failure->code="E_INTERNAL";
            strcpy(failure->message,"계산 구간 오류 문구를 보존할 수 없습니다.");
        }
        longjmp(failure->jump,1);
    }
#endif
    /* A diagnostic may unwind the checker and start another document.
       Never leave the previous declaration active on a recovery path. */
    const struct Node *contract=NULL;
    if(task_run==&primary_tasks) {
        contract=checking_contract;
        checking_contract=NULL;
    }
    if(contract && strcmp(code,"E_TYPE") && strcmp(code,"E_RANGE")) contract=NULL;
    const char *extra="";
#ifdef OMNIS_TYPE_ORIGINS
    /* Detach the expression stack before any jump, even for non-type errors. */
    int keep=failure&&failure->keep_contract;
    TypeDetail detail=take_type_detail(!strcmp(code,"E_TYPE")&&(!failure||keep),keep);
    if(detail.text) extra=detail.text;
    if(keep) failure->type_problem=detail.json;
#endif
    if(task_run->trap&&!strcmp(code,"E_RESOURCE")) longjmp(*task_run->trap,1);
#ifdef OMNIS_GENERATOR_EXPORT
    if(worker_partition() && failure && strcmp(code,"E_INTERNAL")) {
        /* The verified source and entry path live through publication.
           Format before unwinding, without copying a potentially long
           source path or allocating out of a neighbour's allowance. */
        va_list args; va_start(args,format);
        int n=vsnprintf(failure->message,IMAGE_NOTICE_BYTES,format,args); va_end(args);
        if(n>=0 && n<IMAGE_NOTICE_BYTES) {
            SourceLocation site=task_run->site;
            failure->code=code;
            failure->file=site.file; failure->path=site.path;
            failure->line=site.line; failure->id=site.id;
            longjmp(failure->jump,1);
        }
        /* Never publish a truncated error. Print the original below. */
        failure=NULL;
    }
#endif
    if(failure&&strcmp(code,"E_INTERNAL")) {
        /* Failure to capture a diagnostic is fatal, even if the fault
           originated inside a child with a local resource trap. */
        task_run->trap=NULL;
        /* A terminal diagnostic belongs to the host report. Capturing it
           must not recursively fault on the interrupted image's quota. */
#ifdef OMNIS_GENERATOR_EXPORT
        task_run->private_heap=0;
#endif
        va_list args; va_start(args,format);
        int length=vsnprintf(NULL,0,format,args); va_end(args);
        if(length<0) om_fail("E_INTERNAL","검사 오류 메시지를 구성할 수 없습니다.");
        char *message=om_alloc((size_t)length+strlen(extra)+1);
        va_start(args,format); vsnprintf(message,(size_t)length+1,format,args); va_end(args);
        strcpy(message+length,extra);
        failure->code=code; failure->message=message;
        /* Capture the location before unwinding the failing document check. */
        capture_position(failure);
        if(failure->keep_contract) failure->contract=contract;
        longjmp(failure->jump,1);
    }
    int status=!strcmp(code,"E_RESOURCE")?3:2;
#ifdef OMNIS_GENERATOR_EXPORT
    /* Only the first fatal error prints. Use the live arguments and site
       directly, even if allocating the ordinary diagnostic just failed. */
    if(image_boundary) {
        int open=0;
        if(!atomic_compare_exchange_strong(image_boundary->stop,&open,status))
            longjmp(image_boundary->jump,1);
    }
#endif
    fprintf(stderr,"%s:%d [%s] %s: ",task_run->site.file,task_run->site.line,task_run->site.path,code);
    va_list args; va_start(args,format); vfprintf(stderr,format,args); va_end(args);
    fputs(extra,stderr);
#ifdef OMNIS_GENERATOR_EXPORT
    if(executing_record) fprintf(stderr," [표의 %llu번째 기록]",(unsigned long long)executing_record);
#endif
    if(task_run->site.id)
        fprintf(stderr," [id=%s]",task_run->site.id);
    fputc('\n',stderr);
    if(contract) print_contract(stderr,contract);
#ifdef OMNIS_GENERATOR_EXPORT
    if(image_boundary) longjmp(image_boundary->jump,1);
#endif
    exit(status);
}
static inline void require_allocation_allowed(void) {
#ifndef OMNIS_GENERATOR_EXPORT
    if(region_guarded()) om_fail("E_REGION_GUARD","계산 구간 안에서 메모리 할당을 요청했습니다.");
#endif
}
static _Noreturn void allocation_failure(const char *message) {
    /* A size overflow can refuse a request before new_storage. Keep
       the private worker's handler installed through that refusal. */
    require_allocation_allowed();
    /* An admission or child trap can recover and keep running. In that
       case the outer image still needs its diagnostic handler. */
    if(!task_run->trap) task_run->failure=NULL;
    om_fail("E_RESOURCE","%s",message);
}
/* Claim a minimum plus as many optional whole cells as fit. The
   refusal belongs to the smaller allowance. Only a shared budget can
   tie a private limit, in which case the host owns the refusal.
   A null reason requests a recoverable refusal. */
static size_t reserve_storage(size_t minimum,size_t extra,size_t width,const char *reason) {
    if(reason) make_room(minimum);
    size_t local=om_image_remaining(),shared=shared_available();
    for(;;) {
        size_t room=local<shared?local:shared;
        if(minimum>room) {
            if(!reason) return 0;
            if(local<shared)
                om_fail("E_RESOURCE","개별 프로그램의 실행 메모리 한도를 넘었습니다 (--image-memory).");
            allocation_failure(om_memory_reason(reason));
        }
        size_t bytes=minimum;
        if(extra) {
            size_t fit=(room-minimum)/width;
            bytes+=(extra<fit?extra:fit)*width;
        }
        if(!sharing_budget||atomic_compare_exchange_weak_explicit(&remaining_budget,&shared,shared-bytes,
                                                                memory_order_relaxed,memory_order_relaxed))
            return bytes;
        /* A peer won. Recompute both the optional capacity and the
           refusal owner using the newly observed balance. */
    }
}
/* A reservation cannot outlive this call, even on a failed second
   allocation. No incomplete header is visible to the collector. */
static void *new_storage(size_t minimum,size_t extra,size_t width,size_t separate_at,const char *reason) {
    require_allocation_allowed();
    size_t bytes=reserve_storage(minimum,extra,width,reason);
    if(!bytes) return NULL;
    Allocation *p=calloc(1,separate_at?separate_at:bytes);
    if(!p) {
        cancel_storage(bytes);
        allocation_failure("메모리를 확보할 수 없습니다.");
    }
    if(separate_at) {
        p->cells=calloc(1,bytes-separate_at);
        if(!p->cells) {
            free(p);
            cancel_storage(bytes);
            allocation_failure("목록을 저장할 메모리가 부족합니다.");
        }
    }
    p->bytes=bytes;
    commit_storage(bytes,p);
    return p+1;
}
void *om_alloc(size_t bytes) {
    const char *reason="씨앗 실행기의 메모리 예산(128 MiB)을 넘었습니다.";
    if(bytes>SIZE_MAX-sizeof(Allocation)) allocation_failure(om_memory_reason(reason));
    return new_storage(sizeof(Allocation)+bytes,0,1,0,reason);
}
char *om_copy(const char *s,size_t n) { char *p=om_alloc(n+1); memcpy(p,s,n); return p; }
static int equal(const char *a,const char *b) { return !strcmp(a,b); }
#include "seed/utf8_windows.inc"
