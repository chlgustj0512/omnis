/* The statement scanner returns host-owned relative words, type parts and
   relocatable expression commands. Capture precisely its allocation interval,
   never a Node, resolved type, binding, checked Token or private VM object.
   WordEntry.source and .next are the only links into the first parse. */

typedef struct {
    Allocation *head,*tail;
    size_t bytes;
    unsigned next;
} ReadbackSpan;

static ReadbackSpan readback_slots[MAX_NODES];
static unsigned readback_buckets[MAX_NODES];
static unsigned readback_count,readback_ready,readback_hits,readback_freed;
static size_t readback_peak;
static int readback_custom,readback_collect;

static char *retain_text(Allocation *,size_t,const char *);
static void discard_between(Allocation *,size_t,Allocation *,size_t);

static void readback_drop(void) {
    for(unsigned i=0;i<readback_ready;i++) {
        ReadbackSpan *r=readback_slots+i;
        if(!r->head) continue;
        while(r->head) {
            Allocation *p=r->head;
            r->head=p->next;
            release_allocation(p);
        }
        readback_freed++;
    }
    readback_reserved=0;
    memset(readback_buckets,0,sizeof(readback_buckets));
}

/* Validation of the standalone package can still fail here. Until the
   package, canonical serialization, identity and revision all pass, the
   normal document allocator owns this memory, including on every exit. */
static void readback_note(WordEntry *entry,size_t before) {
    if(!readback_collect || readback_count>=MAX_NODES) return;
    ReadbackSpan *r=readback_slots+readback_count++;
    *r=(ReadbackSpan){.head=allocations,.tail=(Allocation *)entry-1,.bytes=allocated-before};
}

static unsigned readback_bucket(const char *s) {
    return (unsigned)((uintptr_t)s%MAX_NODES);
}

/* Equivalent lifetime to retain_text plus pending intervals. The copy is
   the exact, immutable body that check_link will receive. Visit intervals
   newest first, skipping over all transient compiler objects just once. */
static char *readback_body(Allocation *base,size_t bytes,const char *body) {
#ifdef OM_REUSE_LIBRARY
    if(pending_unit) return keep_unit(base,bytes,body);
#endif
    if(!readback_collect || readback_count==readback_ready)
        return retain_text(base,bytes,body);
    size_t length=strlen(body);
    char *copy=om_copy(body,length);
    Allocation *text=allocations;
    Allocation **link=&text->next;
    for(unsigned i=readback_count;i>readback_ready;i--) {
        ReadbackSpan *r=readback_slots+i-1;
        while(*link!=r->head) {
            if(*link==base) om_fail("E_INTERNAL","문장 준비 메모리의 경계를 확인하세요.");
            link=&(*link)->next;
        }
        WordEntry *entry=(WordEntry *)(r->tail+1);
        size_t offset=(size_t)(entry->source-body);
        if(offset>length || (size_t)entry->scan.bytes>length-offset ||
           memcmp(entry->source,copy+offset,(size_t)entry->scan.bytes))
            om_fail("E_INTERNAL","패키지 본문과 읽은 문장이 다릅니다.");
        entry->source=copy+offset;
        entry->next=NULL;
        *link=r->tail->next;
        r->tail->next=NULL;
        allocated-=r->bytes;
        readback_reserved+=r->bytes;
        unsigned h=readback_bucket(entry->source);
        r->next=readback_buckets[h];
        readback_buckets[h]=i;
    }
    readback_ready=readback_count;
    if(readback_peak<readback_reserved) readback_peak=readback_reserved;
    discard_between(base,bytes,text->next,allocated-text->bytes);
    return copy;
}

/* The key is a location in the already validated in-memory snapshot. No
   path, package name, mutable file or digest can select a previous result.
   The caller always reparses hierarchy, fields, expressions and contracts. */
static WordEntry *readback_take(const char *s,int bytes) {
    if(!readback_reserved || readback_collect) return NULL;
    unsigned *link=&readback_buckets[readback_bucket(s)];
    while(*link) {
        ReadbackSpan *r=readback_slots+*link-1;
        WordEntry *entry=(WordEntry *)(r->tail+1);
        if(entry->source==s && entry->scan.bytes==bytes) {
            *link=r->next;
            r->tail->next=allocations;
            allocations=r->head;
            r->head=NULL;
            readback_reserved-=r->bytes;
            allocated+=r->bytes;
            readback_hits++;
#ifdef OMNIS_TEST_READBACK_PARTIAL
            if(readback_hits==1) (void)room_for(MEMORY_LIMIT);
#endif
            return entry;
        }
        link=&r->next;
    }
    return NULL;
}

static void readback_begin(void) {
    if(readback_custom || custom_generator || edit_words || !prepare_commands) return;
    if(atexit(readback_drop)) return;
    readback_count=readback_ready=0;
    readback_collect=1;
}

static void readback_link(void) {
    readback_collect=0;
#ifdef OMNIS_TEST_READBACK_PRESSURE
    (void)room_for(MEMORY_LIMIT);
#endif
}
