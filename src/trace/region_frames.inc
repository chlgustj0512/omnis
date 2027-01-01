/* Only verified batch and block paths install a pool. No alternate evaluator.
   These descriptors own no values: execution clears live slots on entry,
   writes operands before reads, and never keeps argument pointers here. */
#define OM_REGION_FRAMES 1
typedef struct {
    int depth;
    int values[MAX_DEPTH], loops[MAX_DEPTH];
    size_t bytes, output_bytes, array_bytes;
    unsigned capacity;
} OmRegionSpace;
static struct {
    CoreFrame frames[MAX_DEPTH];
    size_t before, collections;
    unsigned char *arrays;
    size_t used, capacity, limit;
    int depth, completed;
} om_region_pool;

/* The input length comes from the regular data parser. Each parsed
   argument is used once, in the same slot and with its original step cost. */
typedef struct { unsigned fixed, per_item; } OmRegionArrayCost;
typedef struct {
    OmRegionArrayCost arrays;
    int input;
    Type result;
    unsigned length;
    unsigned long cost;
    Expr *literals[MAX_PARAMS];
} OmRegionCase;
static OmRegionCase *om_region_cases;
static OmRegionCase *om_repeated_case;
static const OmRegionCase *om_region_current(void) {
    return om_region_cases?om_region_cases+om_region_pool.completed:om_repeated_case;
}
static size_t om_region_payload;
static unsigned om_region_limit;
static Type om_region_list_type;
static size_t om_region_items;

static Expr *om_region_literal(int k,int index) {
    OmRegionCase *row=om_region_cases+k;
    if(!index) for(unsigned long n=row->cost;n;--n) om_tick();
    return row->literals[index];
}

static size_t om_region_cell_bytes(Type list) {
    return scalar_cell_size(types[list].first);
}
static Value om_region_append(Value list,Value item) {
    ListStorage *s=om_region_result;
    if(!s || list.length>=om_region_limit || list.length>=s->capacity ||
       list.length!=s->used || list.storage!=(list.length?s:NULL) || list.type!=om_region_list_type || s->tier)
        om_fail("E_REGION_GUARD","결과 목록의 경계 또는 저장 위치가 맞지 않습니다.");
    list.storage=s;
    if(s->packed) {
        core_require(item.type==types[list.type].first);
        pack_cell(s,list.length,item);
        s->used=++list.length;
        return list;
    }
    /* The ordinary flat append writes only the next unused slot. */
    return flat_append(list,item);
}

/* Array values can outlive the frame that made them, including after a
   conversion to a list. Keep all of them through the outer return. */
static size_t om_region_array_bytes(unsigned count) {
    size_t n=list_storage_bytes(count),align=_Alignof(Allocation);
    return n+(align-n%align)%align;
}
/* Payload includes each array's own header and padding. Only a nonempty
   pool needs an enclosing allocation. Check before multiplying. */
static size_t om_region_array_limit(OmRegionArrayCost cost,unsigned length) {
    size_t max=OM_MEMORY_MAX-sizeof(Allocation);
    if(cost.fixed>max || (cost.per_item && length>(max-cost.fixed)/cost.per_item))
        om_fail("E_RESOURCE","고정 배열의 예약 공간이 메모리 상한을 넘었습니다.");
    return cost.fixed+(size_t)cost.per_item*length;
}
static ListStorage *om_region_array(unsigned count) {
    size_t n=om_region_array_bytes(count);
    if(n>om_region_pool.capacity-om_region_pool.used || n>om_region_pool.limit-om_region_pool.used)
        om_fail("E_REGION_GUARD","고정 배열의 예약 공간이 부족합니다.");
    Allocation *a=(Allocation *)(om_region_pool.arrays+om_region_pool.used);
    om_region_pool.used+=n;
    *a=(Allocation){.next=om_region_arrays,.bytes=n};
    om_region_arrays=a;
    ListStorage *s=(ListStorage *)(a+1);
    *s=(ListStorage){.used=count,.capacity=count};
    return s;
}

static void om_region_reserve(const OmRegionSpace *space) {
    core_require(!om_region_reserved && space->depth>0 && space->depth<=MAX_DEPTH);
    size_t total=space->bytes+space->output_bytes+space->array_bytes;
    if(om_policy && om_policy->split && total>om_policy->run_limit)
        om_fail("E_RESOURCE","계산 구간의 예약 공간이 실행 메모리 예산을 넘었습니다 (--run-memory).");
    const size_t base=allocated;
    for(int d=0;d<space->depth;++d) {
        CoreFrame *slot=&om_region_pool.frames[d];
        slot->capacity=space->values[d];
        slot->values=om_alloc(sizeof(Value)*(size_t)slot->capacity);
        slot->loop_capacity=space->loops[d];
        if(slot->loop_capacity) slot->loops=om_alloc(sizeof(CoreIterator)*(size_t)slot->loop_capacity);
    }
    if(space->array_bytes) {
        om_region_pool.capacity=space->array_bytes-sizeof(Allocation);
        om_region_pool.arrays=om_alloc(om_region_pool.capacity);
    }
    if(space->capacity) {
        om_region_payload=space->output_bytes-sizeof(Allocation)-sizeof(ListStorage);
        om_region_result=om_alloc(sizeof(ListStorage)+om_region_payload);
    }
    om_region_reserved=allocated-base;
    core_require(om_region_reserved==total);
    om_region_pool.depth=space->depth;
}
static void om_region_enter(const Value *args,int count) {
    core_require(!om_region_running && !task_program() && !task_audit &&
                 !operand_trace && !om_visits && !om_inputs_active);
    /* The batch and block drivers have consumed the previous result. */
    om_region_arrays=NULL;
    om_region_pool.used=0;
    om_region_pool.limit=om_region_pool.capacity;
    om_region_limit=0;
    if(om_region_result) om_region_result->used=0;
    const OmRegionCase *row=om_region_current();
    if(row) {
        if(row->input) {
            core_require(row->input<=count && args[row->input-1].length==row->length);
            om_region_pool.limit=om_region_array_limit(row->arrays,row->length);
            om_region_limit=row->length;
            om_region_list_type=row->result;
            if(om_region_limit) {
                size_t size=om_region_cell_bytes(row->result);
                if(!om_region_result || om_region_limit>om_region_payload/size)
                    om_fail("E_REGION_GUARD","입력이 준비한 결과 목록보다 깁니다.");
                om_region_result->packed=machine_scalar(types[row->result].first);
                om_region_result->capacity=om_region_limit;
                core_require(om_region_result->capacity==om_region_limit);
            }
        }
    }
    /* Finish any pending collection while arguments are still rooted.
       The prepared frames belong to the pre-entry arena. */
    if(gc_due()) {
        GcRoot root;
        gc_push(&root,args,count);
        gc_collect();
        gc_pop(&root);
    }
    om_region_pool.before=allocated;
    om_region_pool.collections=task_run->gc.cycles;
    om_region_running=1;
    for(int d=0;d<om_region_pool.depth;++d)
        *core_frame(&main_machine,d+1)=om_region_pool.frames[d];
}
static void om_region_leave(void) {
    om_region_running=0;
    if(allocated!=om_region_pool.before || task_run->gc.cycles!=om_region_pool.collections ||
       main_machine.depth) om_fail("E_REGION_GUARD","계산 구간의 메모리 또는 호출 깊이가 달라졌습니다.");
    const OmRegionCase *row=om_region_current();
    if(row && row->input) {
        Value result=main_machine.result;
        unsigned used=om_region_result?om_region_result->used:0;
        if(result.type!=om_region_list_type || result.length!=used || used>om_region_limit || result.storage!=(used?om_region_result:NULL))
            om_fail("E_REGION_GUARD","반환한 목록과 준비된 결과가 다릅니다.");
        om_region_items+=used;
    }
    ++om_region_pool.completed;
}
