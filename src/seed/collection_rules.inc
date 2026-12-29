/* An extent says what fraction of a collection can survive evaluation,
   independently of whether its elements currently owe any result. The VM
   receives bounded facts only. It never sees source pointers or type IDs. */
typedef enum { CL_GET,CL_OFFSET,CL_SIZE,CL_FROM,CL_TO,CL_ITEM,CL_REPLACE } CollectionOp;
enum { CL_LOST,CL_PART,CL_ALL };
enum { CL_EMPTY,CL_OWES,CL_REJECT };
#ifdef OMNIS_BOOTSTRAP_NATIVE
static int collections_enabled;
static unsigned collection_plans,collection_results,collection_calls,collection_reuses;
typedef struct { unsigned tag,size,number; int answer; } CollectionMemo;
static CollectionMemo collection_memo[128];
static int collection_answers[3][2][2];
static void begin_collection_check(void) {
    collections_enabled=om_collections_available();
    memset(collection_memo,0,sizeof(collection_memo));
    memset(collection_answers,0,sizeof(collection_answers));
}
#endif

/* A replacement has an additional piece of information: 0 means a dynamic
   index or size, 1 means a definite miss, k+1 means the old k-th cell goes.
   List indices are one-based. Checked arrays use zero-based offsets. */
static int collection_plan(CollectionOp op,unsigned size,int fixed,unsigned number) {
    int expected=CL_PART;
    switch(op) {
        case CL_GET: if(size==1) expected=CL_ALL; break;
        case CL_OFFSET: if(size==1 && fixed && !number) expected=CL_ALL; break;
        case CL_SIZE: expected=CL_LOST; break;
        case CL_FROM: if(fixed) expected=size==number?CL_ALL:CL_LOST; break;
        case CL_TO: expected=CL_ALL; break;
        case CL_ITEM: if(fixed && size==1 && number==1) expected=CL_ALL; break;
        case CL_REPLACE: expected=!fixed?0:(number>0 && number<=size)?(int)number+1:1; break;
    }
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(collections_enabled) {
        static const char *const labels[]={"array-get","array-at","length","from-list","to-list","list-at"};
        ++collection_plans;
        unsigned tag=1+2*(unsigned)op+(unsigned)fixed;
        CollectionMemo *m=&collection_memo[result_index(size,number,tag)];
        if(m->tag==tag && m->size==size && m->number==number) {
            ++collection_reuses;
            return m->answer;
        }
        ++collection_calls;
        int answer=op==CL_REPLACE ? om_replace_plan(size,fixed,number)
                                 : om_collection_extent(labels[op],size,fixed,number);
        if(answer!=expected) om_fail("E_BIND_PROFILE","목록·배열의 전달 범위가 기준 규칙과 다릅니다.");
        *m=(CollectionMemo){tag,size,number,answer};
        return answer;
    }
#endif
    return expected;
}
static unsigned collection_index(Expr *index,unsigned size) {
    unsigned value;
    /* Keep a literal out-of-bounds, even if it does not fit in a C word.
       Only the classification travels to the checker; the expression and
       arbitrary-precision runtime value are never rewritten. */
    return index && index->kind==EX_VALUE && num_bounded_unsigned(index->value.number,size,&value)
           ? value : size+1;
}
static int collection_outcome(Expr *source,int extent,int pending,const char *message) {
    int offset;
    int stored=pending && extent!=CL_ALL && result_place(source,&offset)!=NULL;
    int answer=!pending?CL_EMPTY:extent==CL_ALL?CL_OWES:!stored?CL_REJECT:extent==CL_PART?CL_OWES:CL_EMPTY;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(collections_enabled) {
        ++collection_results;
        int *cached=&collection_answers[extent][!!pending][stored];
        if(*cached) { ++collection_reuses; answer=*cached-1; }
        else {
            ++collection_calls;
            int checked=om_kept_result(extent,!!pending,stored);
            if(checked!=answer) om_fail("E_BIND_PROFILE","목록·배열에서 남는 결과의 판정이 기준 규칙과 다릅니다.");
            *cached=checked+1;
            answer=checked;
        }
    }
#endif
    if(answer==CL_REJECT) om_fail("E_UNHANDLED","%s",message);
    return answer==CL_OWES;
}

static int collection_read(Expr *e,ResultFlow *flow,int consume,const StageSite *staged) {
    CollectionOp op;
    unsigned size=0,number=0;
    int literal=e->left->kind==EX_LIST;
    int fixed=e->right && e->right->kind==EX_VALUE;
    const char *message="일부만 조회하면 나머지 결과가 사라집니다. 목록을 보관하거나 각각 반복으로 처리하세요.";
    if(e->kind==EX_ARRAY_OP) {
        static const CollectionOp ops[ARR_COUNT]={[ARR_GET]=CL_GET,[ARR_AT]=CL_OFFSET,[ARR_LENGTH]=CL_SIZE,
                                                 [ARR_FROM]=CL_FROM,[ARR_TO]=CL_TO};
        op=ops[e->slot];
        message="배열에서 누락될 수 있는 결과를 먼저 보관하거나 처리하세요.";
        if(op==CL_FROM) {
            size=types[e->annotation].array_length;
            number=literal?e->left->length:0;
            fixed=literal;
        } else size=types[e->left->type].array_length;
    } else {
        op=e->kind==EX_AT?CL_ITEM:CL_SIZE;
        size=literal?e->left->length:0;
        fixed=fixed && literal;
    }
    if(fixed && e->right) number=collection_index(e->right,size);
    int extent=collection_plan(op,size,fixed,number);
    int owes=result_expression(e->left,flow,extent==CL_ALL && consume,staged);
    int pending=collection_outcome(e->left,extent,owes,message);
    if(e->right) {
        StageSite here={.expression=e,.next=1};
        const StageSite *waiting=stage_after(&here,staged,extent==CL_ALL?ST_ELEMENT:ST_BORROW,0,owes);
        result_expression(e->right,flow,0,waiting);
    }
    return pending;
}

static int collection_replace(Expr *e,ResultFlow *flow,int consume,const StageSite *staged) {
    int fixed=e->left->kind==EX_LIST && e->right->kind==EX_VALUE;
    unsigned size=fixed?e->left->length:0;
    int plan=collection_plan(CL_REPLACE,size,fixed,fixed?collection_index(e->right,size):0);
    int pending=0;
    StageSite here={.expression=e};
    const StageSite *waiting=staged;
    if(plan) {
        int position=plan-1,n=0;
        for(Expr *v=e->left->elements;v;v=v->next_element) {
            ++n;
            int keep=position && n!=position;
            int owes=result_expression(v,flow,keep && consume,waiting);
            waiting=stage_after(&here,waiting,keep?ST_ELEMENT:ST_BORROW,n-1,owes);
            if(collection_outcome(v,keep?CL_ALL:CL_LOST,owes,
                                  "교체로 사라질 칸의 결과를 먼저 보관하거나 처리하세요.")) pending=1;
        }
    } else {
        int owes=result_expression(e->left,flow,0,staged);
        pending=collection_outcome(e->left,CL_PART,owes,"교체할 목록의 결과를 먼저 보관하거나 처리하세요.");
        waiting=stage_after(&here,waiting,ST_BORROW,0,pending);
    }
    result_expression(e->right,flow,0,waiting);
    int item=result_expression(e->elements,flow,plan>1 && consume,waiting);
    int added=collection_outcome(e->elements,!plan?CL_PART:plan==1?CL_LOST:CL_ALL,item,
                                 "범위 밖이면 새 값이 들어가지 않습니다. 새 결과를 먼저 보관하거나 처리하세요.");
    return pending || added;
}
