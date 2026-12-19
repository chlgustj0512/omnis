/* Result obligations are keyed by the checked declaration, not its name,
   frame cell or a function-wide bit offset. Only owners still pending on
   this path have entries. A record's bit positions are relative to itself. */
enum { RF_WORDS=(OM_RESULT_FIELDS+63)/64 };
typedef struct { uint64_t bits[RF_WORDS]; } ResultFields;
typedef struct { const Node *owner; ResultFields fields; } OwnedResult;
typedef struct ResultBlock ResultBlock;
struct ResultBlock { ResultBlock *next; int capacity; OwnedResult rows[]; };
typedef struct { ResultBlock *spare; } ResultPool;
typedef struct LoopFlow LoopFlow;
typedef struct {
    ResultPool *pool;
    ResultBlock *block;
    OwnedResult single;
    int count,pending_tail;
    LoopFlow *loop;
} ResultFlow;
struct LoopFlow {
    Node *node; LoopFlow *outer;
    int base_tail,own_tail,has_break,has_continue;
    ResultFlow breaks,continues;
};

static const OwnedResult *pending_rows(const ResultFlow *flow) {
    return flow->block?flow->block->rows:&flow->single;
}
static void recycle_results(ResultFlow *flow) {
    if(flow->block) {
        flow->block->next=flow->pool->spare;
        flow->pool->spare=flow->block;
        flow->block=NULL;
    }
    flow->count=0;
}
/* Scratch blocks belong to this check only. Forks never share writable
   rows and repeated branches recycle their capacity before the next fork. */
static OwnedResult *reserve_results(ResultFlow *flow,int count) {
    if(!flow->block && count<=1) return &flow->single;
    if(flow->block && flow->block->capacity>=count) return flow->block->rows;
    ResultBlock **at=&flow->pool->spare;
    while(*at && (*at)->capacity<count) at=&(*at)->next;
    ResultBlock *b=*at;
    if(b) *at=b->next;
    else {
        int capacity=4;
        while(capacity<count) capacity*=2;
        b=om_alloc(sizeof(*b)+(size_t)capacity*sizeof(OwnedResult));
        b->capacity=capacity;
    }
    int kept=flow->count;
    if(kept) memcpy(b->rows,pending_rows(flow),(size_t)kept*sizeof(OwnedResult));
    recycle_results(flow);
    flow->block=b; flow->count=kept;
    return b->rows;
}
static ResultFlow fork_results(const ResultFlow *src) {
    ResultFlow fork={.pool=src->pool,.loop=src->loop,.pending_tail=src->pending_tail};
    if(src->count) {
        OwnedResult *dest=reserve_results(&fork,src->count);
        memcpy(dest,pending_rows(src),(size_t)src->count*sizeof(*dest));
        fork.count=src->count;
    }
    return fork;
}
/* Checked logical slots are unique within a function, in declaration
   order. Keep that order even after reassignment or backwards transfers. */
static int owner_position(const ResultFlow *flow,const Node *owner) {
    const OwnedResult *rows=pending_rows(flow);
    int left=0,right=flow->count;
    while(left<right) {
        int mid=left+(right-left)/2;
        if(rows[mid].owner->slot<owner->slot) left=mid+1;
        else right=mid;
    }
    if(left<flow->count && rows[left].owner->slot==owner->slot && rows[left].owner!=owner)
        om_fail("E_INTERNAL","같은 지역 번호가 다른 결과 선언에 연결됐습니다.");
    return left;
}
static ResultFields *pending_fields(ResultFlow *flow,const Node *owner,int create) {
    int at=owner_position(flow,owner);
    int found=at<flow->count && pending_rows(flow)[at].owner==owner;
    if(!found && !create) return NULL;
    OwnedResult *rows=reserve_results(flow,flow->count+!found);
    if(!found) {
        if(at<flow->count) memmove(rows+at+1,rows+at,(size_t)(flow->count-at)*sizeof(*rows));
        rows[at]=(OwnedResult){.owner=owner};
        ++flow->count;
    }
    return &rows[at].fields;
}
static uint64_t first_result_word(const ResultFields *fields) {
    for(int i=0;i<RF_WORDS;++i) if(fields->bits[i]) return fields->bits[i];
    return 0;
}
static void forget_handled(ResultFlow *flow,const Node *owner,const ResultFields *fields) {
    if(first_result_word(fields)) return;
    int at=owner_position(flow,owner);
    OwnedResult *rows=reserve_results(flow,flow->count);
    if(at>=flow->count || rows[at].owner!=owner)
        om_fail("E_INTERNAL","처리한 결과의 선언을 찾지 못했습니다.");
    --flow->count;
    if(at<flow->count) memmove(rows+at,rows+at+1,(size_t)(flow->count-at)*sizeof(*rows));
}
