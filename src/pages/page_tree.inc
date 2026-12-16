/* The next five bits select a branch and the low six bits select a leaf
   slot. A node can be shared by multiple prefixes. Only its used prefix
   is initialized. No caller retains a pointer into a leaf. */
#define OMNIS_PAGED_LISTS 1
enum { PAGE_FAN=32, PAGE_LEAF=64, PAGE_MIN=1024, PAGE_HEIGHT=4 };
_Static_assert((PAGE_LEAF<<(5*PAGE_HEIGHT))>MEMORY_LIMIT/sizeof(int32_t),"tree covers the heap");
_Static_assert(sizeof(ListStorage)%_Alignof(ListStorage*)==0,"unaligned page header");

static ListStorage **page_rows(ListStorage *s) {
    return (ListStorage **)((unsigned char *)s+sizeof(*s));
}
static ListStorage *page_branch(unsigned tier) {
    if(!tier||tier>PAGE_HEIGHT) om_fail("E_RESOURCE","목록 위치표의 크기 한도를 넘었습니다.");
    ListStorage *s=om_alloc(sizeof(*s)+PAGE_FAN*sizeof(ListStorage *));
    s->tier=tier;
    s->capacity=PAGE_LEAF<<(tier*5);
    return s;
}
static int uses_pages(Value v) {
    return types[v.type].family==F_LIST&&((v.storage&&v.storage->tier)||v.length>=PAGE_MIN);
}
static Value list_item(Value list,unsigned index) {
    while(list.storage->tier) {
        unsigned shift=1+list.storage->tier*5;
        list.storage=page_rows(list.storage)[index>>shift];
        index&=(1u<<shift)-1;
    }
    return flat_item(list,index);
}
static void page_assign(ListStorage *s,unsigned index,Value item) {
    if(!s->packed) s->items[index]=item;
    else {
        int32_t n;
        if(!dense_value(item,&n)) om_fail("E_INTERNAL","목록 칸의 정수 범위가 일치하지 않습니다.");
        dense_put(s,index,n);
    }
}
static ListStorage *page_copy_leaf(ListStorage *old,unsigned count,Type type,int pack) {
    ListStorage *fresh=pack?dense_storage(PAGE_LEAF,PAGE_LEAF):list_storage(PAGE_LEAF,PAGE_LEAF);
    if(count) {
        if(old->packed&&pack) memcpy(dense_bytes(fresh),dense_bytes(old),count*sizeof(int32_t));
        else if(!old->packed&&!pack) memcpy(fresh->items,old->items,count*sizeof(Value));
        else {
            Value v={.type=type,.storage=old,.length=count};
            for(unsigned j=0;j<count;j++) page_assign(fresh,j,flat_item(v,j));
        }
    }
    fresh->used=count;
    return fresh;
}
/* Build the initial indexed layout in one traversal of a flat prefix.
   Compilation can also supply a long literal list with no append history. */
static ListStorage *page_make(Value list,unsigned tier,unsigned at,unsigned length,
                              unsigned index,Value item) {
    if(tier) {
        ListStorage *node=page_branch(tier);
        unsigned span=node->capacity/PAGE_FAN;
        for(unsigned off=0;off<length;off+=span) {
            unsigned len=length-off;
            page_rows(node)[off/span]=page_make(list,tier-1,at+off,len<span?len:span,index,item);
        }
        node->used=length;
        return node;
    }
    int pack=types[list.type].first==TY_INTEGER;
    int32_t n;
    for(unsigned j=0;pack&&j<length;++j)
        pack=dense_value(at+j==index?item:flat_item(list,at+j),&n);
    ListStorage *leaf=page_copy_leaf(NULL,0,list.type,pack);
    for(unsigned j=0;j<length;++j) page_assign(leaf,j,at+j==index?item:flat_item(list,at+j));
    leaf->used=length;
    return leaf;
}
/* A replacement copies the entire root-to-leaf path, never the sibling
   pages. An append may fill a slot beyond ALL visible prefixes. If a
   sibling already extended the tail, copy just this version's prefix. */
static ListStorage *page_update(ListStorage *old,unsigned tier,unsigned count,
                               unsigned index,Type type,Value item) {
    int append=index==count;
    int extend=append&&old&&count==old->used;
    ListStorage *out;
    if(tier) {
        out=extend?old:page_branch(tier);
        unsigned span=out->capacity/PAGE_FAN;
        unsigned slot=index/span,begin=slot*span;
        if(!extend&&count) {
            unsigned entries=(count+span-1)/span;
            memcpy(page_rows(out),page_rows(old),entries*sizeof(ListStorage *));
        }
        /* A slot outside the visible prefix may contain a stale address
           after collection. Do not read it, even if the old root was longer. */
        unsigned n=count-begin;
        if(n>span) n=span;
        ListStorage *child=n?page_rows(old)[slot]:NULL;
        ListStorage *next=page_update(child,tier-1,n,index-begin,type,item);
        page_rows(out)[slot]=next;
    } else {
        int32_t n;
        int pack=types[type].first==TY_INTEGER&&dense_value(item,&n);
        if(count&&!old->packed) pack=0;
        out=extend&&pack==(int)old->packed?old:page_copy_leaf(old,count,type,pack);
        page_assign(out,index,item);
    }
    out->used=count+(unsigned)append;
    return out;
}
static Value page_change(Value list,unsigned index,Value item) {
    ListStorage *s=list.storage;
    if(!s||index>list.length||list.length>s->used)
        om_fail("E_INTERNAL","목록의 위치와 보이는 길이가 맞지 않습니다.");
    item.type=types[list.type].first;
    unsigned length=list.length+(index==list.length);
    if(!s->tier) {
        unsigned tier=1;
        while(tier<PAGE_HEIGHT&&length>((unsigned)PAGE_LEAF<<(tier*5))) ++tier;
        if(length>((unsigned)PAGE_LEAF<<(tier*5))) om_fail("E_RESOURCE","목록 위치표의 크기 한도를 넘었습니다.");
        list.storage=page_make(list,tier,0,length,index,item);
    } else {
        if(length>s->capacity) {
            ListStorage *root=page_branch(s->tier+1);
            page_rows(root)[0]=s;
            root->used=list.length;
            s=root;
        }
        list.storage=page_update(s,s->tier,list.length,index,list.type,item);
    }
    list.length=length;
    return list;
}
/* A conservative preflight for a path copy. A full page of wide values
   may be necessary even if all the original integers are compact. */
static size_t page_reserve(Value list) {
    size_t n=1,branches=PAGE_HEIGHT;
    if(!list.storage->tier) {
        n=list.length/PAGE_LEAF+1;
        branches=n/(PAGE_FAN-1)+PAGE_HEIGHT;
    }
    const size_t header=sizeof(Allocation)+sizeof(ListStorage);
    return n*(header+PAGE_LEAF*sizeof(Value))+branches*(header+PAGE_FAN*sizeof(ListStorage *));
}
static Value append_list(Value list,Value element) {
    if(uses_pages(list)) return page_change(list,list.length,element);
    return flat_append(list,element);
}
