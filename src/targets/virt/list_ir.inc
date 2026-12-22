/* A list is a flat sequence of checked scalar values. The reference
   travels in one word. Supporting a list must never make it eligible
   for a fixed-size channel or a packed record. */
enum { VL_COUNT=13, VL_MAX=4096, VL_TAG=17 };
static int vl_list(Type t) {
    return types[t].family==F_LIST && (types[t].first==TY_INTEGER||channel_scalar(types[t].first)||
                                      vf_capability(types[t].first));
}
static int vl_result(Type t) {
    while(types[t].family==F_RESULT) t=types[t].first;
    return vl_list(t);
}
static int vl_width(Type item) {
    int n=(item==TY_INTEGER||vf_capability(item))?64:truth_type(item)?2:bit_width(item)?bit_width(item):abs(fixed_bits[item]);
    core_require(n>=1&&n<=64);
    return n<=8?0:n<=16?1:n<=32?2:3;
}
static Type vl_operand(Type t) {
    if(types[t].family==F_OPTION) t=types[t].first;
    return vl_list(t)?t:0;
}
static int vl_equal(CoreInst *i) {
    return i->c==EX_STRUCTURE_EQUAL || equal(i->primitive,"=");
}
static Type vl_type(CoreInst *i) {
    switch(i->op) {
        case IR_MAKE_LIST: case IR_LIST: case IR_ITER_NEXT:
            return vl_list(i->type)?i->type:0;
        case IR_PUT: return vl_list(i->b)?i->b:0;
        case IR_BINARY: return vl_operand(i->a);
        case IR_LIST_REPLACE: return vl_list(types[i->type].first)?types[i->type].first:0;
        default: return 0;
    }
}
static const char *vl_site(CoreInst *i) {
    if(!vl_type(i)) return NULL;
    if(i->op==IR_MAKE_LIST && i->a) return "list.make";
    if(i->op==IR_ITER_NEXT) return "list.next";
    if(i->op==IR_LIST_REPLACE) return "list.replace";
    if(i->op==IR_PUT) return "list.append";
    if(i->op!=IR_BINARY) return NULL;
    if(vl_list(i->a)) {
        if(i->c==EX_APPEND) return "list.append";
        if(i->c==EX_AT) return "list.at";
    }
    if(i->a==i->b && (vl_equal(i)||equal(i->primitive,"!="))) return "list.compare";
    om_fail("E_VIRT_LIST","기기에서 목록은 같음과 다름만 비교할 수 있습니다.");
    return NULL;
}
/* A normal call uses the caller's budget, including recursive cycles.
   A new task, scope or deferred cleanup gets its own admission check.
   Propagate potential allocations backwards once per direct call edge. */
static void vl_writers(VirtTasks *v) {
    typedef struct Caller { int fn; struct Caller *next; } Caller;
    size_t n=(size_t)function_count;
    Caller **users=om_alloc(n*sizeof(*users));
    int *queue=om_alloc(n*sizeof(*queue)),count=0;
    unsigned char *writes=v->list_writers=om_alloc(n);
    for(int k=0;k<function_count;k++) {
        CoreFunction *f=core_functions+k;
        if(!f->source) continue;
        for(int j=0;j<f->count;j++) {
            CoreInst *i=f->code+j;
            if(i->op==IR_CALL) {
                core_require(i->a>=0 && i->a<function_count);
                Caller *edge=om_alloc(sizeof(*edge));
                edge->fn=k; edge->next=users[i->a]; users[i->a]=edge;
            } else if(vl_type(i) && ((i->op==IR_MAKE_LIST && i->a) ||
                      i->op==IR_LIST_REPLACE || i->op==IR_PUT ||
                      (i->op==IR_BINARY && i->c==EX_APPEND))) {
                writes[k]=1;
                queue[count++]=k;
                break;
            }
        }
    }
    if(!count) om_fail("E_ARGUMENT","--list-reserve에는 새 목록 칸을 쓸 수 있는 작업이 필요합니다.");
    for(int k=0;k<count;k++) {
        for(Caller *p=users[queue[k]];p;p=p->next) if(!writes[p->fn]) {
            writes[p->fn]=1;
            queue[count++]=p->fn;
        }
    }
    for(int k=0;k<v->count;k++) if(writes[v->roots[k]]) v->list_initial+=v->list_reserve;
    if(v->list_initial>VT_LIST_CAP)
        om_fail("E_ARGUMENT","시작 작업들의 목록 예약 합계가 기기 한도 64칸을 넘습니다.");
}
static int vl_arguments(CoreInst *i) {
    return i->op==IR_MAKE_LIST?i->a:i->op==IR_ITER_NEXT?0:i->op==IR_LIST_REPLACE?3:2;
}
static void vl_frame(CoreFunction *f,RvLayout *l) {
    /* Iterator data and its position must both survive suspension. When
       the ABI has no flag area, add a private position per iterator. */
    if(!l->shadow && f->iterators) {
        l->frame+=16*((f->iterators+1)/2);
        if(l->frame>2032) om_fail("E_RV_LIMIT","목록 순회 위치를 보관하면 호출 공간 2032바이트를 넘습니다.");
    }
}
static int vl_position(RvEmit *e,CoreFunction *f,int k) {
    RvLayout *l=e->layout;
    return k+(l->shadow?l->shadow+1+f->slots:l->frame/8-f->iterators);
}
static void vl_length(RvEmit *e,int reg) { vr_slice(e,reg,6,VL_COUNT,0); }
