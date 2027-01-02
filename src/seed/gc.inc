/* Non-moving mark/sweep for one exclusively owned heap. Only allocations during
   evaluation are collectible. Syntax, constants and cached code can own
   pointers without a runtime allocation header. Never probe those headers. */
typedef struct GcRoot {
    struct GcRoot *prev;
    const Value *values;
    int count;
} GcRoot;
/* Only a command mixes persistent compiler allocations and run data
   in one list. An image's entire list is collectible, with no prefix. */
static Allocation *gc_base;
static size_t gc_base_bytes;
static Allocation *gc_boundary(void) { return image_memory()?NULL:gc_base; }
static size_t gc_live_for(TaskRuntime *run) {
    const ImageMemory *m=image_memory_for(run);
    return m?m->live:allocated-gc_base_bytes;
}
static size_t gc_live_bytes(void) { return gc_live_for(task_run); }
/* A pass owns both the index and the work list. Suspended programs keep
   neither. The bounded stack space is independent of heap size and does
   not require an allocation from the heap being collected. */
#define GC_BUCKETS 8192u
typedef struct {
    Allocation *buckets[GC_BUCKETS],*gray;
} GcScan;
enum { GC_RAW=1, GC_VALUE, GC_STORAGE, GC_RECEIPT, GC_ISSUE_LINK, GC_CHANNEL, GC_CHUNK };
#ifdef OM_LIST_BUFFERS
_Static_assert(GC_CHUNK<8,"allocation mark width");
#endif
static size_t channel_charge(const void *cell);
static void gc_core_roots(GcScan *scan);
static void gc_prune_channels(void);
static void gc_push(GcRoot *root,const Value *v,int count) {
    *root=(GcRoot){task_run->temps,v,count}; task_run->temps=root;
}
static void gc_pop(GcRoot *root) { task_run->temps=root->prev; }
static unsigned gc_hash(const void *p) {
    uint64_t x=((uint64_t)(uintptr_t)p>>3)*UINT64_C(11400714819323198485);
    return (unsigned)(x>>(64-13));
}
static void gc_mark(GcScan *scan,const void *ptr,unsigned tag,unsigned length) {
    if(!ptr) return;
    Allocation *a=scan->buckets[gc_hash(ptr)];
    while(a&&(const void *)(a+1)!=ptr) a=a->bucket;
    if(!a) {
        if(tag!=GC_RAW) om_fail("E_INTERNAL","실행 값의 저장 공간을 찾지 못했습니다.");
        return; /* stack roots, literal digits, immutable text */
    }
    if(a->mark&&a->mark!=tag) om_fail("E_INTERNAL","실행 값의 저장 종류가 다릅니다.");
    a->mark=tag;
    if(length>a->visible) {
        a->visible=length;
        if(!a->queued) {
            a->gray=scan->gray; scan->gray=a; a->queued=1;
        }
    }
}
static void gc_value(GcScan *scan,const Value *v) {
    Type t=v->inline_type?v->inline_type:v->type;
#ifdef OMNIS_CHANNEL_CHOICES
    if(v->inner_inline) t=v->inner_inline; /* ok(some(inline leaf)) */
#endif
    if(numeric(t)||machine_scalar(t)) {
        if(!v->number.word) {
            gc_mark(scan,v->number.num.d,GC_RAW,0);
            gc_mark(scan,v->number.den.d,GC_RAW,0);
        }
    } else if(run_types()[t].family==F_FILE_CHUNK) gc_mark(scan,v->text,task_run->io.chunks.enabled?GC_CHUNK:GC_RAW,0);
    else if(t==TY_TEXT) gc_mark(scan,v->text,GC_RAW,0);
    else if(t>=FIRST_COMPOUND) {
        Family f=run_types()[t].family;
        if(f==F_LIST||f==F_ARRAY||f==F_RECORD) gc_mark(scan,v->storage,GC_STORAGE,v->length);
        else if(channel_end(f)) gc_mark(scan,v->payload,GC_CHANNEL,1);
        else if(file_family(f)) return; /* Opaque scalar tokens, no host pointers. */
        else if(f==F_TASK||f==F_ISSUE) gc_mark(scan,v->payload,GC_RECEIPT,1);
        else gc_mark(scan,v->payload,GC_VALUE,1);
    }
}
static void gc_threshold(void) {
    size_t live=gc_live_bytes(),growth=live;
    if(growth<4u*1024u*1024u) growth=4u*1024u*1024u;
    size_t half=available_bytes()/2;
    if(growth>half) growth=half;
#ifdef OMNIS_FOLD_BUDGET
    if(fold_usage.growth_limit&&growth>fold_usage.growth_limit) growth=fold_usage.growth_limit;
#endif
    task_run->gc.next_bytes=live+(growth?growth:1);
}
static void gc_begin(void) {
    if(!image_memory()) {
        gc_base=allocations;
        gc_base_bytes=allocated;
    }
    task_run->io.chunks.used=task_run->io.chunks.peak=task_run->io.chunks.parks=task_run->io.chunks.refusals=0;
    task_run->gc=(GcState){0};
    gc_threshold();
}
static void gc_peak(void) {
    size_t current=gc_live_bytes();
    if(current>task_run->gc.peak) task_run->gc.peak=current;
}
static void om_gc_index(GcScan *scan,Allocation *a) {
    unsigned h=gc_hash(a+1);
    a->bucket=scan->buckets[h]; scan->buckets[h]=a;
    a->mark=a->queued=a->visible=a->scanned=0;
}
static void gc_collect_before(Allocation *boundary) {
#ifdef OM_REGION_CELLS
    if(region_guarded()) om_fail("E_REGION_GUARD","계산 구간 안에서 메모리 회수를 요청했습니다.");
#endif
#ifdef OMNIS_FOLD_BUDGET
    uint64_t fold_begin=fold_usage.enabled?fold_clock():0;
#endif
    gc_peak(); task_run->gc.cycles++;
    task_run->channel_reserved=0;
    GcScan pass={0};
    GcScan *scan=&pass;
    Allocation **head=allocation_head(),*base=gc_boundary();
    for(Allocation *a=*head;a!=base;a=a->next) om_gc_index(scan,a);
    /* An unfinished arithmetic operation owns every new digit buffer.
       These raw buffers cannot point to older values. */
    for(Allocation *a=*head;a!=boundary;a=a->next) a->mark=GC_RAW;
#ifdef OM_REGION_CELLS
    if(task_run->region.input) om_gc_index(scan,(Allocation *)task_run->region.input-1);
    if(task_run->region.result) om_gc_index(scan,(Allocation *)task_run->region.result-1);
    for(Allocation *a=task_run->region.arrays;a;a=a->next) om_gc_index(scan,a);
#endif
    gc_core_roots(scan);
    for(GcRoot *r=task_run->temps;r;r=r->prev) {
        gc_mark(scan,r->values,GC_RAW,0);
        for(int i=0;i<r->count;++i) gc_value(scan,r->values+i);
    }
    while(scan->gray) {
        Allocation *a=scan->gray; scan->gray=a->gray; a->queued=0;
        unsigned begin=a->scanned,end=a->visible;
        a->scanned=end;
        if(a->mark==GC_CHANNEL) {
            task_run->channel_reserved+=channel_charge(a+1);
            gc_value(scan,(Value *)(a+1));
        } else if(a->mark==GC_VALUE) gc_value(scan,(Value *)(a+1));
        else if(a->mark==GC_RECEIPT) {
            TaskReceipt *receipt=(TaskReceipt *)(a+1);
            gc_value(scan,&receipt->result); gc_mark(scan,receipt->first,GC_ISSUE_LINK,1);
        } else if(a->mark==GC_ISSUE_LINK) {
            TaskIssueLink *link=(TaskIssueLink *)(a+1);
            gc_mark(scan,link->child,GC_RECEIPT,1); gc_mark(scan,link->next,GC_ISSUE_LINK,1);
        } else {
            ListStorage *storage=(ListStorage *)(a+1);
            if(end>storage->used) om_fail("E_INTERNAL","보관된 목록의 길이가 범위를 넘었습니다.");
            /* Mark each reachable page, but only the visible prefix.
               Only packed numeric leaves have no child values to trace. */
#ifdef OMNIS_PAGED_LISTS
            if(storage->tier) {
                unsigned span=storage->capacity/PAGE_FAN;
                for(unsigned k=begin/span;k*span<end;++k) {
                    unsigned live=end-k*span;
                    ListStorage *child=page_rows(storage)[k];
                    if(!child||child->tier+1!=storage->tier)
                        om_fail("E_INTERNAL","목록의 묶음 단계가 맞지 않습니다.");
                    gc_mark(scan,child,GC_STORAGE,live<span?live:span);
                }
                continue;
            }
#endif
#ifdef OM_TYPED_CELLS
            if(storage->views) {
                for(unsigned i=begin;i<end;++i) {
                    ListView view=list_view_at(storage,i);
                    gc_mark(scan,view.storage,GC_STORAGE,view.length);
                }
                continue;
            }
#endif
#ifdef OMNIS_PACKED_LISTS
            if(storage->packed) continue;
#endif
#ifdef OM_LIST_BUFFERS
            Value *items=flat_items(storage);
#else
            Value *items=storage->items;
#endif
            for(unsigned i=begin;i<end;++i) gc_value(scan,&items[i]);
        }
    }
    gc_prune_channels();
    task_run->io.chunks.used=0;
    size_t freed=0;
    Allocation **cursor=head;
    while(*cursor!=base) {
        Allocation *a=*cursor;
        if(a->mark) {
            if(a->mark==GC_CHUNK) task_run->io.chunks.used+=a->bytes;
            /* Shared immutable views can expose different prefixes. Only
               the longest reachable one may keep child values alive. */
            if(a->mark==GC_STORAGE) ((ListStorage *)(a+1))->used=a->visible;
            cursor=&a->next;
        } else {
            *cursor=a->next;
            freed+=a->bytes;
#ifdef OMNIS_GC_STRESS
#ifdef OM_LIST_BUFFERS
            if(a->cells) memset(a->cells,0xdd,a->bytes-sizeof(*a)-sizeof(ListStorage));
            else
#endif
            memset(a+1,0xdd,a->bytes-sizeof(*a));
#endif
            release_allocation(a);
        }
    }
    if(freed) return_bytes(freed);
    task_run->gc.reclaimed+=freed;
    gc_threshold();
#ifdef OMNIS_FOLD_BUDGET
    if(fold_usage.enabled) fold_gc_elapsed(fold_begin);
#endif
}
static void gc_collect(void) { gc_collect_before(*allocation_head()); }
#ifdef OM_LIST_BUFFERS
/* Call only at a safe point with an outstanding allocation. The mark
   pass includes aliases, iterators and suspended tasks. Resizing never
   runs inside that pass, or for a speculative estimate of a page tree. */
static Allocation *gc_trim(size_t need,Allocation *a) {
    if(need<=available_bytes()) return a;
    size_t before=gc_live_bytes();
    for(;a!=gc_boundary();a=a->next) {
        if(!a->cells) continue;
        ListStorage *s=(ListStorage *)(a+1);
        if(s->used && s->used<s->capacity && resize_list_buffer(s,s->used) &&
           need<=available_bytes()) { a=a->next; break; }
    }
    task_run->gc.reclaimed+=before-gc_live_bytes();
    gc_threshold();
    return a;
}
#endif
static void gc_room(size_t need) {
    gc_collect();
#ifdef OM_LIST_BUFFERS
    (void)gc_trim(need,*allocation_head());
#else
    (void)need;
#endif
}
/* No collection inside the general allocator. The numeric kernel can
   request one collection at an actual shortage without replaying ticks.
   Only raw digits are added until it returns, so later shortages can
   resume the same trim pass. No cursor survives a trap or a yield. */
typedef struct {
    NumberRoom room;
    Allocation *cursor;
    const Value *left,*right;
    int collected;
} ArithmeticRoom;
static void prepare_digits(NumberRoom *room,size_t bytes) {
    size_t need=sizeof(Allocation)+bytes; /* bounded by MAX_LIMBS + carry */
    if(need<=room_for(need)) return;
    ArithmeticRoom *op=(ArithmeticRoom *)room;
    if(!op->collected) {
        GcRoot left,right;
        gc_push(&left,op->left,1);
        gc_push(&right,op->right,1);
        gc_collect_before(op->cursor);
        gc_pop(&right);
        gc_pop(&left);
        op->collected=1;
        op->cursor=*allocation_head();
    }
#ifdef OM_LIST_BUFFERS
    op->cursor=gc_trim(need,op->cursor);
    if(op->cursor==gc_boundary()) room->prepare=NULL;
#else
    room->prepare=NULL;
#endif
}
static Number gc_arithmetic(const char *op,const Value *a,const Value *b) {
    ArithmeticRoom scratch={{prepare_digits},*allocation_head(),a,b,0};
    return num_binary_in(&scratch.room,op,a->number,b->number);
}
/* Exact allocations for unary conversions may still have a temporary
   operand held only by the source evaluator. A zero count denotes a raw
   table. Collect here, at a known safe boundary, never in om_alloc. */
static void gc_room_for_result(size_t bytes,const Value *input,int count) {
    if(bytes>SIZE_MAX-sizeof(Allocation)||bytes+sizeof(Allocation)<=available_bytes()) return;
    GcRoot keep;
    gc_push(&keep,input,count);
    gc_room(bytes+sizeof(Allocation));
    gc_pop(&keep);
}
static int gc_due_for(TaskRuntime *run) {
#ifdef OMNIS_GC_STRESS
    (void)run;
    return 1;
#else
    return gc_live_for(run)>=run->gc.next_bytes;
#endif
}
static int gc_due(void) { return gc_due_for(task_run); }
static void gc_safe(void) { if(gc_due()) gc_collect(); }
