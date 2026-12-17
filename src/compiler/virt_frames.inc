/* Match the caller and receiver against the fixed OM-RV1 calling convention.
   The cached recipe never contains a target PC, pointer or frame offset. */
int om_frame_plan(int call,const int *scalars,const int *items,int count,int *out);

static void rv_abi_require(int valid) {
    if(!valid) om_fail("E_RV_ABI","호출하는 함수와 받는 함수의 값 또는 실패 표시가 맞지 않습니다.");
}
static void rv_frame_rule(CoreFunction *f,RvLayout *l) {
    if(f->params>8)
        om_fail("E_RV_LIMIT","함수당 입력 8개 또는 호출 공간 2032바이트 한도를 넘습니다.");
    rv_abi_require(f->params>=0 && f->slots>=f->params && f->iterators>=0 && f->stack_size>=0);
    int tags[8]={0},inside=0,used=0;
    for(int pc=0;pc<f->count;pc++) if(rv_checked(f->code[pc].type)) inside=1;
    for(int j=0;j<f->params;j++) used|=(tags[j]=rv_checked(f->locals[j]));
    int result=rv_checked(f->result);
    int data[]={f->slots,f->iterators,f->stack_size,inside,result};
    int *plan=l->entry;
    int length=om_frame_plan(0,data,tags,f->params,plan);
    int cells=1+f->slots+f->iterators+f->stack_size;
    int marked=inside||used||result;
    rv_abi_require(length==5+4*f->params && cells<=254 && plan[0]+f->stack_size==cells &&
        plan[1]==(marked?cells:0) && plan[2]>=8*(cells+plan[1]) && plan[2]<8*(cells+plan[1])+16 &&
        !(plan[2]&15) && plan[3]==A0 && plan[4]==12*result);
    for(int j=0;j<f->params;j++) {
        int *r=plan+5+4*j;
        rv_abi_require(r[0]==j+1 && r[1]==A0+j &&
            r[2]==tags[j]*(plan[1]+r[0]) && r[3]==tags[j]*(20+j));
    }
    l->frame=plan[2];
    l->shadow=plan[1];
}

/* A task enters through the same function prologue as a direct call.
   Use its verified receive plan for both the sender and the monitor. */
typedef struct { int value,tag; } RvArgRegisters;
static RvArgRegisters rv_arg_registers(const RvLayout *target,int slot) {
    rv_abi_require(slot>=0 && slot<8);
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
    for(int j=0;j<params;j++) {
        const int *r=e->layout->entry+5+4*j;
        rv_sd(e,r[1],r[0]);
        if(r[3]) rv_sd(e,r[3],r[2]);
    }
}

static void rv_call_rule(RvEmit *e,CoreInst *i,int h) {
    typedef struct { int count,scalars[3],order[8],out[37]; } Recipe;
    static Recipe cache[64];
    rv_abi_require(i->a>=0 && i->a<function_count);
    CoreFunction *dest=core_functions+i->a;
    RvLayout *target=e->functions+i->a;
    int n=i->b,flag=e->layout->shadow+e->operands;
    rv_abi_require(dest->source && n==dest->params && n>=0 && n<=8 && h>=n && h<=253);
    Recipe key={.count=n,.scalars={h,e->rx!=NULL,rv_checked(i->type)}};
    unsigned hash=(unsigned)(h+257*n+31*key.scalars[1]+17*key.scalars[2]),seen=0;
    for(int k=0;k<n;k++) {
        int slot=i->arg_slots[k];
        rv_abi_require(slot>=0 && slot<n && !(seen&(1u<<slot)));
        seen|=1u<<slot;
        key.order[k]=slot+8*rv_checked(dest->locals[slot]);
        hash=hash*33u+(unsigned)key.order[k];
    }
    Recipe *item=cache+(hash%64);
    if(!item->out[1] || item->count!=n || memcmp(key.scalars,item->scalars,sizeof key.scalars) ||
       memcmp(key.order,item->order,sizeof key.order)) {
        int length=om_frame_plan(1,key.scalars,key.order,n,key.out);
        int keep=e->rx?0:(h-n<4?h-n:4);
        rv_abi_require(length==5+keep+3*n && key.out[0]==h-n && key.out[1]==A0 &&
            key.out[2]==12*key.scalars[2] && key.out[3]==key.scalars[1] && key.out[4]==keep);
        for(int k=0;k<keep;k++) rv_abi_require(key.out[5+k]==VREG+k);
        for(int k=0;k<n;k++) {
            const int *r=key.out+5+keep+3*k;
            rv_abi_require(r[0]==h-n+k && r[1]==A0+i->arg_slots[k] &&
                r[2]==(key.order[k]>=8 ? 20+i->arg_slots[k] : 0));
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
        RvArgRegisters in=rv_arg_registers(target,i->arg_slots[k]);
        rv_abi_require(r[1]==in.value && r[2]==in.tag && (!r[2] || e->layout->shadow));
    }
    for(int k=0;k<kept;k++) rv_sd(e,p[5+k],e->operands+k);
    for(int k=0;k<n;k++) {
        const int *r=p+5+kept+3*k;
        rv_emit_argument(e,r[0],(RvArgRegisters){r[1],r[2]});
        if(p[3]) rv_set(e,r[0],0);
    }
    rv_guard(e,RV_DIFFERENT,DEPTH,0,RV_LIMIT);
    rv_j(e,RA,target->start); e->resume=e->pc;
    for(int k=0;k<kept;k++) rv_ld(e,p[5+k],e->operands+k);
    rv_set(e,p[0],p[1]);
    if(p[2]) rv_sd(e,p[2],flag+p[0]);
}
