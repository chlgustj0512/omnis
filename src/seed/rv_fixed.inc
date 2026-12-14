/* The board lowers an exact intermediate to a high and low register
   pair. The checked flag is separate: every 64-bit pattern remains data. */
static int rv_unsigned(Type t) { return fixed(t)&&fixed_bits[t]>0; }
static int rv_checked(Type t) {
    return types[t].family==F_RESULT&&types[t].second==TY_TEXT&&
           (machine_scalar(types[t].first)||types[t].first==TY_INTEGER);
}
static void rv_high(RvEmit *e,int d,int a,int uns) {
    if(uns) rv_addi(e,d,0,0);
    else rv_i(e,0x13,d,5,a,0x400+63);
}
/* T0 and T1 are the inputs, T2 the low word and A0 the high word. */
static void rv_pair(RvEmit *e,char op,int uns,int low_only) {
    if(op=='*') {
        if(!low_only) rv_r(e,uns?3:1,1,A0,T0,T1); /* mulhu / mulh */
        rv_r(e,0,1,T2,T0,T1); return;
    }
    int sub=op=='-';
    rv_r(e,0,sub?32:0,T2,T0,T1);
    if(!low_only) {
        rv_r(e,3,0,12,sub?T0:T2,sub?T1:T0); /* borrow / carry */
        if(uns) rv_r(e,0,sub?32:0,A0,0,12);
        else {
            rv_high(e,A0,T0,0); rv_high(e,A1,T1,0);
            rv_r(e,0,sub?32:0,A0,A0,A1); rv_r(e,0,sub?32:0,A0,A0,12);
        }
    }
}
static void rv_narrow(RvEmit *e,CoreInst *i,int k,int binary) {
    const char *op=i->primitive;
    int checked=fixed_result(i->type);
    Type dst=checked?types[i->type].first:i->type;
    if(equal(op,"of")||(!binary&&equal(op,"+"))) return;
    rv_get(e,T0,k);
    if(equal(op,"widen")) {
        if(fixed_bits[i->a]==64) rv_guard(e,5,T0,0,RV_RANGE);
        return;
    }
    int low_only=!strncmp(op,"wrap",4),unsigned_product=0;
    if(binary) {
        char calc=*fixed_operator(op); int uns=rv_unsigned(i->a);
        rv_get(e,T1,k+1); rv_pair(e,calc,uns,low_only);
        unsigned_product=uns&&calc=='*';
    } else if(equal(op,"-")) {
        rv_addi(e,T1,T0,0); rv_addi(e,T0,0,0);
        rv_pair(e,'-',rv_unsigned(i->a),0);
    } else {
        rv_addi(e,T2,T0,0);
        if(!low_only) rv_high(e,A0,T0,rv_unsigned(i->a));
    }
    int width=abs(fixed_bits[dst]),uns=rv_unsigned(dst);
    if(width<64) {
        rv_i(e,0x13,T0,1,T2,64-width);
        rv_i(e,0x13,T0,5,T0,(uns?0:0x400)+64-width);
    } else rv_addi(e,T0,T2,0);
    if(!low_only) {
        /* Compare the pair with the extended truncated low bits. */
        rv_high(e,A1,T0,uns);
        rv_r(e,4,0,A1,A0,A1); rv_r(e,4,0,12,T2,T0);
        rv_r(e,6,0,12,A1,12);
        if(checked) {
            rv_r(e,3,0,12,0,12);
            rv_sd(e,12,e->layout->shadow+e->operands+k);
        } else {
            /* For unsigned MULHU a high sign bit still means positive. */
            rv_high(e,13,A0,unsigned_product);
            if(!uns&&width==1) rv_addi(e,14,0,0);
            else {
                rv_addi(e,14,0,-1);
                rv_i(e,0x13,14,5,14,64-width+!uns);
            }
            if(uns) { rv_i(e,0x13,13,4,13,-1); rv_r(e,7,0,14,14,13); }
            else rv_r(e,4,0,14,14,13);
            rv_if(e,0,12,0,8); rv_addi(e,T0,14,0);
        }
    }
    rv_set(e,k,T0);
}
static void rv_epilogue(RvEmit *e) {
    rv_ld(e,RA,0); rv_addi(e,SP,SP,e->layout->frame);
    rv_addi(e,DEPTH,DEPTH,1); rv_i(e,0x67,0,0,RA,0);
}
static int rv_u64_literal(CoreFunction *f,int pc) {
    ++pc;
    if(pc<f->count&&f->code[pc].op==IR_UNARY&&equal(f->code[pc].primitive,"+")) ++pc;
    return pc<f->count&&f->code[pc].op==IR_UNARY&&equal(f->code[pc].primitive,"of")&&
           fixed(f->code[pc].type)&&fixed_bits[f->code[pc].type]==64;
}
