/* Compiled only inside the test harness. Fail on the first bad slot. */
_Static_assert(sizeof(Value)==88,"value size");
_Static_assert(sizeof(ListStorage)==8,"list header");
#define PAGE_CHECK(x) do { if(!(x)) { fprintf(stderr,"line %d: %s\n",__LINE__,#x); return 1; } } while(0)
static ListStorage *inspect_page(ListStorage *s,unsigned at,unsigned tier) {
    while(s->tier>tier) {
        unsigned span=s->capacity/PAGE_FAN;
        s=page_rows(s)[at/span];
        at%=span;
    }
    return s;
}
static Value test_num(unsigned n) {
    return (Value){.type=TY_INTEGER,.number={.word=1,.sign=n!=0,.n=n,.d=1}};
}
static int page_tests(void) {
    types[FIRST_COMPOUND].family=F_LIST;
    types[FIRST_COMPOUND].first=TY_INTEGER;
    gc_begin();
    Value keep[6]={{.type=FIRST_COMPOUND}};
    GcRoot root;
    gc_push(&root,keep,6);
    unsigned count=1000000,spot=65536;
    for(unsigned i=0;i<count;i++) {
        keep[0]=append_list(keep[0],test_num(i+1));
        if(i==1087) keep[1]=keep[0];
        if(i==2048) keep[2]=keep[0];
    }
    PAGE_CHECK(keep[0].storage->tier==3);
    gc_collect();
    size_t before=allocated;
    keep[3]=page_change(keep[0],spot,test_num(7));
    size_t delta=allocated-before;
    gc_collect();
    unsigned shared=0,copied=0;
    for(unsigned level=0;level<=3;++level) {
        unsigned stride=PAGE_LEAF<<(level*5);
        for(unsigned at=0;at<count;at+=stride) {
            ListStorage *a=inspect_page(keep[0].storage,at,level);
            ListStorage *b=inspect_page(keep[3].storage,at,level);
            PAGE_CHECK((a!=b)==(at/stride==spot/stride));
            if(a==b) shared++; else copied++;
        }
    }
    PAGE_CHECK(copied==4 && delta==4*(sizeof(Allocation)+sizeof(ListStorage)+256));
    for(unsigned i=0;i<count;i++) {
        PAGE_CHECK(list_item(keep[0],i).number.n==i+1);
        PAGE_CHECK(list_item(keep[3],i).number.n==(i==spot?7:i+1));
    }
    /* Discard both million-element roots. The high-water mark must fall
       even if both shorter prefixes were visited in the opposite order. */
    keep[0]=(Value){0}; keep[3]=(Value){0};
    gc_collect();
    PAGE_CHECK(keep[1].storage->used==2048 && keep[2].storage->used==2049);
    keep[4]=page_change(keep[2],1,test_num(11));
    keep[5]=append_list(keep[2],test_num(61));
    keep[4]=append_list(keep[4],test_num(62));
    gc_collect();
    PAGE_CHECK(list_item(keep[4],2049).number.n==62 && list_item(keep[5],2049).number.n==61);
    PAGE_CHECK(list_item(keep[4],1).number.n==11 && list_item(keep[2],1).number.n==2);
    keep[2]=keep[4]=keep[5]=(Value){0};
    gc_collect();
    PAGE_CHECK(keep[1].storage->used==1088);
    for(unsigned i=1088;i<4161;i++) {
        keep[1]=append_list(keep[1],test_num(2*i));
        if(i%63==0) gc_collect();
    }
    for(unsigned i=0;i<4161;i++) PAGE_CHECK(list_item(keep[1],i).number.n==(i<1088?i+1:2*i));
    gc_pop(&root);
    gc_collect();
    PAGE_CHECK(allocated==gc_base_bytes);
    printf("{\"length\":%u,\"position\":%u,\"changedNodes\":%u,\"sharedNodes\":%u,\"bytes\":%zu,\"collections\":%zu}\n",
           count,spot+1,copied,shared,delta,task_run->gc.cycles);
    return 0;
}
#undef PAGE_CHECK
