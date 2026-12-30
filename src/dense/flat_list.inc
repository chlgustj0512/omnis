/* Compact list storage. Existing source and OBC types remain unchanged.
   Only the private backing store can change, at a copy boundary. The visible
   prefix of a published value is never changed. */
#define OMNIS_PACKED_LISTS 1
enum { FLAT_INITIAL=4, DENSE_MIN=256 };
_Static_assert(sizeof(int32_t)==4 && sizeof(unsigned)==4,"32-bit compact lane");
_Static_assert(sizeof(ListStorage)==8,"list header must not grow");

static int dense_value(Value v,int32_t *out) {
    if(v.type!=TY_INTEGER || !v.number.word || v.number.d!=1) return 0;
    int neg=v.number.sign<0;
    if(v.number.n>(uint64_t)INT32_MAX+(unsigned)neg) return 0;
    int64_t n=(int64_t)v.number.n;
    *out=(int32_t)(neg?-n:n);
    return 1;
}
/* Bootstrap hosts only pack integer prefixes. The live compiler and
   its image interpreter can also pack checked scalars and list views. */
#ifdef OM_TYPED_CELLS
/* The parent type supplies the child type. Siblings may share a backing
   but see different lengths, even after a collection or an array cast. */
typedef struct { ListStorage *storage; unsigned length; } ListView;
static int packed_by_type(Type t) { return machine_scalar(t)||run_types()[t].family==F_LIST; }
static size_t dense_cell_bytes(Type t) {
    if(run_types()[t].family==F_LIST) return sizeof(ListView);
    return machine_scalar(t)?scalar_cell_size(t):sizeof(int32_t);
}
enum { COMPACT_PREFIX=FLAT_INITIAL };
#else
static int packed_by_type(Type t) { (void)t; return 0; }
static size_t dense_cell_bytes(Type t) { (void)t; return sizeof(int32_t); }
enum { COMPACT_PREFIX=DENSE_MIN };
#endif
static int packed_fits(Value v) {
    int32_t n;
    return packed_by_type(v.type)||dense_value(v,&n);
}
static ListStorage *dense_storage(unsigned required,size_t preferred,size_t width) {
    const size_t overhead=sizeof(Allocation)+sizeof(ListStorage);
    if(!width||required>MEMORY_LIMIT/width) om_fail("E_RESOURCE","목록 저장 한도를 넘었습니다.");
    size_t available=room_for(overhead+(size_t)required*width);
    size_t limit=available>overhead?(available-overhead)/width:0;
#ifdef OMNIS_CONFIGURED_MEMORY
    if(required>limit) budget_failure("목록을 저장할 메모리가 부족합니다(128 MiB 예산).");
#else
    if(required>limit) om_fail("E_RESOURCE","정수 목록을 저장할 메모리가 부족합니다(128 MiB 예산).");
#endif
    size_t capacity=preferred<limit?preferred:limit;
#ifdef OM_LIST_BUFFERS
    ListStorage *s=list_buffer(preferred>required,capacity,width);
#else
    ListStorage *s=om_alloc(sizeof(*s)+capacity*width);
#endif
    s->capacity=(unsigned)capacity;
    s->packed=1;
    return s;
}
static Value *flat_items(ListStorage *s) {
#ifdef OM_LIST_BUFFERS
    if(s->indirect) return ((Allocation *)s-1)->cells;
#endif
    return s->items;
}
static unsigned char *dense_bytes(ListStorage *s) {
    return (unsigned char *)flat_items(s);
}
#ifdef OM_TYPED_CELLS
static ListView list_view_at(ListStorage *s,unsigned index) {
    ListView view;
    memcpy(&view,dense_bytes(s)+(size_t)index*sizeof view,sizeof view);
    return view;
}
#endif
static void dense_put(ListStorage *s,unsigned index,int32_t n) {
    memcpy(dense_bytes(s)+(size_t)index*sizeof n,&n,sizeof n);
}
static void flat_assign(ListStorage *s,unsigned index,Value item) {
    if(!s->packed) { flat_items(s)[index]=item; return; }
#ifdef OM_TYPED_CELLS
    if(s->views) {
        ListView view={item.storage,item.length};
        memcpy(dense_bytes(s)+(size_t)index*sizeof view,&view,sizeof view);
        return;
    }
    if(machine_scalar(item.type)) { pack_cell(s,index,item); return; }
#endif
    int32_t n;
    if(!dense_value(item,&n)) om_fail("E_INTERNAL","목록 칸의 정수 범위가 일치하지 않습니다.");
    dense_put(s,index,n);
}
static Value flat_item(Value list,unsigned index) {
    ListStorage *s=list.storage;
    if(!s->packed) return flat_items(s)[index];
#ifdef OM_TYPED_CELLS
    if(s->views) {
        ListView view=list_view_at(s,index);
        return (Value){.type=run_types()[list.type].first,.storage=view.storage,.length=view.length};
    }
    if(machine_scalar(run_types()[list.type].first)) return unpack_cell(list,index);
#endif
    int32_t n;
    memcpy(&n,dense_bytes(s)+(size_t)index*sizeof n,sizeof n);
    return (Value){.type=TY_INTEGER,.number={.word=1,.sign=(n>0)-(n<0),
                   .n=(uint64_t)(n<0?-(int64_t)n:n),.d=1}};
}
static int dense_prefix(Value list) {
    const TypeInfo *info=run_types();
    if(packed_by_type(info[list.type].first)) return 1;
    /* An exact conversion can start packed even below COMPACT_PREFIX.
       Keep its layout when the next item fits, as budgeted by append. */
    if(list.storage&&list.storage->packed) return 1;
    /* Leave room for a later, arbitrarily large integer in the first
       allocation. Check for compact integers when that prefix is copied. */
    if(list.length<COMPACT_PREFIX || info[list.type].family!=F_LIST ||
       info[list.type].first!=TY_INTEGER) return 0;
    int32_t n;
    for(unsigned i=0;i<list.length;++i)
        if(!dense_value(flat_items(list.storage)[i],&n)) return 0;
    return 1;
}
static ListStorage *list_clone(Value list,unsigned required,size_t preferred,int pack) {
    const TypeInfo *info=run_types();
    size_t width=dense_cell_bytes(info[list.type].first);
    ListStorage *s=pack?dense_storage(required,preferred,width):list_storage(required,preferred);
#ifdef OM_TYPED_CELLS
    /* The collector sees bare storage, without the type of its owner. */
    s->views=pack&&info[info[list.type].first].family==F_LIST;
#endif
    if(list.length) {
        if(pack&&list.storage->packed)
            memcpy(dense_bytes(s),dense_bytes(list.storage),(size_t)list.length*width);
        else if(pack) {
            for(unsigned i=0;i<list.length;++i) flat_assign(s,i,flat_items(list.storage)[i]);
        } else if(list.storage->packed) {
            for(unsigned i=0;i<list.length;++i) flat_items(s)[i]=flat_item(list,i);
        } else memcpy(flat_items(s),flat_items(list.storage),(size_t)list.length*sizeof(Value));
    }
    s->used=list.length;
    return s;
}
static Value flat_append(Value list,Value element) {
    ListStorage *s=list.storage;
    if(list.length&&(!s||list.length>s->used))
        om_fail("E_INTERNAL","목록의 길이와 저장된 항목 수가 맞지 않습니다.");
    unsigned length=list.length+1;
    element.type=run_types()[list.type].first;
    if(!s||s->used!=list.length||s->used==s->capacity||(s->packed&&!packed_fits(element))) {
        /* A short allocation or a fork can leave any visible prefix.
           Resume the normal size sequence instead of doubling that prefix:
           a flat list must not reserve cells it will skip on promotion. */
        size_t capacity=FLAT_INITIAL;
        while(capacity<length) capacity*=2;
        int pack=packed_fits(element)&&dense_prefix(list);
#ifdef OM_LIST_BUFFERS
        /* Only the newest prefix can extend this backing. A fork or
           a change of cell representation still requires a separate copy. */
        int extend=s && s->indirect && s->used==list.length && (int)s->packed==pack &&
                   resize_list_buffer(s,capacity);
#else
        int extend=0;
#endif
        if(!extend) s=list_clone(list,length,capacity,pack);
    }
    flat_assign(s,list.length,element);
    s->used=length;
    list.storage=s; list.length=length;
    return list;
}
