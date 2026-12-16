/* Integer list storage. Existing source and OBC types remain unchanged.
   Only the private backing store can change, at a copy boundary. The visible
   prefix of a published value is never changed. */
#define OMNIS_PACKED_LISTS 1
enum { DENSE_MIN=256 };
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
static ListStorage *dense_storage(unsigned required,size_t preferred) {
    const size_t overhead=sizeof(Allocation)+sizeof(ListStorage);
    if(required>MEMORY_LIMIT/sizeof(int32_t)) om_fail("E_RESOURCE","정수 목록 저장 한도를 넘었습니다.");
    size_t available=room_for(overhead+(size_t)required*sizeof(int32_t));
    size_t limit=available>overhead?(available-overhead)/sizeof(int32_t):0;
#ifdef OMNIS_CONFIGURED_MEMORY
    if(required>limit) om_fail("E_RESOURCE","%s",om_memory_reason("정수 목록을 저장할 메모리가 부족합니다(128 MiB 예산)."));
#else
    if(required>limit) om_fail("E_RESOURCE","정수 목록을 저장할 메모리가 부족합니다(128 MiB 예산).");
#endif
    size_t capacity=preferred<limit?preferred:limit;
    ListStorage *s=om_alloc(sizeof(*s)+capacity*sizeof(int32_t));
    s->capacity=(unsigned)capacity;
    s->packed=1;
    return s;
}
static unsigned char *dense_bytes(ListStorage *s) {
    return (unsigned char *)s+sizeof(*s);
}
static void dense_put(ListStorage *s,unsigned index,int32_t n) {
    memcpy(dense_bytes(s)+(size_t)index*sizeof n,&n,sizeof n);
}
static Value flat_item(Value list,unsigned index) {
    ListStorage *s=list.storage;
    if(!s->packed) return s->items[index];
#ifdef OM_REGION_CELLS
    if(s==om_region_result||s==om_region_input) return om_region_unpack(list,index);
#endif
    int32_t n;
    memcpy(&n,dense_bytes(s)+(size_t)index*sizeof n,sizeof n);
    return (Value){.type=TY_INTEGER,.number={.word=1,.sign=(n>0)-(n<0),
                   .n=(uint64_t)(n<0?-(int64_t)n:n),.d=1}};
}
static int dense_prefix(Value list) {
    if(list.length<DENSE_MIN || types[list.type].family!=F_LIST ||
       types[list.type].first!=TY_INTEGER) return 0;
    if(list.storage->packed) return 1;
    int32_t n;
    for(unsigned i=0;i<list.length;++i)
        if(!dense_value(list.storage->items[i],&n)) return 0;
    return 1;
}
static ListStorage *list_clone(Value list,unsigned required,size_t preferred,int pack) {
    ListStorage *s=pack?dense_storage(required,preferred):list_storage(required,preferred);
    if(list.length) {
        if(pack&&list.storage->packed)
            memcpy(dense_bytes(s),dense_bytes(list.storage),(size_t)list.length*sizeof(int32_t));
        else if(pack) {
            for(unsigned i=0;i<list.length;++i) {
                int32_t n;
                if(!dense_value(list.storage->items[i],&n))
                    om_fail("E_INTERNAL","정수 목록 변환 조건이 바뀌었습니다.");
                dense_put(s,i,n);
            }
        } else if(list.storage->packed) {
            for(unsigned i=0;i<list.length;++i) s->items[i]=flat_item(list,i);
        } else memcpy(s->items,list.storage->items,(size_t)list.length*sizeof(Value));
    }
    s->used=list.length;
    return s;
}
static Value flat_append(Value list,Value element) {
    ListStorage *s=list.storage;
    if(list.length&&(!s||list.length>s->used))
        om_fail("E_INTERNAL","목록의 길이와 저장된 항목 수가 맞지 않습니다.");
    unsigned length=list.length+1;
    element.type=types[list.type].first;
    int32_t n=0;
    int small=(s&&(s->packed||list.length>=DENSE_MIN))&&dense_value(element,&n);
    if(!s||s->used!=list.length||s->used==s->capacity||(s->packed&&!small)) {
        size_t capacity=list.length?(size_t)list.length*2:4;
        s=list_clone(list,length,capacity,small&&dense_prefix(list));
    }
    if(s->packed) dense_put(s,list.length,n);
    else s->items[list.length]=element;
    s->used=length;
    list.storage=s; list.length=length;
    return list;
}
