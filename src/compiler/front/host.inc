#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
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
#include "memory_budget.inc"
#ifdef OMNIS_GENERATOR_EXPORT
static size_t shared_available(void) { return om_available(retained_code_bytes); }
#else
static size_t shared_available(void) { return om_available(retained_code_bytes+readback_reserved+unit_reserved); }
#endif
static size_t available_bytes(void) {
    size_t shared=shared_available(),local=om_image_remaining();
    return local<shared?local:shared;
}
static size_t room_for(size_t required) {
#ifndef OMNIS_GENERATOR_EXPORT
    if(unit_reserved && required>available_bytes()) drop_idle_units();
    if(readback_reserved && required>available_bytes()) readback_drop();
#endif
    if(retained_code_bytes && required>available_bytes()) discard_idle_code();
    return available_bytes();
}
#include "seed/execution.inc"
#ifdef OMNIS_GENERATOR_EXPORT
/* Additional input location for a synchronous table callback. Zero
   outside it. The ordinary instruction still owns the source and ID. */
static uint64_t executing_record;
#endif
static void release_since(Allocation *base,size_t base_bytes) {
    while(allocations!=base) { Allocation *p=allocations; allocations=p->next; release_allocation(p); }
    allocated=base_bytes;
}
static void cleanup(void) { release_since(NULL,0); }
/* Read-only checks may trap a refusal. Only a handler reporting before
   document teardown can borrow a declaration. Allocation and internal
   failures still abort the command. */
struct Node;
static const struct Node *checking_contract;
#ifndef OMNIS_GENERATOR_EXPORT
#define OMNIS_TYPE_ORIGINS
typedef struct { const char *text,*json; } TypeDetail;
static TypeDetail take_type_detail(int explain,int json);
#endif
static void print_contract(FILE *stream,const struct Node *n);
typedef struct {
    jmp_buf jump;
    const char *code,*message,*file,*path,*id;
    int line,keep_contract;
    const struct Node *contract;
    const char *type_problem;
#ifdef OMNIS_TYPE_ORIGINS
    struct OutputOrigin *outputs;
#endif
} ReviewFailure;
static ReviewFailure *review_failure;
_Noreturn void om_fail(const char *code, const char *format, ...) {
    /* A diagnostic may unwind the checker and start another document.
       Never leave the previous declaration active on a recovery path. */
    const struct Node *contract=checking_contract;
    checking_contract=NULL;
    if(contract && strcmp(code,"E_TYPE") && strcmp(code,"E_RANGE")) contract=NULL;
    const char *extra="";
#ifdef OMNIS_TYPE_ORIGINS
    /* Detach the expression stack before any jump, even for non-type errors. */
    int keep=review_failure&&review_failure->keep_contract;
    TypeDetail detail=take_type_detail(!strcmp(code,"E_TYPE")&&(!review_failure||keep),keep);
    if(detail.text) extra=detail.text;
    if(keep) review_failure->type_problem=detail.json;
#endif
    if(task_resource_trap&&!strcmp(code,"E_RESOURCE")) longjmp(*task_resource_trap,1);
    if(review_failure&&strcmp(code,"E_INTERNAL")) {
        /* Failure to capture a diagnostic is fatal, even if the fault
           originated inside a child with a local resource trap. */
        task_resource_trap=NULL;
        /* A terminal diagnostic belongs to the host report. Capturing it
           must not recursively fault on the interrupted image's quota. */
        if(om_policy) om_policy->image.limit=0;
        va_list args; va_start(args,format);
        int length=vsnprintf(NULL,0,format,args); va_end(args);
        if(length<0) om_fail("E_INTERNAL","검사 오류 메시지를 구성할 수 없습니다.");
        char *message=om_alloc((size_t)length+strlen(extra)+1);
        va_start(args,format); vsnprintf(message,(size_t)length+1,format,args); va_end(args);
        strcpy(message+length,extra);
        review_failure->code=code; review_failure->message=message;
        /* Capture the location before unwinding the failing document check. */
        review_failure->file=om_copy(source_name,strlen(source_name));
        review_failure->path=om_copy(current_path,strlen(current_path));
        review_failure->line=current_line;
        if(review_failure->keep_contract) review_failure->contract=contract;
        if(located_id&&located_file==source_name&&located_path==current_path)
            review_failure->id=om_copy(located_id,strlen(located_id));
        longjmp(review_failure->jump,1);
    }
    fprintf(stderr,"%s:%d [%s] %s: ",source_name,current_line,current_path,code);
    va_list args; va_start(args,format); vfprintf(stderr,format,args); va_end(args);
    fputs(extra,stderr);
#ifdef OMNIS_GENERATOR_EXPORT
    if(executing_record) fprintf(stderr," [표의 %llu번째 기록]",(unsigned long long)executing_record);
#endif
    if(located_id&&located_file==source_name&&located_path==current_path)
        fprintf(stderr," [id=%s]",located_id);
    fputc('\n',stderr);
    if(contract) print_contract(stderr,contract);
    exit(!strcmp(code,"E_RESOURCE")?3:2);
}
static _Noreturn void allocation_failure(const char *message) {
    /* An admission or child trap can recover and keep running. In that
       case the outer image still needs its diagnostic handler. */
    if(!task_resource_trap) review_failure=NULL;
    om_fail("E_RESOURCE","%s",message);
}
/* Soft reservations can inspect room_for without raising an error.
   Mandatory allocations fail at the tighter boundary. A tie, arithmetic
   overflow or actual allocator failure keeps the host failure policy. */
static _Noreturn void budget_failure(const char *legacy) {
    if(om_image_remaining()<shared_available())
        om_fail("E_RESOURCE","개별 프로그램의 실행 메모리 한도를 넘었습니다 (--image-memory).");
    allocation_failure(om_memory_reason(legacy));
}
void *om_alloc(size_t bytes) {
#ifndef OMNIS_GENERATOR_EXPORT
    if(om_region_running||om_blocks_active) om_fail("E_REGION_GUARD","계산 구간 안에서 메모리 할당을 요청했습니다.");
#endif
    if(bytes>SIZE_MAX-sizeof(Allocation))
        allocation_failure(om_memory_reason("씨앗 실행기의 메모리 예산(128 MiB)을 넘었습니다."));
    if(bytes+sizeof(Allocation)>room_for(bytes+sizeof(Allocation)))
        budget_failure("씨앗 실행기의 메모리 예산(128 MiB)을 넘었습니다.");
    Allocation *p=calloc(1,sizeof(*p)+bytes);
    if(!p) allocation_failure("메모리를 확보할 수 없습니다.");
    p->next=allocations; p->bytes=sizeof(*p)+bytes;
    allocations=p; allocated+=p->bytes; om_memory_sample(p->bytes);
    return p+1;
}
char *om_copy(const char *s,size_t n) { char *p=om_alloc(n+1); memcpy(p,s,n); return p; }
static int equal(const char *a,const char *b) { return !strcmp(a,b); }
#include "seed/utf8_windows.inc"
