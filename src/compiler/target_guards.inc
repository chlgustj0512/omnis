/* Observe the second (emitting) pass of the actual machine code generator.
   No condition here decides whether a program is admissible. */
typedef struct TargetSite TargetSite;
struct TargetSite {
    CoreFunction *function;
    int pc,reason,certain,index;
    TargetSite *next;
};
/* The guest reports the address of the jump to its fault handler.
   A source statement may contain several different checks. Only an
   exact emitted jump with the reported reason can select an instruction. */
typedef struct {
    const char *expected,*key,*lock,*source;
    unsigned offset;
    int task,reason,at_guard;
    TargetSite budget,*site;
} TargetFault;
typedef struct TargetView {
    TargetFault fault;
    /* Sites, packed slots and layouts always belong to the same plan. */
    CoreFunction *code;
    RvLayout *layouts;
    int functions;
    VirtTasks *tasks;
    int entry;
    const char *phase,*target,*operation;
    Type subject;
    int active,json,circuit,rv64;
    unsigned guards,states;
    TargetSite *first,*last;
    int count,limits,value_flow;
} TargetView;
static TargetView target_view;

/* One checked function at a time. An OBC report can release its jump
   table immediately. Native guards borrow it from their own plan. */
typedef struct {
    TargetView *view;
    CoreFunction *function;
    const TypeInfo *info;
    const unsigned char *jump;
} TargetScan;

/* Read back a straight-line integer argument. Ticks do not touch the value
   stack. A branch into the sequence invalidates everything before its target.
   Recognize one explicit sign, including the signed minimum literal pair. */
static int target_operand(const TargetScan *scan,int *cursor,int64_t *out) {
    int negate=0,sign=0;
    while(*cursor>0&&!scan->jump[*cursor]) {
        --*cursor;
        CoreInst *i=scan->function->code+*cursor;
        if(i->op==IR_TICK) continue;
        if(!sign&&i->op==IR_UNARY&&i->type==TY_INTEGER&&i->a==TY_INTEGER&&
           (equal(i->primitive,"-")||equal(i->primitive,"+"))) {
            negate=equal(i->primitive,"-"); sign=1;
            continue;
        }
        if(i->op!=IR_CONST||i->type!=TY_INTEGER) break;
        Number n=i->literal->number;
        int negative=(n.sign<0)!=negate;
        if(!n.word||n.d!=1||n.n>(uint64_t)INT64_MAX+negative) break;
        if(n.n>INT64_MAX) *out=INT64_MIN;
        else *out=negative?-(int64_t)n.n:(int64_t)n.n;
        return 1;
    }
    return 0;
}
/* Shared by literal checks and the bounded call analysis. Produce a
   signed value only after proving the arithmetic fits on this target. */
static int target_arithmetic(const char *op,int64_t a,int64_t b,int64_t *out) {
    if(equal(op,"+")) {
        if(b>0?a>INT64_MAX-b:a<INT64_MIN-b) return 1;
        *out=a+b;
    } else if(equal(op,"-")) {
        if(b>0?a<INT64_MIN+b:a>INT64_MAX+b) return 1;
        *out=a-b;
    } else if(equal(op,"*")) {
        uint64_t x=a<0?0-(uint64_t)a:(uint64_t)a,y=b<0?0-(uint64_t)b:(uint64_t)b;
        uint64_t max=(uint64_t)INT64_MAX+((a<0)!=(b<0));
        if(y&&x>max/y) return 1;
        *out=a*b;
    } else return 0;
    return -1;
}
/* Return 1 for a known trap if reached, -1 for a proven safe value at this
   particular guard, 0 for an input-dependent or unproven case. */
static int target_literal_test(const TargetScan *scan,int pc,int reason) {
    CoreInst *i=scan->function->code+pc;
    int64_t a,b;
    if(!target_operand(scan,&pc,&b)) return 0;
    if(reason==RV_DOMAIN&&i->op==IR_ITER_INIT) return b<0?1:-1;
    if(reason==RV_RANGE&&i->op==IR_UNARY&&i->a==TY_INTEGER&&equal(i->primitive,"-"))
        return b==INT64_MIN?1:-1;
    if(i->op!=IR_BINARY) return 0;
    if(reason==RV_ZERO_DIVIDE) return b==0?1:-1;
    if(!target_operand(scan,&pc,&a)) return 0;
    if(reason==RV_POWER_DOMAIN) return !a&&b<=0?1:-1;
    if(reason!=RV_RANGE||i->a!=TY_INTEGER||i->b!=TY_INTEGER) return 0;
    int64_t result;
    return target_arithmetic(i->primitive,a,b,&result);
}
static void target_record(const TargetScan *scan,int pc,int reason) {
    int test=target_literal_test(scan,pc,reason);
    if(test<0) return;
    TargetView *view=scan->view;
    TargetSite *site=om_alloc(sizeof(*site));
    *site=(TargetSite){.function=scan->function,.pc=pc,.reason=reason,.certain=test,.index=view->count};
    if(view->last) view->last->next=site;
    else view->first=site;
    if(view->fault.at_guard==reason) view->fault.site=site;
    view->last=site;
    ++view->count;
}
/* Exact arithmetic uses helper routines. Report domain conditions at the
   invoking operation rather than charging an entire helper to its last user. */
static void target_exact_check(const TargetScan *scan,int pc) {
    CoreInst *i=scan->function->code+pc;
    if(i->op==IR_BINARY&&numeric(i->a)&&numeric(i->b)) {
        if(equal(i->primitive,"/")||equal(i->primitive,"%")) target_record(scan,pc,RV_ZERO_DIVIDE);
        if(equal(i->primitive,"^")) target_record(scan,pc,RV_POWER_DOMAIN);
    }
}
/* Report only top-level types actually produced by reachable instructions.
   Do not infer that every nested use of these families is supported. */
static void target_state(const TargetScan *scan,Type type) {
    TargetView *view=scan->view;
    if(type==TY_LOGIC) view->states|=1;
    else if(type>=FIRST_COMPOUND) {
        if(scan->info[type].family==F_OPTION) view->states|=2;
        if(scan->info[type].family==F_OBSERVATION) view->states|=4;
        if(scan->info[type].family==F_RESULT) view->states|=8;
    }
}
static void target_observe(const TargetScan *scan,int pc,int exact) {
    CoreInst *i=scan->function->code+pc;
    TargetView *view=scan->view;
    target_state(scan,i->type);
    /* Options and checked arithmetic carry observable results even
       when there is no machine trap to report. */
    Type value=scan->info[i->type].family==F_RESULT?scan->info[i->type].first:i->type;
    if(scan->info[value].family==F_OPTION ||
       ((i->op==IR_UNARY||i->op==IR_BINARY) && (fixed_in(scan->info,i->a)||
        fixed_in(scan->info,i->type)||fixed_result_in(scan->info,i->type))))
        view->value_flow=1;
    unsigned guards=view->guards;
    if(guards&(1u<<RV_LIMIT)) {
        ++view->limits;
        if(view->fault.at_guard==RV_LIMIT) {
            view->fault.budget=(TargetSite){.function=scan->function,.pc=pc,.reason=RV_LIMIT};
            view->fault.site=&view->fault.budget;
        }
    }
    if(guards&(1u<<RV_RANGE)) target_record(scan,pc,RV_RANGE);
    if(guards&(1u<<RV_DOMAIN)) target_record(scan,pc,RV_DOMAIN);
    if(guards&(1u<<RV_ZERO_DIVIDE)) target_record(scan,pc,RV_ZERO_DIVIDE);
    if(exact) target_exact_check(scan,pc);
}
