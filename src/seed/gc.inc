/* Single-threaded non-moving mark/sweep. Only the allocations made during
   evaluation are collectible. Syntax, constants and cached code can own
   pointers without a runtime allocation header. Never probe those headers. */
typedef struct GcRoot {
    struct GcRoot *prev;
    const Value *values;
    int count;
} GcRoot;
static GcRoot *gc_roots;
static Allocation *gc_base,*gc_gray;
static size_t gc_base_bytes,gc_next;
typedef struct { size_t cycles,reclaimed,peak; } GcStats;
static GcStats gc_stats;
/* Bounded index and intrusive work list: collection allocates no memory.
   Even the traversal of deeply nested or shared values uses no recursion. */
#define GC_BUCKETS 8192u
static Allocation *gc_buckets[GC_BUCKETS];
enum { GC_RAW=1, GC_VALUE, GC_STORAGE, GC_RECEIPT, GC_ISSUE_LINK, GC_CHANNEL, GC_CHUNK };
static struct {
    int enabled;
    size_t limit,used,peak;
    unsigned parks,refusals;
} chunk_pool;
#ifdef OM_LIST_BUFFERS
_Static_assert(GC_CHUNK<8,"allocation mark width");
#endif
static size_t channel_budget=MEMORY_LIMIT;
static size_t channel_charge(const void *cell);
static void gc_core_roots(void);
static void gc_prune_channels(void);
static void gc_push(GcRoot *root,const Value *v,int count) {
    *root=(GcRoot){gc_roots,v,count}; gc_roots=root;
}
static void gc_pop(GcRoot *root) { gc_roots=root->prev; }
static unsigned gc_hash(const void *p) {
    uint64_t x=((uint64_t)(uintptr_t)p>>3)*UINT64_C(11400714819323198485);
    return (unsigned)(x>>(64-13));
}
static void gc_mark(const void *ptr,unsigned tag,unsigned length) {
    if(!ptr) return;
    Allocation *a=gc_buckets[gc_hash(ptr)];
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
            a->gray=gc_gray; gc_gray=a; a->queued=1;
        }
    }
}
static void gc_value(const Value *v) {
    Type t=v->inline_type?v->inline_type:v->type;
#ifdef OMNIS_CHANNEL_CHOICES
    if(v->inner_inline) t=v->inner_inline; /* ok(some(inline leaf)) */
#endif
    if(numeric(t)||machine_scalar(t)) {
        if(!v->number.word) {
            gc_mark(v->number.num.d,GC_RAW,0);
            gc_mark(v->number.den.d,GC_RAW,0);
        }
    } else if(types[t].family==F_FILE_CHUNK) gc_mark(v->text,chunk_pool.enabled?GC_CHUNK:GC_RAW,0);
    else if(t==TY_TEXT) gc_mark(v->text,GC_RAW,0);
    else if(t>=FIRST_COMPOUND) {
        Family f=types[t].family;
        if(f==F_LIST||f==F_ARRAY||f==F_RECORD) gc_mark(v->storage,GC_STORAGE,v->length);
        else if(channel_end(f)) gc_mark(v->payload,GC_CHANNEL,1);
        else if(file_family(f)) return; /* Opaque scalar tokens, no host pointers. */
        else if(f==F_TASK||f==F_ISSUE) gc_mark(v->payload,GC_RECEIPT,1);
        else gc_mark(v->payload,GC_VALUE,1);
    }
}
static void gc_threshold(void) {
    size_t growth=allocated-gc_base_bytes;
    if(growth<4u*1024u*1024u) growth=4u*1024u*1024u;
    if(growth>available_bytes()/2) growth=available_bytes()/2;
#ifdef OMNIS_FOLD_BUDGET
    if(fold_usage.growth_limit&&growth>fold_usage.growth_limit) growth=fold_usage.growth_limit;
#endif
    gc_next=allocated+(growth?growth:1);
}
static void gc_begin(void) {
    gc_base=allocations; gc_base_bytes=allocated;
    chunk_pool.used=chunk_pool.peak=chunk_pool.parks=chunk_pool.refusals=0;
    memset(&gc_stats,0,sizeof(gc_stats));
    gc_threshold();
}
static void gc_peak(void) {
    size_t current=allocated-gc_base_bytes;
    if(current>gc_stats.peak) gc_stats.peak=current;
}
static void om_gc_index(Allocation *a) {
    unsigned h=gc_hash(a+1);
    a->bucket=gc_buckets[h]; gc_buckets[h]=a;
    a->mark=a->queued=a->visible=a->scanned=0;
}
static void gc_collect(void) {
#ifdef OM_REGION_CELLS
    if(om_region_running||om_blocks_active) om_fail("E_REGION_GUARD","계산 구간 안에서 메모리 회수를 요청했습니다.");
#endif
#ifdef OMNIS_FOLD_BUDGET
    uint64_t fold_begin=fold_usage.enabled?fold_clock():0;
#endif
    gc_peak(); gc_stats.cycles++;
    task_run->channel_reserved=0;
    memset(gc_buckets,0,sizeof(gc_buckets));
    for(Allocation *a=allocations;a!=gc_base;a=a->next) om_gc_index(a);
#ifdef OM_REGION_CELLS
    if(om_region_input) om_gc_index((Allocation *)om_region_input-1);
    if(om_region_result) om_gc_index((Allocation *)om_region_result-1);
#endif
    gc_core_roots();
    for(GcRoot *r=gc_roots;r;r=r->prev) {
        gc_mark(r->values,GC_RAW,0);
        for(int i=0;i<r->count;++i) gc_value(r->values+i);
    }
    while(gc_gray) {
        Allocation *a=gc_gray; gc_gray=a->gray; a->queued=0;
        unsigned begin=a->scanned,end=a->visible;
        a->scanned=end;
        if(a->mark==GC_CHANNEL) {
            task_run->channel_reserved+=channel_charge(a+1);
            gc_value((Value *)(a+1));
        } else if(a->mark==GC_VALUE) gc_value((Value *)(a+1));
        else if(a->mark==GC_RECEIPT) {
            TaskReceipt *receipt=(TaskReceipt *)(a+1);
            gc_value(&receipt->result); gc_mark(receipt->first,GC_ISSUE_LINK,1);
        } else if(a->mark==GC_ISSUE_LINK) {
            TaskIssueLink *link=(TaskIssueLink *)(a+1);
            gc_mark(link->child,GC_RECEIPT,1); gc_mark(link->next,GC_ISSUE_LINK,1);
        } else {
            ListStorage *storage=(ListStorage *)(a+1);
            if(end>storage->used) om_fail("E_INTERNAL","보관된 목록의 길이가 범위를 넘었습니다.");
            /* Mark each reachable page, but only the visible prefix.
               Packed leaves have no child values to trace. */
#ifdef OMNIS_PAGED_LISTS
            if(storage->tier) {
                unsigned span=storage->capacity/PAGE_FAN;
                for(unsigned k=begin/span;k*span<end;++k) {
                    unsigned live=end-k*span;
                    ListStorage *child=page_rows(storage)[k];
                    if(!child||child->tier+1!=storage->tier)
                        om_fail("E_INTERNAL","목록의 묶음 단계가 맞지 않습니다.");
                    gc_mark(child,GC_STORAGE,live<span?live:span);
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
            for(unsigned i=begin;i<end;++i) gc_value(&items[i]);
        }
    }
    gc_prune_channels();
    chunk_pool.used=0;
    Allocation **cursor=&allocations;
    while(*cursor!=gc_base) {
        Allocation *a=*cursor;
        if(a->mark) {
            if(a->mark==GC_CHUNK) chunk_pool.used+=a->bytes;
            /* Shared immutable views can expose different prefixes. Only
               the longest reachable one may keep child values alive. */
            if(a->mark==GC_STORAGE) ((ListStorage *)(a+1))->used=a->visible;
            cursor=&a->next;
        } else {
            *cursor=a->next;
            allocated-=a->bytes; gc_stats.reclaimed+=a->bytes;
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
    gc_threshold();
#ifdef OMNIS_FOLD_BUDGET
    if(fold_usage.enabled) fold_gc_elapsed(fold_begin);
#endif
}
#ifdef OM_LIST_BUFFERS
/* Call only at a safe point with an outstanding allocation. The mark
   pass includes aliases, iterators and suspended tasks. Resizing never
   runs inside that pass, or for a speculative estimate of a page tree. */
static void gc_room(size_t need) {
    gc_collect();
    if(need<=available_bytes()) return;
    size_t before=allocated;
    for(Allocation *a=allocations;a!=gc_base;a=a->next) {
        if(!a->cells) continue;
        ListStorage *s=(ListStorage *)(a+1);
        if(s->used && s->used<s->capacity && resize_list_buffer(s,s->used) &&
           need<=available_bytes()) break;
    }
    gc_stats.reclaimed+=before-allocated;
    gc_threshold();
}
#endif
static int gc_due(void) {
#ifdef OMNIS_GC_STRESS
    return 1;
#else
    return allocated>=gc_next;
#endif
}
static void gc_safe(void) { if(gc_due()) gc_collect(); }
