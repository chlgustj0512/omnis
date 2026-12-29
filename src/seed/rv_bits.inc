/* RV64 register shifts use only the low six bits. Check the full count
   before issuing the shift, to avoid silently accepting 64 or -1. */
static void rv_bit_trim(RvEmit *e,int width,int sign) {
    if(width<64) {
        rv_i(e,0x13,T2,1,T2,64-width);
        rv_i(e,0x13,T2,5,T2,(sign?0x400:0)+64-width);
    }
}
static void rv_bitop(RvEmit *e,CoreInst *i,int k,int binary) {
    const char *op=i->primitive;
    Type t=bit_checked(op)?types[i->type].first:i->type;
    int width=bit_width(t);
    rv_get(e,T0,k);
    if(binary) rv_get(e,T1,k+1);
    if(bit_checked(op)) {
        int end=bit_width(i->a)-(equal(op,"slice")?width-1:0);
        rv_i(e,0x13,12,3,T1,end); /* SLTIU rejects negatives as large counts */
        rv_i(e,0x13,12,4,12,1); rv_sd(e,12,e->layout->shadow+e->operands+k);
        rv_addi(e,T2,0,0); rv_if(e,1,12,0,8);
        rv_r(e,equal(op,"shift_left")?1:5,0,T2,T0,T1);
        if(!equal(op,"shift_right")) rv_bit_trim(e,width,0);
    } else if(equal(op,"concat")) {
        rv_i(e,0x13,T0,1,T0,bit_width(i->b));
        rv_r(e,6,0,T2,T0,T1);
    } else if(equal(op,"bit_not")) {
        rv_i(e,0x13,T2,4,T0,-1); rv_bit_trim(e,width,0);
    } else if(equal(op,"reinterpret")) {
        rv_addi(e,T2,T0,0);
        if(width) rv_bit_trim(e,width,0);
        else if(fixed_signed(t)) rv_bit_trim(e,scalar_width(t),1);
    } else rv_r(e,equal(op,"bit_and")?7:equal(op,"bit_or")?6:4,0,T2,T0,T1);
    rv_set(e,k,T2);
}
