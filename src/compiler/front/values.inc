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
/* A proven field-only input may carry small, pointer-free scalars in the
   space otherwise used by a Number. Do not grow every stack and heap value. */
enum { OM_INPUT_WORDS=4 };
typedef struct { uint64_t words[OM_INPUT_WORDS]; unsigned negative; } OmInputWords;
_Static_assert(sizeof(OmInputWords)<=sizeof(Number)&&_Alignof(OmInputWords)<=_Alignof(Number),"input layout");
struct Value {
    Type type,inline_type;
    union {
        Number number;
        OmInputWords input;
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
struct ListStorage { unsigned used:31,indirect:1,capacity:27,packed:1,tier:4; Value items[]; };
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

static size_t list_storage_bytes(unsigned required) {
    if(required>MEMORY_LIMIT/sizeof(Value)) om_fail("E_RESOURCE","목록을 저장할 메모리가 부족합니다(128 MiB 예산).");
    return sizeof(Allocation)+sizeof(ListStorage)+(size_t)required*sizeof(Value);
}
/* The caller has already checked the header and every requested cell
   against room_for(). The header owns the buffer even on error unwinding.
   Exact-size values, pages and reserved regions keep their inline layout. */
static ListStorage *list_buffer(int growing,size_t capacity,size_t width) {
    size_t bytes=capacity*width;
    if(!growing || !om_policy || !om_policy->split || !om_charge_run())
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
    if(required>limit) om_fail("E_RESOURCE","%s",om_memory_reason("목록을 저장할 메모리가 부족합니다(128 MiB 예산)."));
    size_t capacity=preferred<limit?preferred:limit;
    ListStorage *storage=list_buffer(preferred>required,capacity,sizeof(Value));
    storage->capacity=(unsigned)capacity;
    return storage;
}
#ifndef OMNIS_GENERATOR_EXPORT
#define OM_REGION_CELLS 1
static ListStorage *om_region_result,*om_region_input;
#endif
#define OM_SCALAR_CELLS 1
static size_t scalar_cell_size(Type t);
static Value unpack_cell(Value list,unsigned index);
static void pack_cell(ListStorage *storage,unsigned index,Value item);
#define OMNIS_CONFIGURED_MEMORY 1
#include "dense/flat_list.inc"
#include "page_tree.inc"
typedef enum { EX_VALUE,EX_REF,EX_UNARY,EX_BINARY,EX_CALL,EX_VARIANT,EX_PROPAGATE,EX_STRUCTURE_EQUAL,
               EX_LIST,EX_AT,EX_LENGTH,EX_APPEND,EX_RECORD,EX_FIELD,EX_COPY,EX_FIXED,EX_START,EX_WAIT,EX_CANCEL,EX_CANCELLED,EX_SCOPE,EX_ISSUES,EX_REASON,EX_ISSUE_ID,EX_CHILD_FAILED,EX_CLEANUP,EX_IS_CLEANUP,EX_FILE_OPEN,EX_FILE_BYTE,EX_FILE_CODE,EX_FILE_OS_CODE,EX_FILE_RECEIVE,EX_FILE_MOVE,EX_FILE_CHUNK,EX_CHUNK_LENGTH,EX_CHUNK_AT,EX_CHANNEL,EX_REPLACE,EX_ARRAY_OP,EX_TEXT_LENGTH,EX_TEXT_AT,EX_TEXT_JOIN,EX_TEXT_DECODE,EX_TEXT_REPLACE,EX_TEXT_NUMBER,EX_TEXT_FIND,EX_TEXT_TAKE } ExprKind;
typedef enum { CH_OPEN,CH_DIRECT,CH_SENDER,CH_ARM,CH_SEND,CH_RECEIVE,CH_CLOSE,CH_RECOVER,CH_CODE,CH_COUNT } ChannelOp;
typedef enum { ARR_GET,ARR_AT,ARR_LENGTH,ARR_FROM,ARR_TO,ARR_COUNT } ArrayOp;
static const char *const array_words[ARR_COUNT]={"get","at","length","from_list","to_list"};
static const char *const channel_ops[]={"open","direct","sender","arm","send","receive","close","recover","error_code"};
static int channel_op(const char *name) {
    for(int i=0;i<CH_COUNT;i++) if(equal(name,channel_ops[i])) return i;
    return -1;
}
static int starts_channel(Parser p) {
    if(peek(&p)->kind!=T_NAME||!equal(read_word(&p,1),"channel")||!take(&p,".")||peek(&p)->kind!=T_NAME) return 0;
    int start=p.pos, op=channel_op(read_word(&p,1));
    if(op<0) return 0;
    if(op<=CH_DIRECT) return punctuation(peek(&p),"<");
    return punctuation(peek(&p),"(")||(p.pos>start+1&&punctuation(&p.t[start+1],"("));
}
static const char *const task_names[]={
    [EX_START]="start",[EX_WAIT]="wait",[EX_CANCEL]="cancel",[EX_CANCELLED]="cancelled",
    [EX_SCOPE]="scope",[EX_ISSUES]="issues",[EX_REASON]="reason",[EX_ISSUE_ID]="issue_id",
    [EX_CHILD_FAILED]="child_failed",[EX_CLEANUP]="cleanup",[EX_IS_CLEANUP]="is_cleanup"
};
static const char *const file_operations[]={"open_read","byte_at","error_code","os_code","receive_here","move_read","read_chunk","chunk_length","chunk_at"};
static int file_two_operands(ExprKind op) {
    return op==EX_FILE_BYTE||op==EX_FILE_MOVE||op==EX_FILE_CHUNK||op==EX_CHUNK_AT;
}
static ExprKind file_kind(const char *name) {
    for(int k=EX_FILE_OPEN;k<=EX_CHUNK_AT;++k)
        if(equal(name,file_operations[k-EX_FILE_OPEN])) return (ExprKind)k;
    return EX_VALUE;
}
static ExprKind task_kind(const char *name) {
    for(int k=EX_START;k<=EX_IS_CLEANUP;++k) if(equal(name,task_names[k])) return (ExprKind)k;
    return EX_VALUE;
}
typedef struct Expr Expr;
typedef struct { Expr *value; const char *name; Reference site; int slot; } Argument;
struct Expr {
    ExprKind kind; Type type; int line,grouped; const char *name;
    const char *number_literal,*qualifier;
    Token *literal_head;
    Variant tag; Type annotation; int keyword_candidate,no_parentheses;
    Value value; Expr *left,*right; int slot,fn,argc;
    Expr *elements,*next_element; unsigned length;
    Argument *arguments; int capacity;
    Reference ref;
#ifdef OMNIS_BOOTSTRAP_BIND
    const char *context_basis;
    Type context_expected;
#endif
};
static Expr *expression(Parser *p,int min,int depth);
#ifdef OMNIS_BOOTSTRAP_NATIVE
typedef struct { Type *steps; Type type; } InlineType;
typedef struct InlineTypes { const OmScan *scan; InlineType *items; int used; } InlineTypes;
static Type read_expression_type(Parser *p);
#elif defined(OMNIS_TYPE_ORACLE)
static Type read_expression_type(Parser *p);
#else
static Type read_expression_type(Parser *p) { return read_type(p,0); }
#endif
static Expr *new_expr(ExprKind kind,int line) { Expr *e=om_alloc(sizeof(*e)); e->kind=kind; e->line=line; return e; }
#include "fixed.inc"
#include "bits.inc"
/* A checked fixed-width type defines the byte layout of both ordinary
   list cells and preallocated block input/output. No pointer is stored. */
static void core_require(int valid);
static size_t scalar_cell_size(Type t) {
    if(!machine_scalar(t)) return sizeof(Value);
    int width=packed_width(t);
    core_require(width>0 && width<=64);
    return (size_t)(width+7)/8;
}
static Value unpack_cell(Value list,unsigned index) {
    Type t=types[list.type].first;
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

static Argument *next_argument(Expr *e) {
    if(e->argc==e->capacity) {
        int capacity=e->capacity?e->capacity*2:2;
        Argument *args=om_alloc((size_t)capacity*sizeof(*args));
        if(e->argc) memcpy(args,e->arguments,(size_t)e->argc*sizeof(*args));
        e->arguments=args; e->capacity=capacity;
    }
    return &e->arguments[e->argc++];
}
#ifdef OM_LINKED_VALUE
typedef struct ValueSpan ValueSpan;
struct ValueSpan { Expr *arg; size_t start,end; ValueSpan *next; };
/* Only keep spans owned by the selected consumer. Library parses have
   their own, shorter allocation lifetimes. */
static const char *value_span_source;
static ValueSpan *value_spans;
#endif
static void read_arguments(Parser *p,Expr *e,int depth) {
    do {
        Argument *arg=next_argument(e);
        arg->site.start=arg->site.end=peek(p)->start;
        if(peek(p)->kind==T_NAME||peek(p)->kind==T_QUOTED) {
            int colon=p->pos+1;
            if(colon+1<p->n && punctuation(&p->t[colon],"@") && p->t[colon+1].kind==T_STRING) colon+=2;
            if(colon<p->n && punctuation(&p->t[colon],":")) {
                Token name=p->t[p->pos++]; arg->name=name.s;
                arg->site=reference(p,name); expect(p,":");
            }
        }
#ifdef OM_LINKED_VALUE
        int first=p->pos;
#endif
        arg->value=expression(p,1,depth+1);
#ifdef OM_LINKED_VALUE
        if(value_span_source && source_name==value_span_source) {
            ValueSpan *span=om_alloc(sizeof(*span));
            *span=(ValueSpan){arg->value,p->t[first].start,p->t[p->pos-1].end,value_spans};
            value_spans=span;
        }
#endif
    } while(take(p,","));
    expect(p,")");
}
static int take_record_copy(Parser *p) {
    if(peek(p)->kind!=T_NAME||!equal(canonical(peek(p)->s),"record")) return 0;
    Parser probe=*p; word(&probe);
    if(!take(&probe,".")||peek(&probe)->kind!=T_NAME) return 0;
    int operation=probe.pos;
    if(!equal(word(&probe),"copy")) return 0;
    if(!punctuation(peek(&probe),"(")) probe.pos=operation+1;
    if(!take(&probe,"(")) return 0;
    p->t[p->pos].word_size=(unsigned char)(operation-1-p->pos);
    p->t[operation].word_size=(unsigned char)(probe.pos-1-operation);
    *p=probe; return 1;
}
static void list_elements(Parser *p,Expr *e,const char *closing,int depth) {
    e->kind=EX_LIST;
    if(take(p,closing)) return;
    Expr **next=&e->elements;
    do {
        *next=expression(p,1,depth+1); ++e->length; next=&(*next)->next_element;
    } while(take(p,","));
    expect(p,closing);
}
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
