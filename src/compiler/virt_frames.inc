/* Match the caller and receiver against the fixed OM-RV1 calling convention.
   The cached recipe never contains a target PC, pointer or frame offset. */
int om_frame_plan(int call,const int *scalars,const int *items,int count,int *out);

static void rv_abi_require(int valid) {
    if(!valid) om_fail("E_RV_ABI","호출하는 함수와 받는 함수의 값 또는 실패 표시가 맞지 않습니다.");
}
/* Slots beyond the eight physical pairs have symbolic plan codes.
   These codes are never passed to the instruction encoder as registers. */
enum { RV_REG_ARGS=8, RV_PLAN_ARGS=16 };
_Static_assert(MAX_PARAMS<=RV_PLAN_ARGS,"review the Omnis frame rule for larger signatures");
static int rv_value_code(int slot) { return (slot<RV_REG_ARGS?A0:32)+slot; }
static int rv_tag_code(int slot) { return (slot<RV_REG_ARGS?20:48)+slot; }
static void rv_open_frame(RvEmit *e,const RvLayout *l) {
    if(e->rx) rx_frame(e,l->frame);
    else rv_addi(e,SP,SP,-l->frame);
}
/* Only materialize the mapping in the target copy. A cached function's
   instructions, typed slots and source-level trace IDs remain unchanged. */
static void rv_copy_code(CoreFunction *f) {
    CoreInst *ops=om_alloc((size_t)f->count*sizeof(*ops));
    memcpy(ops,f->code,(size_t)f->count*sizeof(*ops));
    f->code=ops; f->capacity=f->count;
}
static void rv_pack_frame(CoreFunction *f) {
    int width=frame_width(f);
    Type *types_by_cell=om_alloc((size_t)width*sizeof(Type));
    for(int k=0;k<f->slots;k++) {
        int h=frame_cell(f,k);
        rv_abi_require(h>=0 && h<width && (k>=f->params || h==k));
        rv_abi_require(!types_by_cell[h] || types_by_cell[h]==f->locals[k]);
        types_by_cell[h]=f->locals[k];
    }
    rv_copy_code(f);
    for(int pc=0;pc<f->count;pc++) {
        CoreInst *i=f->code+pc;
        int k=frame_operand(i);
        if(k<0) continue;
        if(i->op==IR_ITER_NEXT) i->b=frame_cell(f,k);
        else i->a=frame_cell(f,k);
    }
    f->locals=types_by_cell; f->slots=width; f->plan=NULL;
}
/* Compact only when the ordinary device frame cannot fit. Intervals are
   proved from instructions, including for stored OBC. One INIT/NEXT pair
   per slot, nested or disjoint bodies, no entry that bypasses its INIT.
   This also allows sibling loops inside an enclosing backward jump. */
static int rv_pack_iterators(const RvEmit *e,CoreFunction *f,int detached) {
    typedef struct { int init,end,parent,cell,next; } Span;
    Allocation *base=allocations;
    size_t before=allocated;
    Span *span=om_alloc(((size_t)f->iterators+1)*sizeof(*span));
    int *owner=om_alloc((size_t)f->count*sizeof(int));
    int *free_by_type=om_alloc((size_t)e->program.types*sizeof(int));
    int top=0,used=0;
    for(int pc=0;pc<f->count;pc++) {
        while(top && span[top].end==pc) {
            Span *s=span+top;
            Type t=f->code[s->init].type;
            /* Do not shorten reference lifetimes or change suspended roots. */
            if(t==TY_INTEGER || e->program.info[t].family==F_ARRAY) {
                s->next=free_by_type[t];
                free_by_type[t]=top;
            }
            top=s->parent;
        }
        owner[pc]=top;
        const CoreInst *i=f->code+pc;
        if(i->op==IR_ITER_NEXT && (top!=i->a+1 || pc!=span[top].init+2)) goto keep;
        if(i->op!=IR_ITER_INIT) continue;
        Span *s=span+i->a+1;
        if(s->end || pc+2>=f->count || i[1].op!=IR_TICK ||
           i[2].op!=IR_ITER_NEXT || i[2].a!=i->a || i[2].type!=i->type ||
           i[2].c<=pc+2 || (top && i[2].c>span[top].end)) goto keep;
        s->init=pc; s->end=i[2].c; s->parent=top;
        int old=free_by_type[i->type];
        s->cell=old?span[old].cell:used++;
        if(old) free_by_type[i->type]=span[old].next;
        top=i->a+1;
    }
    if(used==f->iterators) goto keep;
    for(int pc=0;pc<f->count;pc++) {
        int to[3],n=obc_destinations(f->code+pc,to);
        for(int k=0;k<n;k++) {
            int id=owner[to[k]];
            if(id && (pc<=span[id].init || pc>=span[id].end)) goto keep;
        }
    }
    Allocation *end=allocations;
    size_t after=allocated;
    if(!detached) rv_copy_code(f);
    for(int pc=0;pc<f->count;pc++) {
        CoreInst *i=f->code+pc;
        if(i->op==IR_ITER_INIT || i->op==IR_ITER_NEXT) i->a=span[i->a+1].cell;
    }
    f->iterators=used;
    discard_between(base,before,end,after);
    return 1;
keep:
    release_since(base,before);
    return 0;
}
/* Count progress words before packing and aligning the frame. Lists and
   packed arrays share this layout, but only lists are GC roots. Times loops
   already keep their remaining count in the iterator word itself. */
static int rv_iterator_words(RvEmit *e,CoreFunction *f,RvLayout *l,int marked,int lists) {
    int words=f->iterators;
    if(marked || !words || words>254 || e->rx) return words;
    const TypeInfo *info=e->program.info;
    int extra=0;
    for(int pc=0;pc<f->count;pc++) {
        const CoreInst *i=f->code+pc;
        if(i->op!=IR_ITER_INIT || l->depth[pc]<0) continue;
        Family kind=info[i->type].family;
        if(!(lists && kind==F_LIST) && !(kind==F_ARRAY && packed_width_in(info,i->type))) continue;
        if(!l->positions) l->positions=om_alloc((size_t)words);
        if(!l->positions[i->a]) l->positions[i->a]=(unsigned char)++extra;
    }
    return words+extra;
}
static int rv_position(RvEmit *e,CoreFunction *f,int k) {
    RvLayout *l=e->layout;
    if(l->shadow) return l->shadow+1+f->slots+k;
    rv_abi_require(l->positions && l->positions[k]);
    int slot=f->slots+f->iterators+l->positions[k];
    rv_abi_require(slot<l->entry[0]);
    return slot;
}
static void rv_frame_rule(RvEmit *e,CoreFunction *f,RvLayout *l,int lists) {
    location(f->source);
    if(f->params>RV_PLAN_ARGS)
        om_fail("E_RV_LIMIT","기기의 함수 입력 한도를 넘습니다.");
    rv_abi_require(f->params>=0 && f->slots>=f->params && f->iterators>=0 && f->stack_size>=0);
    int tags[RV_PLAN_ARGS]={0},inside=0,used=0;
    for(int pc=0;pc<f->count;pc++) if(rv_checked_in(e->program.info,f->code[pc].type)) inside=1;
    for(int j=0;j<f->params;j++) used|=(tags[j]=rv_checked_in(e->program.info,f->locals[j]));
    int result=rv_checked_in(e->program.info,f->result);
    /* Preserve layouts that already fit. The Omnis rule makes the final
       decision on the compact layout too, including the optional tag area. */
    int marked=inside||used||result;
    int loops=rv_iterator_words(e,f,l,marked,lists);
    int detached=f->plan && (1+f->slots+loops+f->stack_size)*(1+marked)>254;
    if(detached) rv_pack_frame(f);
    if(f->iterators>1 && (1+f->slots+loops+f->stack_size)*(1+marked)>254 &&
       rv_pack_iterators(e,f,detached)) {
        if(l->positions) memset(l->positions,0,(size_t)f->iterators);
        loops=rv_iterator_words(e,f,l,marked,lists);
    }
    int data[]={f->slots,loops,f->stack_size,inside,result};
    int *plan=l->entry=om_alloc((size_t)(5+4*f->params)*sizeof(int));
    int length=om_frame_plan(0,data,tags,f->params,plan);
    if(length<0) om_fail("E_RV_LIMIT","기기 호출 공간 2032바이트를 넘습니다. 지역 값 %d칸, 반복 %d칸, 임시 값 %d칸, 복귀 위치 1칸%s",
                         f->slots,loops,f->stack_size,marked?"과 같은 크기의 상태 표시가 필요합니다.":"이 필요합니다.");
    int cells=1+f->slots+loops+f->stack_size;
    rv_abi_require(length==5+4*f->params && cells<=254 && plan[0]+f->stack_size==cells &&
        plan[1]==(marked?cells:0) && plan[2]>=8*(cells+plan[1]) && plan[2]<8*(cells+plan[1])+16 &&
        !(plan[2]&15) && plan[3]==A0 && plan[4]==12*result);
    for(int j=0;j<f->params;j++) {
        int *r=plan+5+4*j;
        rv_abi_require(r[0]==j+1 && r[1]==rv_value_code(j) &&
            r[2]==tags[j]*(plan[1]+r[0]) && r[3]==tags[j]*rv_tag_code(j));
    }
    l->frame=plan[2];
    l->shadow=plan[1];
}

/* A task enters through the same function prologue as a direct call.
   Use its verified receive plan for both the sender and the monitor. */
typedef struct { int value,tag; } RvArgRegisters;
static RvArgRegisters rv_arg_registers(const RvLayout *target,int slot) {
    rv_abi_require(slot>=0 && slot<RV_REG_ARGS);
    const int *input=target->entry+5+4*slot;
    return (RvArgRegisters){input[1],input[3]};
}
static void rv_emit_argument(RvEmit *e,int pos,RvArgRegisters regs) {
    if(regs.tag) {
        rv_abi_require(e->layout->shadow!=0);
        rv_ld(e,regs.tag,e->layout->shadow+e->operands+pos);
    }
    rv_get(e,regs.value,pos);
}
static void rv_frame_inputs(RvEmit *e,int params) {
    for(int j=0;j<params && j<RV_REG_ARGS;j++) {
        const int *r=e->layout->entry+5+4*j;
        rv_sd(e,r[1],r[0]);
        if(r[3]) rv_sd(e,r[3],r[2]);
    }
}

/* Reserve once, after checking depth. T2 addresses the caller while SP
   addresses the fully sized callee, including record and iterator storage.
   No helper, allocation or user expression can run during the transfer. */
static void rv_extended_inputs(RvEmit *e,CoreInst *i,const RvLayout *target,const int *moves) {
    rv_addi(e,T2,SP,0);
    rv_open_frame(e,target);
    for(int k=0;k<i->b;k++) {
        const int *r=moves+3*k;
        int slot=i->arg_slots[k],pos=r[0],src=e->operands+pos;
        const int *in=target->entry+5+4*slot;
        int spilled=slot>=RV_REG_ARGS;
        if(r[2]) {
            int tag=spilled?T0:r[2];
            rv_i(e,3,tag,3,T2,8*(e->layout->shadow+src));
            if(spilled) rv_sd(e,tag,in[2]);
        }
        int value=spilled?T0:r[1];
        if(!e->rx && pos<4) rv_addi(e,value,VREG+pos,0);
        else rv_i(e,3,value,3,T2,8*src);
        if(spilled) rv_sd(e,value,in[0]);
        if(e->rx) rv_fields(e,FORM_S,0,0,3,T2,0,8*src);
    }
}

typedef struct { int count,scalars[3],order[RV_PLAN_ARGS],out[9+3*RV_PLAN_ARGS]; } RvCallRule;
struct RvCalls { RvCallRule rows[64]; };
static void rv_call_rule(RvEmit *e,CoreInst *i,int h) {
    struct RvCalls *rules=e->recipes->calls;
    rv_abi_require(i->a>=0 && i->a<e->program.declarations);
    int slot=e->program.slots?e->program.slots[i->a]-1:i->a;
    rv_abi_require(slot>=0 && slot<e->program.functions);
    CoreFunction *dest=e->program.code+slot;
    RvLayout *target=e->functions+slot;
    int n=i->b,flag=e->layout->shadow+e->operands;
    rv_abi_require(dest->source && n==dest->params && n>=0 && n<=RV_PLAN_ARGS && h>=n && h<=253);
    int stride=n>RV_REG_ARGS?RV_PLAN_ARGS:RV_REG_ARGS;
    RvCallRule key={.count=n,.scalars={h,e->rx!=NULL,rv_checked_in(e->program.info,i->type)}};
    unsigned hash=(unsigned)(h+257*n+31*key.scalars[1]+17*key.scalars[2]),seen=0;
    for(int k=0;k<n;k++) {
        int slot=i->arg_slots[k];
        rv_abi_require(slot>=0 && slot<n && !(seen&(1u<<slot)));
        seen|=1u<<slot;
        key.order[k]=slot+stride*rv_checked_in(e->program.info,dest->locals[slot]);
        hash=hash*33u+(unsigned)key.order[k];
    }
    RvCallRule *item=rules->rows+(hash%64);
    if(!item->out[1] || item->count!=n || memcmp(key.scalars,item->scalars,sizeof key.scalars) ||
       memcmp(key.order,item->order,sizeof key.order)) {
        int length=om_frame_plan(1,key.scalars,key.order,n,key.out);
        if(length<0) om_fail("E_RV_LIMIT","함수 입력 수 또는 호출 공간 2032바이트 한도를 넘습니다.");
        int keep=e->rx?0:(h-n<4?h-n:4);
        rv_abi_require(length==5+keep+3*n && key.out[0]==h-n && key.out[1]==A0 &&
            key.out[2]==12*key.scalars[2] && key.out[3]==key.scalars[1] && key.out[4]==keep);
        for(int k=0;k<keep;k++) rv_abi_require(key.out[5+k]==VREG+k);
        for(int k=0;k<n;k++) {
            const int *r=key.out+5+keep+3*k;
            rv_abi_require(r[0]==h-n+k && r[1]==rv_value_code(i->arg_slots[k]) &&
                r[2]==(key.order[k]>=stride ? rv_tag_code(i->arg_slots[k]) : 0));
        }
        *item=key;
    }
    /* Even on a cache hit, validate both sides before emitting any transfers. */
    const int *p=item->out;
    int kept=p[4];
    rv_abi_require(p[1]==target->entry[3] && p[2]==target->entry[4] &&
        (!p[2] || e->layout->shadow));
    for(int k=0;k<n;k++) {
        const int *r=p+5+kept+3*k;
        const int *in=target->entry+5+4*i->arg_slots[k];
        rv_abi_require(r[1]==in[1] && r[2]==in[3] && (!r[2] || e->layout->shadow));
    }
    for(int k=0;k<kept;k++) rv_sd(e,p[5+k],e->operands+k);
    if(n>RV_REG_ARGS) {
        rv_guard(e,RV_DIFFERENT,DEPTH,0,RV_LIMIT);
        rv_extended_inputs(e,i,target,p+5+kept);
    } else {
        for(int k=0;k<n;k++) {
            const int *r=p+5+kept+3*k;
            rv_emit_argument(e,r[0],(RvArgRegisters){r[1],r[2]});
            if(p[3]) rv_set(e,r[0],0);
        }
        rv_guard(e,RV_DIFFERENT,DEPTH,0,RV_LIMIT);
    }
    rv_j(e,RA,target->start); e->resume=e->pc;
    for(int k=0;k<kept;k++) rv_ld(e,p[5+k],e->operands+k);
    rv_set(e,p[0],p[1]);
    if(p[2]) rv_sd(e,p[2],flag+p[0]);
}
