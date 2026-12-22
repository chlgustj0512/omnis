/* Read up to 64 consecutive payload bits. Both shifts are strictly
   smaller than 64, even for a full-width field crossing two words. */
static void vr_window(RvEmit *e,int slot,int pos,int bits,int sign,int reg) {
    int shift=pos%64,lane=pos/64;
    vr_get(e,reg,slot,lane);
    if(shift+bits<=64) vr_slice(e,reg,shift,bits,sign);
    else {
        vr_get(e,T2,slot,lane+1);
        rv_i(e,19,reg,5,reg,shift);
        rv_i(e,19,T2,1,T2,64-shift);
        rv_r(e,6,0,reg,reg,T2);
        vr_slice(e,reg,0,bits,sign);
    }
}
static void vr_extract(RvEmit *e,VrWord *w,int pos,int slot) {
    if(w->options) {
        vr_window(e,slot,pos,w->options,0,T1);
        rv_addi(e,T1,T1,1);
        vr_slice(e,T1,0,w->options,0);
        rv_sd(e,T1,e->layout->shadow+e->operands+slot);
    }
    /* Low to high: after moving a slice down its old low word is dead. */
    int bits=w->bits-w->options;
    for(int k=0;k<bits;k+=64) {
        int width=bits-k>64?64:bits-k;
        vr_window(e,slot,pos+w->options+k,width,fixed(w->leaf)&&fixed_bits[w->leaf]<0,T0);
        vr_set(e,slot,k/64,T0);
    }
}
static void vr_fragment(RvEmit *e,VrWord *w,int slot,int start,int count,int reg) {
    /* Intersect a field with one destination word. The first p bits
       represent presence. Under an absent tag every payload word is zero. */
    int p=w->options-start;
    if(p<0) p=0;
    if(p>count) p=count;
    if(count>p) {
        vr_window(e,slot,start+p-w->options,count-p,0,reg);
        if(w->options) {
            rv_ld(e,T2,e->layout->shadow+e->operands+slot);
            RV_OVER(RV_SAME,T2,0,rv_addi(e,reg,0,0));
        }
    }
    if(p) {
        rv_ld(e,T2,e->layout->shadow+e->operands+slot);
        rv_addi(e,T2,T2,-1);
        vr_slice(e,T2,start,p,0);
        if(count==p) rv_addi(e,reg,T2,0);
        else {
            rv_i(e,19,reg,1,reg,p);
            rv_r(e,6,0,reg,reg,T2);
        }
    }
}
static void vr_assemble(RvEmit *e,VrWord *words,Type t,int base,int count,const int *slots,int copy) {
    CoreRecord *r=core_records+t;
    VrWord *whole=words+t;
    /* High to low: the first argument can share the destination slot.
       Its bits only move upwards. Copy edits read an old word just once. */
    for(int lane=(whole->bits-1)/64;lane>=0;lane--) {
        int lo=lane*64,hi=lo+64,started=0;
        uint64_t keep=copy?UINT64_MAX:0;
        for(int j=0;j<count;j++) {
            int k=slots[j],pos=whole->offset[k];
            VrWord *w=words+r->fields[k];
            int first=pos>lo?pos:lo,last=pos+w->bits<hi?pos+w->bits:hi;
            if(first>=last) continue;
            vr_fragment(e,w,base+copy+j,first-pos,last-first,T1);
            if(first>lo) rv_i(e,19,T1,1,T1,first-lo);
            if(started) rv_r(e,6,0,T0,T0,T1);
            else rv_addi(e,T0,T1,0);
            started=1;
            keep&=~(vr_low(last-first)<<(first-lo));
        }
        if(copy && !started) continue;
        if(keep) {
            vr_get(e,T1,base,lane);
            rv_li(e,T2,keep);
            rv_r(e,7,0,T1,T1,T2);
            rv_r(e,6,0,T0,T0,T1);
        }
        vr_set(e,base,lane,started?T0:0);
    }
}
/* Fold known differences and unknown markers independently. A logic value
   can straddle a word boundary: bit 0 of an unknown mask suppresses bit 63
   of the next lower word. A known difference always settles the result.
   Leave T0 uncommitted while list lanes still need both operands. */
static void vr_compare_many(RvEmit *e,VrWord *w,int base,int same) {
    enum { DIFF=13, UNKNOWN=14, CARRY=15 };
    rv_addi(e,DIFF,0,0);
    rv_addi(e,UNKNOWN,0,0);
    rv_addi(e,CARRY,0,0);
    for(int lane=(w->bits-1)/64;lane>=0;lane--) {
        if(w->refs&(1u<<lane)) continue;
        int start=64*lane,bits=w->bits-start;
        if(bits>64) bits=64;
        vr_fragment(e,w,base,start,bits,T0);
        vr_fragment(e,w,base+1,start,bits,T1);
        rv_r(e,4,0,A0,T0,T1);
        if(w->unknown && w->unknown[lane]) {
            rv_r(e,6,0,T2,T0,T1);
            rv_li(e,T0,w->unknown[lane]);
            rv_r(e,7,0,T2,T2,T0);
            rv_r(e,6,0,UNKNOWN,UNKNOWN,T2);
            rv_i(e,19,T0,5,T2,1);
            rv_r(e,6,0,CARRY,CARRY,T0);
            rv_r(e,6,0,CARRY,CARRY,T2);
        }
        rv_i(e,19,CARRY,4,CARRY,-1);
        rv_r(e,7,0,A0,A0,CARRY);
        rv_r(e,6,0,DIFF,DIFF,A0);
        if(w->unknown && (w->unknown[lane]&1)) rv_i(e,19,CARRY,1,T2,63);
        else rv_addi(e,CARRY,0,0);
    }
    if(same) rv_i(e,19,T0,3,DIFF,1);
    else rv_r(e,3,0,T0,0,DIFF);
    RV_OVER(RV_DIFFERENT,DIFF,0,
        RV_OVER(RV_SAME,UNKNOWN,0,rv_addi(e,T0,0,LOGIC_UNKNOWN)));
}
