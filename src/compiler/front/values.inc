/* Only the live host and its generator carry a second inline tag.
   Frozen bootstrap hosts retain their original Value and wire checks. */
#define OMNIS_CHANNEL_CHOICES 1
#include "variant_types.inc"
typedef struct Value Value;
typedef struct ListStorage ListStorage;
#ifdef OMNIS_GENERATOR_EXPORT
#define OMNIS_ROW_REVIEW
/* Input text has no numeric payload. Preserve its origin through ordinary
   value copies (including empty and equal strings) without growing Value. */
typedef struct { unsigned column; uint64_t record; } RowCell;
_Static_assert(sizeof(RowCell)<=sizeof(Number)&&_Alignof(RowCell)<=_Alignof(Number),"cell layout");
static int row_observing;
static void row_touch(const Value *v,char op);
#define ROW_TOUCH(v,op) do { if(row_observing) row_touch(&(v),op); } while(0)
#else
#define ROW_TOUCH(v,op) ((void)0)
#endif
/* A field-only input or a list element can carry a short record without
   heap edges. Keep each scalar type in the padding: expressions can run
   before a bytecode field table exists. Never widen the Value slot. */
#define OM_INLINE_RECORDS 1
enum { RECORD_WORDS=4 };
typedef struct {
    uint64_t words[RECORD_WORDS];
    unsigned negative;
    unsigned char kinds[RECORD_WORDS];
} RecordWords;
_Static_assert(FIRST_COMPOUND<=UCHAR_MAX && sizeof(RecordWords)<=sizeof(Number) &&
               _Alignof(RecordWords)<=_Alignof(Number),"record layout");
struct Value {
    Type type,inline_type;
    union {
        Number number;
        RecordWords record;
#ifdef OMNIS_ROW_REVIEW
        RowCell cell;
#endif
    };
    /* Both fields use alignment gaps. On channel receipt the outer
       result wraps an option that may itself hold an inline leaf. */
    int boolean; Type inner_inline;
    const char *text; Variant tag,inner_tag;
    union { Value *payload; ListStorage *storage; };
    unsigned length;
};
struct ListStorage { unsigned used:30,indirect:1,views:1,capacity:27,packed:1,tier:4; Value items[]; };
typedef struct TaskReceipt TaskReceipt;
typedef struct TaskIssueLink TaskIssueLink;
struct TaskIssueLink { TaskReceipt *child; TaskIssueLink *next; };
struct TaskReceipt {
    Value result; /* First field: task handles point to this completion cell. */
    TaskIssueLink *first,*last;
    unsigned serial,owner,observed,count;
    unsigned is_cleanup:1,audit_read:1,cancel_origin:2;
};
enum { STOP_RESOURCE, STOP_CANCELLED, STOP_CHILD };

/* Some(item) from indexing can use the item's existing representation
   unless the item itself needs a variant tag. Never borrow an interior
   pointer into the collection. inline_type occupies padding on x64. */
static Value unwrap(Value v) {
    if(v.inline_type) {
        v.type=v.inline_type; v.inline_type=v.inner_inline; v.tag=v.inner_tag;
        v.inner_inline=0; v.inner_tag=V_INVALID;
        return v;
    }
    if(!v.payload) om_fail("E_INTERNAL","갈래에 담긴 값이 없습니다.");
    return *v.payload;
}

/* A plain value already has room for the enclosing tag. Only a payload
   with a tag of its own needs a separate cell. Decide before evaluating
   children so a partially built outer value is safe across collection. */
static int variant_cell(Type payload) { return payload && matchable(payload); }

static Value begin_variant(Type type,Variant tag,Type payload) {
    Value v={.type=type,.tag=tag};
    if(variant_cell(payload)) v.payload=om_alloc(sizeof(Value));
    return v;
}
static Value fill_variant(Value outer,Type payload,Value item) {
    /* Keep the declared payload type, including integer to rational
       widening. Copy the value, never an interior pointer to its source. */
    if(outer.payload) {
        item.type=payload;
        *outer.payload=item;
        return outer;
    }
    if(item.tag||item.inline_type)
        om_fail("E_INTERNAL","갈래에 담을 값의 저장 형식이 올바르지 않습니다.");
    item.inline_type=payload; item.type=outer.type; item.tag=outer.tag;
    return item;
}
static Value some_item(Type option,Value item) {
    Type payload=run_types()[option].first;
    return fill_variant(begin_variant(option,V_SOME,payload),payload,item);
}

static size_t list_storage_bytes(unsigned required) {
    if(required>MEMORY_LIMIT/sizeof(Value)) om_fail("E_RESOURCE","목록을 저장할 메모리가 부족합니다(128 MiB 예산).");
    return sizeof(Allocation)+sizeof(ListStorage)+(size_t)required*sizeof(Value);
}
/* The caller has already checked the header and every requested cell
   against room_for(). The header owns the buffer even on error unwinding.
   Exact-size values, pages and reserved regions keep their inline layout. */
static ListStorage *list_buffer(int growing,size_t capacity,size_t width) {
    size_t bytes=capacity*width;
    if(!growing || !om_limited_run() || !om_charge_run())
        return om_alloc(sizeof(ListStorage)+bytes);
    ListStorage *s=om_alloc(sizeof(*s));
    Allocation *owner=(Allocation *)s-1;
    owner->cells=calloc(capacity,width);
    if(!owner->cells) allocation_failure("목록을 저장할 메모리가 부족합니다.");
    owner->bytes+=bytes;
    allocated+=bytes; om_memory_sample(bytes);
    s->indirect=1;
    return s;
}
/* Only logical values cross a collection or append, never an interior
   pointer. A failed resize leaves both the cells and their charge intact.
   Shrink only to the longest live prefix after a complete mark/sweep. */
static int resize_list_buffer(ListStorage *s,size_t target) {
    Allocation *a=(Allocation *)s-1;
    size_t width=(a->bytes-sizeof(*a)-sizeof(*s))/s->capacity;
    if(target>s->capacity) {
        size_t extra=room_for(width)/width;
        if(!extra) return 0;
        if(target-s->capacity>extra) target=s->capacity+extra;
    }
    void *cells=realloc(a->cells,target*width);
    if(!cells) return 0;
    a->cells=cells;
    if(target>s->capacity) {
        size_t added=(target-s->capacity)*width;
        a->bytes+=added; allocated+=added;
        om_memory_sample(added);
    } else {
        size_t returned=(s->capacity-target)*width;
        a->bytes-=returned; allocated-=returned;
    }
    s->capacity=(unsigned)target;
    return 1;
}
static ListStorage *list_storage(unsigned required,size_t preferred) {
    size_t overhead=sizeof(Allocation)+sizeof(ListStorage);
    size_t available=room_for(list_storage_bytes(required));
    size_t limit=available>overhead?(available-overhead)/sizeof(Value):0;
    if(required>limit) budget_failure("목록을 저장할 메모리가 부족합니다(128 MiB 예산).");
    size_t capacity=preferred<limit?preferred:limit;
    ListStorage *storage=list_buffer(preferred>required,capacity,sizeof(Value));
    storage->capacity=(unsigned)capacity;
    return storage;
}
#ifndef OMNIS_GENERATOR_EXPORT
#define OM_REGION_CELLS 1
static ListStorage *om_region_result,*om_region_input;
#endif
static void core_require(int valid);
static int record_scalar(Type t) {
    return t==TY_INTEGER || t==TY_BOOLEAN || t==TY_LOGIC;
}
static int record_word(RecordWords *out,unsigned slot,const Value *field) {
    Type t=field->type;
    if(!record_scalar(t) || field->inline_type) return 0;
    if(t==TY_INTEGER) {
        const Number *n=&field->number;
        if(!n->word || n->d!=1) return 0;
        out->words[slot]=n->n;
        if(n->sign<0) out->negative|=1u<<slot;
    } else out->words[slot]=(unsigned)field->boolean;
    out->kinds[slot]=(unsigned char)t;
    return 1;
}
/* Compact only the copy published to the collection. In particular, a late
   big integer leaves the original storage and all its GC edges intact. */
static void compact_record(Value *item) {
    if(run_types()[item->type].family!=F_RECORD || !item->storage ||
       !item->length || item->length>RECORD_WORDS) return;
    RecordWords words={0};
    for(unsigned k=0;k<item->length;++k)
        if(!record_word(&words,k,&item->storage->items[k])) return;
    item->record=words;
    item->storage=NULL;
}
static Value record_value_at(Value v,unsigned slot) {
    if(v.storage) return v.storage->items[slot];
    core_require(run_types()[v.type].family==F_RECORD && slot<v.length && v.length<=RECORD_WORDS);
    Type t=v.record.kinds[slot];
    uint64_t word=v.record.words[slot];
    if(t==TY_INTEGER) {
        int sign=(v.record.negative&(1u<<slot))?-1:word!=0;
        return (Value){.type=t,.number={.word=1,.sign=sign,.n=word,.d=1}};
    }
    core_require(t==TY_BOOLEAN || t==TY_LOGIC);
    return (Value){.type=t,.boolean=(int)word};
}
/* A copy is a fresh editable constructor until all overrides have run. */
static void copy_record_fields(Value dest,Value base) {
    core_require(dest.type==base.type && dest.length==base.length);
    Value *fields=dest.storage->items;
    if(base.storage) memcpy(fields,base.storage->items,dest.length*sizeof(Value));
    else for(unsigned k=0;k<dest.length;++k) fields[k]=record_value_at(base,k);
}
#define OM_TYPED_CELLS 1
static size_t scalar_cell_size(Type t);
static Value unpack_cell(Value list,unsigned index);
static void pack_cell(ListStorage *storage,unsigned index,Value item);
#define OMNIS_CONFIGURED_MEMORY 1
#include "dense/flat_list.inc"
#include "page_tree.inc"
static Value indexed_item(Value a,unsigned offset,char use) {
    (void)use;
    Value item=list_item(a,offset);
    ROW_TOUCH(item,use);
    return item;
}
/* Text has no embedded NUL. Literals, input rows and OBC constants cache
   their byte size; small host-created messages can omit the cache. */
static unsigned text_bytes(Value text) {
    ROW_TOUCH(text,'B');
    return text.length?text.length:(unsigned)strlen(text.text);
}
#include "seed/expression_nodes.inc"
#include "fixed.inc"
#include "bits.inc"
/* A checked fixed-width type defines the byte layout of both ordinary
   list cells and preallocated block input/output. No pointer is stored. */
static size_t scalar_cell_size(Type t) {
    if(!machine_scalar(t)) return sizeof(Value);
    int width=packed_width(t);
    core_require(width>0 && width<=64);
    return (size_t)(width+7)/8;
}
static Value unpack_cell(Value list,unsigned index) {
    Type t=run_types()[list.type].first;
    core_require(machine_scalar(t) && index<list.length && index<list.storage->used);
    size_t size=scalar_cell_size(t);
    const unsigned char *p=dense_bytes(list.storage)+index*size;
    uint64_t bits=0;
    for(size_t i=0;i<size;++i) bits|=(uint64_t)p[i]<<(8*i);
    if(fixed(t)) return fixed_convert("wrap",t,bit_number(bits));
    return (Value){.type=t,.number=bit_number(bits)};
}
static void pack_cell(ListStorage *storage,unsigned index,Value item) {
    Type t=item.type;
    core_require(index<storage->capacity && machine_scalar(t) && item.number.word && item.number.d==1);
    size_t size=scalar_cell_size(t);
    unsigned char *p=dense_bytes(storage)+index*size;
    int width=packed_width(t);
    uint64_t magnitude=item.number.n;
    core_require(fixed(t)?magnitude<=fixed_limit(t,item.number.sign<0):
                 (item.number.sign>=0 && magnitude<=fixed_mask(width)));
    uint64_t bits=(item.number.sign<0?0-magnitude:magnitude)&fixed_mask(width);
    for(size_t i=0;i<size;++i) p[i]=(unsigned char)(bits>>(8*i));
}

#include "seed/arguments.inc"
static int operator_precedence(const char *op) {
    if(equal(op,"or")) return 10;
    if(equal(op,"and")) return 20;
    if(equal(op,"=")||equal(op,"!=")||equal(op,"<")||equal(op,">")||equal(op,"<=")||equal(op,">=")) return 30;
    if(equal(op,"+")||equal(op,"-")) return 40;
    if(equal(op,"*")||equal(op,"/")||equal(op,"%")) return 50;
    if(equal(op,"^")) return 70;
    return 0;
}
static int precedence(const char *op) {
    /* Symbols and already normalized operators dominate evaluation. Only
       unresolved spellings need the multilingual name lookup. */
    int rank=operator_precedence(op);
    return rank?rank:operator_precedence(canonical(op));
}
