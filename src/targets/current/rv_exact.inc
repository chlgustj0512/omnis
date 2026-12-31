/* OM-RV1 exact profile. These helpers EMIT RV64IM instructions. No host
   arithmetic service is called by the image. X3/X4 track the active bank,
   X8 the radix, X18/X19 the Omnis limits. X27 always returns to the source
   operation (including errors). Leaf helpers preserve X20..X27.
   Blocks are [sign, numerator length, little-endian limbs, denominator
   length, limbs]. Limbs are base 10^9, stored in aligned 64-bit cells.
   Only published blocks are immutable. Scratch and GC run between calls. */
enum {
    RX_RADIX=1000000000, RX_DIGITS=456, RX_SPACE=3680,
    RX_P=RV_RAM, RX_Q=RX_P+RX_SPACE, RX_N=RX_Q+RX_SPACE, RX_D=RX_N+RX_SPACE,
    RX_G=RX_D+RX_SPACE, RX_H=RX_G+RX_SPACE, RX_R=RX_H+RX_SPACE,
    RX_K=RX_R+RX_SPACE, RX_W=RX_K+RX_SPACE,
    RX_BANK=32768, RX_LOW=RV_RAM+49152, RX_HIGH=RX_LOW+RX_BANK, RX_STACK=RX_HIGH+RX_BANK,
    RX_CONSTANTS=RX_W+RX_SPACE, RX_POOL=(RX_LOW-RX_CONSTANTS)/40,
    RX_HP=3,RX_END=4,RX_BASE=8,RX_LINK=27
};
_Static_assert(RX_W+RX_SPACE<=RX_LOW && RX_STACK<RV_RAM+RV_RAM_SIZE,"numeric RAM layout");
_Static_assert((RX_DIGITS+4)*8<=RX_SPACE,"one extra digit and guards");
static void rx_store(RvEmit *e,int reg,int base,unsigned off) {
    core_require(off<2048 && !(off&7));
    rv_fields(e,FORM_S,0,0,3,base,reg,(int)off);
}
/* Forward labels are resolved by the existing two passes. No label is
   inferred from a line number, generated program or host function address. */
/* One list gives each emitted label its key and its diagnostic spelling. */
#define RX_LABEL_LIST(L) \
    L(copy) L(copyLoop) L(copyDone) L(cmp) L(cmpLoop) L(cmpUnequal) \
    L(cmpEqual) L(trim) L(trimLoop) L(trimDone) L(trimOk) L(add) \
    L(sub) L(addStart) L(addSize) L(addLoop) L(addRight) L(addCarry) \
    L(addBorrow) L(addWrite) L(addEnd) L(mul) L(mulSize) L(mulClear) \
    L(mulOuter) L(mulInner) L(mulZero) L(divmod) L(divStart) L(divSmallLoop) \
    L(divMany) L(divPrefix) L(divNext) L(divShift) L(divSearch) L(divTrial) \
    L(divCompare) L(divLow) L(divHigh) L(divFound) L(divSubtract) L(divStore) \
    L(divWrite) L(save) L(toLow) L(gcStart) L(gcRoot) L(gcCopy) \
    L(gcUpdate) L(gcNext) L(gcEnd) L(pack) L(success) L(limit) \
    L(zeroDivide) L(badPower) L(normalize) L(nonzero) L(gcdInit) L(gcd) \
    L(reduce) L(negate) L(remainder) L(divide) L(multiply) L(compare) \
    L(difference) L(sum) L(sameSigns) L(cross) L(aligned) L(combine) \
    L(different) L(rightLarger) L(power) L(exponent) L(invert) L(powerSign) \
    L(powerCompute) L(raise) L(powerLoop) L(powerShift) L(powerDone) \
    L(smallGcd) L(intNeg) L(intRem) L(intMul) L(intCmp) L(intSame) \
    L(intDiff) L(intSum) L(intOpposite) L(intReverse) L(intPow) \
    L(intExponent) L(intRaise) L(intFinish) L(intPublish) \
    L(trimSize) L(overflow) L(noProduct) L(common) L(rescale) L(cancel) L(reducePair)
#define RX_ENUM(name) RX_##name,
enum { RX_LABEL_LIST(RX_ENUM) RX_LABELS };
#undef RX_ENUM
/* Only the optional compact images use this graph. Record edges from the
   actual emitter, including exceptional exits, both conditional arms and
   call continuations. Blocks keep their order. No source line, sample
   run or approximate range analysis decides which instructions survive. */
struct RxLink {
    unsigned char edge[RX_LABELS][(RX_LABELS+7)/8],keep[RX_LABELS];
    int scan,block,fall,full,optimize,integer_sites;
};
static void rx_edge(RxLink *p,int to) {
    p->edge[p->block][to/8]|=(unsigned char)(1u<<(to%8));
}
static void rx_visit(RvEmit *e,int label);
static void rx_bind(RvEmit *e,int label) {
    RxLink *p=e->link;
    if(p&&p->scan) {
        rx_visit(e,label);
        if(p->fall) rx_edge(p,label);
        p->block=label; p->fall=1;
    } else if(p) e->omit=!p->keep[label];
    if(e->code) core_require(e->rx[label]==e->pc);
}
static void rx_jump(RvEmit *e,int rd,int label,int conditional) {
    RxLink *p=e->link;
    if(p&&p->scan) {
        rx_edge(p,label);
        p->fall=rd!=0||conditional;
    } else if(p&&!e->omit) core_require(p->keep[label]);
    rv_j(e,rd,e->rx[label]);
}
#define QLABEL(n) rx_bind(e,RX_##n)
#define QJ(n) rx_jump(e,0,RX_##n,0)
#define QCALL(n) rx_jump(e,RA,RX_##n,0)
#define QRET(r) do { if(e->link&&e->link->scan) e->link->fall=0; rv_i(e,0x67,0,0,r,0); } while(0)
#define QEQ(x,y,n) do { RV_OVER(RV_DIFFERENT,x,y,rx_jump(e,0,RX_##n,1)); } while(0)
#define QNE(x,y,n) do { RV_OVER(RV_SAME,x,y,rx_jump(e,0,RX_##n,1)); } while(0)
#define QNEG(x,n) do { RV_OVER(RV_AT_LEAST,x,0,rx_jump(e,0,RX_##n,1)); } while(0)
#define QLI(d,v) rv_li(e,d,v)
#define QI(d,x,c) rv_addi(e,d,x,c)
#define QM(d,x) QI(d,x,0)
#define QLD(d,x,c) rv_i(e,3,d,3,x,c)
#define QSD(v,x,c) rx_store(e,v,x,c)
#define QADD(d,x,y) rv_r(e,0,0,d,x,y)
#define QSUB(d,x,y) rv_r(e,0,32,d,x,y)
#define QLT(d,x,y) rv_r(e,3,0,d,x,y)
#define QMUL(d,x,y) rv_r(e,0,1,d,x,y)
#define QDIV(d,x,y) rv_r(e,5,1,d,x,y)
#define QREM(d,x,y) rv_r(e,7,1,d,x,y)
#define QSHL(d,x,b) rv_i(e,0x13,d,1,x,b)
#define QSHR(d,x,b) rv_i(e,0x13,d,5,x,b)
#define QPTR(d,x) do { QLD(d,x,0); QI(d,d,1); QSHL(d,d,3); QADD(d,d,x); } while(0)
#define QONE(d) do { QI(T0,0,1); QSD(T0,d,0); QSD(T0,d,8); } while(0)
#define QCOPY(dst,x) do { QLI(A0,dst); QM(A1,x); QCALL(copy); } while(0)
#define QPRODUCT(dst,x,y,onLimit) do { QLI(A0,dst); QM(A1,x); QM(12,y); QCALL(mul); QEQ(A0,0,onLimit); } while(0)
#define QPROD(dst,x,y) QPRODUCT(dst,x,y,limit)

/* a0 = destination, a1/a2 = nonnegative magnitudes. A magnitude is an
   aligned length followed by that many digits. Zero has length zero. */
static void rx_magnitudes(RvEmit *e) {
    QLABEL(copy);
    QLD(T0,A1,0); QSHL(T0,T0,3);
    QLABEL(copyLoop);
    QADD(T1,A1,T0); QLD(T1,T1,0); QADD(T2,A0,T0); QSD(T1,T2,0);
    QI(T0,T0,-8); QNEG(T0,copyDone); QJ(copyLoop);
    QLABEL(copyDone); QRET(RA);

    QLABEL(cmp);
    QLD(T0,A1,0); QLD(T1,12,0);
    QNE(T0,T1,cmpUnequal); QSHL(T2,T0,3);
    QLABEL(cmpLoop); QEQ(T2,0,cmpEqual);
    QADD(T0,A1,T2); QLD(T0,T0,0); QADD(T1,12,T2); QLD(T1,T1,0);
    QI(T2,T2,-8); QEQ(T0,T1,cmpLoop);
    QLABEL(cmpUnequal); QLT(A0,T1,T0); QSHL(A0,A0,1); QI(A0,A0,-1); QRET(RA);
    QLABEL(cmpEqual); QM(A0,0); QRET(RA);

    /* A product can report magnitude overflow to its caller. Even a zero
       product returns a nonzero RAM address. Other operations still trap. */
    QLABEL(trim); QM(12,0);
    QLABEL(trimSize);
    QLD(T0,A0,0);
    QLABEL(trimLoop); QEQ(T0,0,trimDone);
    QSHL(T1,T0,3); QADD(T1,A0,T1); QLD(T1,T1,0);
    QNE(T1,0,trimDone); QI(T0,T0,-1); QJ(trimLoop);
    QLABEL(trimDone); QSD(T0,A0,0);
    QI(T1,T0,-RX_DIGITS); QNEG(T1,trimOk); QNE(T1,0,overflow);
    QSHL(T1,T0,3); QADD(T1,A0,T1); QLD(T1,T1,0);
    QI(T1,T1,-10); QNEG(T1,trimOk);
    QLABEL(overflow); QEQ(12,0,limit);
    QLABEL(noProduct); QM(A0,0);
    QLABEL(trimOk); QRET(RA);

    /* Add or subtract with a signed carry. Subtraction requires x >= y. */
    QLABEL(add); QI(17,0,1); QJ(addStart);
    QLABEL(sub); QI(17,0,-1);
    QLABEL(addStart);
    QLD(13,A1,0); QLD(14,12,0); QM(15,13); QLT(T0,13,14);
    QEQ(T0,0,addSize); QM(15,14);
    QLABEL(addSize);
    QM(16,0); QM(28,0);
    QLABEL(addLoop); QEQ(16,15,addEnd);
    QSHL(T2,16,3);
    QLT(T0,16,13); QEQ(T0,0,addRight);
    QADD(T0,T2,A1); QLD(T0,T0,8); QADD(28,28,T0);
    QLABEL(addRight); QLT(T0,16,14); QEQ(T0,0,addCarry);
    QADD(T0,T2,12); QLD(T0,T0,8); QMUL(T0,T0,17); QADD(28,28,T0);
    QLABEL(addCarry); QM(T0,28); QM(28,0);
    QNEG(T0,addBorrow); QLT(T1,T0,RX_BASE); QNE(T1,0,addWrite);
    QSUB(T0,T0,RX_BASE); QI(28,0,1); QJ(addWrite);
    QLABEL(addBorrow); QADD(T0,T0,RX_BASE); QI(28,0,-1);
    QLABEL(addWrite); QADD(T2,A0,T2); QSD(T0,T2,8);
    QI(16,16,1); QJ(addLoop);
    QLABEL(addEnd);
    QSHL(T2,15,3); QADD(T2,T2,A0); QSD(28,T2,8);
    QI(15,15,1); QSD(15,A0,0); QJ(trim);

    /* Each intermediate is below radix^2. The high limb of the product
       may be zero, so allow one extra limb until the final trim. */
    QLABEL(mul);
    QLD(13,A1,0); QLD(14,12,0); QEQ(13,0,mulZero); QEQ(14,0,mulZero);
    QADD(T0,13,14); QI(T1,T0,-RX_DIGITS-2); QNEG(T1,mulSize); QJ(noProduct);
    /* The first row reads only the right operand's width. Its carry
       overwrites the next cell, even when zero, before the next row
       can read it. The final carry likewise needs no prior clear. */
    QLABEL(mulSize); QSD(T0,A0,0); QSHL(T0,14,3);
    QLABEL(mulClear); QADD(T1,A0,T0); QSD(0,T1,0); QI(T0,T0,-8); QNE(T0,0,mulClear);
    QSHL(13,13,3); QSHL(14,14,3); QM(15,0);
    QLABEL(mulOuter);
    QADD(T0,A1,15); QLD(28,T0,8); QADD(29,A0,15); QM(16,0); QM(17,0);
    QLABEL(mulInner);
    QADD(T0,12,16); QLD(T0,T0,8); QMUL(T0,28,T0);
    QADD(T1,29,16); QLD(T2,T1,8); QADD(T0,T0,T2); QADD(T0,T0,17);
    QDIV(17,T0,RX_BASE); QREM(T0,T0,RX_BASE); QSD(T0,T1,8);
    QI(16,16,8); QNE(16,14,mulInner);
    QADD(T1,29,14); QSD(17,T1,8);
    QI(15,15,8); QNE(15,13,mulOuter);
    QI(12,0,1); QJ(trimSize);
    QLABEL(mulZero); QSD(0,A0,0); QRET(RA);
}


/* a0=quotient a1=dividend a2=divisor a3=remainder, all distinct.
   Fast path for a single limb. For multiple limbs find the largest trial
   digit with divisor * digit <= shifted remainder. The remainder has one
   extra guard cell. The low endpoint is feasible, high is exclusive. */
static void rx_division(RvEmit *e) {
    QLABEL(divmod);
    QLD(14,A1,0); QLD(15,12,0); QEQ(15,0,zeroDivide);
    QLT(T0,14,15); QEQ(T0,0,divStart);
    QSD(0,A0,0); QM(A0,13); QJ(copy);
    QLABEL(divStart);
    QSD(14,A0,0); QSHL(14,14,3); QI(T0,15,-1); QNE(T0,0,divMany);
    QLD(15,12,8); QM(17,0);
    QLABEL(divSmallLoop);
    QADD(T0,A1,14); QLD(T0,T0,0); QMUL(17,17,RX_BASE); QADD(T0,T0,17);
    QDIV(T1,T0,15); QREM(17,T0,15); QADD(T0,A0,14); QSD(T1,T0,0);
    QI(14,14,-8); QNE(14,0,divSmallLoop);
    QLT(T0,0,17); QSD(T0,13,0); QSD(17,13,8); QJ(trim);

    /* As in the host division, start with the top (divisor length - 1)
       limbs. They cannot reach the divisor. X14 now indexes only possible
       quotient digits. Zero the one high cell read by the first shift. */
    QLABEL(divMany); QLI(16,RX_W); QSHL(15,15,3); QI(31,15,-8);
    QSUB(14,14,31); QSHR(T0,14,3); QSD(T0,A0,0);
    QADD(T2,A1,14); QADD(T0,13,15); QSD(0,T0,0);
    QLABEL(divPrefix);
    QADD(T0,T2,31); QLD(T1,T0,0); QADD(T0,13,31); QSD(T1,T0,0);
    QI(31,31,-8); QNE(31,0,divPrefix);
    QLABEL(divNext);
    QM(31,15);
    QLABEL(divShift);
    QADD(T0,13,31); QLD(T1,T0,0); QSD(T1,T0,8);
    QI(31,31,-8); QNE(31,0,divShift);
    QADD(T0,A1,14); QLD(T0,T0,0); QSD(T0,13,8);
    QM(28,0); QM(29,RX_BASE);
    /* If the high two digits are both zero the dividend is smaller. */
    QADD(T0,13,15); QLD(T1,T0,8); QNE(T1,0,divSearch);
    QLD(T1,T0,0); QEQ(T1,0,divWrite);
    QLABEL(divSearch);
    QI(T0,28,1); QEQ(T0,29,divFound);
    QADD(30,28,29); QSHR(30,30,1);
    QM(31,0); QM(17,0);
    QLABEL(divTrial);
    QADD(T0,12,31); QLD(T0,T0,8); QMUL(T0,T0,30); QADD(T0,T0,17);
    QDIV(17,T0,RX_BASE); QREM(T0,T0,RX_BASE); QADD(T1,16,31); QSD(T0,T1,8);
    QI(31,31,8); QNE(31,15,divTrial);
    QADD(T1,16,15); QSD(17,T1,8);
    QLABEL(divCompare);
    QADD(T0,16,31); QLD(T0,T0,8); QADD(T1,13,31); QLD(T1,T1,8);
    QLT(T2,T1,T0); QNE(T2,0,divHigh); QNE(T0,T1,divLow);
    QI(31,31,-8); QNEG(31,divLow); QJ(divCompare);
    QLABEL(divLow); QM(28,30); QJ(divSearch);
    QLABEL(divHigh); QM(29,30); QJ(divSearch);
    QLABEL(divFound);
    QM(31,0); QM(17,0);
    QLABEL(divSubtract);
    QADD(T0,12,31); QLD(T0,T0,8); QMUL(T0,T0,28); QADD(T0,T0,17);
    QDIV(17,T0,RX_BASE); QREM(T0,T0,RX_BASE);
    QADD(T1,13,31); QLD(T2,T1,8); QLT(9,T2,T0); QSUB(T2,T2,T0);
    QEQ(9,0,divStore); QI(17,17,1); QADD(T2,T2,RX_BASE);
    QLABEL(divStore); QSD(T2,T1,8); QI(31,31,8); QNE(31,15,divSubtract);
    QADD(T1,13,15); QSD(0,T1,8);
    QLABEL(divWrite); QADD(T0,A0,14); QSD(28,T0,0);
    QI(14,14,-8); QNE(14,0,divNext);
    QSHR(T0,15,3); QSD(T0,13,0);
    /* trim both without another call stack */
    QM(9,RA); QCALL(trim); QM(A0,13); QM(RA,9); QJ(trim);
}


/* Publish N/D once it is reduced. Only exact-profile code reaches this
   allocator. At every safepoint live references are on the stack. Other
   stack words are zeros, truth values, capped iteration counts or return
   addresses, all strictly below RX_LOW. No interior pointers are roots.
   A forwarded sign contains the new positive address instead of -1/0/1. */
static void rx_storage(RvEmit *e) {
    QLABEL(save);
    QLI(20,RX_N); QLI(21,RX_D);
    QLD(T0,20,0); QLD(T1,21,0); QADD(22,T0,T1); QI(22,22,3); QSHL(22,22,3);
    QADD(T0,RX_HP,22); QLT(T1,RX_END,T0); QEQ(T1,0,pack);
    QM(25,RX_END); QLI(T0,RX_HIGH); QNE(RX_END,T0,toLow);
    QLI(T1,RX_STACK); QM(RX_END,T1); QJ(gcStart);
    QLABEL(toLow); QM(RX_END,T0);
    QLABEL(gcStart);
    QLI(T0,RX_BANK); QSUB(26,25,T0); QSUB(RX_HP,RX_END,T0);
    QM(14,SP); QLI(15,RV_RAM+RV_RAM_SIZE);
    QLABEL(gcRoot); QEQ(14,15,gcEnd);
    QLD(16,14,0); QLT(T0,16,26); QNE(T0,0,gcNext);
    QLT(T0,16,25); QEQ(T0,0,gcNext);
    QLD(17,16,0); QI(T0,17,1); rv_i(e,0x13,T0,3,T0,3); QEQ(T0,0,gcUpdate);
    QI(28,16,8); QPTR(29,28); QPTR(30,29); QSUB(30,30,16);
    QADD(T0,RX_HP,30); QLT(T1,RX_END,T0); QNE(T1,0,limit);
    QM(17,RX_HP); QM(31,0);
    QLABEL(gcCopy); QADD(T0,16,31); QLD(T0,T0,0); QSD(T0,RX_HP,0);
    QI(RX_HP,RX_HP,8); QI(31,31,8); QNE(31,30,gcCopy);
    QSD(17,16,0);
    QLABEL(gcUpdate); QSD(17,14,0);
    QLABEL(gcNext); QI(14,14,8); QJ(gcRoot);
    QLABEL(gcEnd); QADD(T0,RX_HP,22); QLT(T1,RX_END,T0); QNE(T1,0,limit);

    QLABEL(pack); QSD(24,RX_HP,0);
    QI(A0,RX_HP,8); QM(A1,20); QCALL(copy);
    QPTR(A0,20); QSUB(A0,A0,20); QADD(A0,A0,RX_HP); QI(A0,A0,8);
    QM(A1,21); QCALL(copy);
    QM(A0,RX_HP); QADD(RX_HP,RX_HP,22);
    QLABEL(success); QM(A1,0); QRET(RX_LINK);
    QLABEL(limit); QI(A1,0,RV_LIMIT); QRET(RX_LINK);
    QLABEL(zeroDivide); QI(A1,0,RV_ZERO_DIVIDE); QRET(RX_LINK);
    QLABEL(badPower); QI(A1,0,RV_POWER_DOMAIN); QRET(RX_LINK);

    /* A zero always has denominator 1. Use Euclid's algorithm on copies.
       G,H,R rotate by pointer, so the result never aliases a divisor. */
    QLABEL(normalize);
    QLI(20,RX_N); QLI(21,RX_D); QLD(T0,20,0); QNE(T0,0,nonzero);
    QM(24,0); QONE(21); QJ(save);
    QLABEL(nonzero); QLD(T0,21,0); QEQ(T0,0,zeroDivide);
    QI(T0,T0,-1); QNE(T0,0,gcdInit); QLD(T0,21,8); QI(T0,T0,-1); QEQ(T0,0,save);
    /* Single-limb reduced results take the same sign path, but never
       allocate long division temporaries or a discarded quotient. */
    QLD(T0,20,0); QI(T0,T0,-1); QNE(T0,0,gcdInit);
    QLD(A0,20,8); QLD(A1,21,8); QM(T0,A0); QM(T1,A1);
    QLABEL(smallGcd);
    QREM(T2,T0,T1); QM(T0,T1); QM(T1,T2); QNE(T1,0,smallGcd);
    QDIV(A0,A0,T0); QDIV(A1,A1,T0); QSD(A0,20,8); QSD(A1,21,8); QJ(save);
    /* X20,X21 are inputs. Return their gcd in X20, spare in X22.
       X23 is the link. Both normalization and alignment use this loop. */
    QLABEL(common);
    QCOPY(RX_G,20); QCOPY(RX_H,21);
    QLI(20,RX_G); QLI(21,RX_H); QLI(22,RX_R);
    QLABEL(gcd);
    QLI(A0,RX_K); QM(A1,20); QM(12,21); QM(13,22); QCALL(divmod);
    QM(T0,20); QM(20,21); QM(21,22); QM(22,T0);
    QLD(T0,21,0); QNE(T0,0,gcd);
    QRET(23);
    QLABEL(gcdInit);
    rx_jump(e,23,RX_common,0);
    QLD(T0,20,0); QI(T0,T0,-1); QNE(T0,0,reduce);
    QLD(T0,20,8); QI(T0,T0,-1); QEQ(T0,0,save);
    QLABEL(reduce);
    for(int k=0;k<2;++k) {
        int v=k?RX_D:RX_N;
        QLI(A0,RX_K); QLI(A1,v); QM(12,20); QM(13,22); QCALL(divmod);
        QLI(23,RX_K); QCOPY(v,23);
    }
    QJ(save);
}


/* X20,X21 are left numerator/denominator addresses, X22,X23 right.
   X24 and X25 are their signs. Compare returns -1/0/1. */
static void rx_arithmetic(RvEmit *e) {
    QLABEL(negate);
    QSUB(24,0,24); QCOPY(RX_N,20); QCOPY(RX_D,21); QJ(save);
    QLABEL(remainder);
    QLI(A0,RX_K); QM(A1,20); QM(12,22); QLI(13,RX_N); QCALL(divmod);
    QLI(21,RX_D); QONE(21); QJ(normalize);
    QLABEL(divide); QEQ(25,0,zeroDivide);
    QM(T0,22); QM(22,23); QM(23,T0);
    QLABEL(multiply);
    QMUL(24,24,25);
    QPRODUCT(RX_N,20,22,cancel); QPRODUCT(RX_D,21,23,cancel); QJ(normalize);
    /* Both inputs are reduced. After cancelling opposite pairs no common
       factor remains. Consume D as a factor before writing the final D. */
    QLABEL(cancel);
    QM(25,22); QM(26,21); /* retain the second pair across the first call */
    QM(21,23); QLI(22,RX_P); QLI(23,RX_Q); QCALL(reducePair);
    QM(20,25); QM(21,26); QLI(22,RX_D); QLI(23,RX_K); QCALL(reducePair);
    QLI(20,RX_P); QLI(22,RX_D); QPROD(RX_N,20,22);
    QLI(21,RX_Q); QLI(23,RX_K); QPROD(RX_D,21,23); QJ(save);

    QLABEL(compare); QI(26,0,1); QEQ(24,25,sameSigns);
    rv_r(e,2,0,A0,25,24); QSHL(A0,A0,1); QI(A0,A0,-1); QJ(success);
    QLABEL(difference); QSUB(25,0,25);
    QLABEL(sum); QM(26,0);
    QLABEL(sameSigns);
    QM(A1,21); QM(12,23); QCALL(cmp);
    QNE(A0,0,cross);
    QCOPY(RX_P,20); QCOPY(RX_Q,22); QCOPY(RX_D,21);
    QJ(aligned);
    QLABEL(cross);
    QPRODUCT(RX_P,20,23,rescale); QPRODUCT(RX_Q,22,21,rescale); QNE(26,0,aligned);
    QPRODUCT(RX_D,21,23,rescale);
    QLABEL(aligned);
    QLI(A1,RX_P); QLI(12,RX_Q); QCALL(cmp); QEQ(26,0,combine);
    QMUL(A0,A0,24); QJ(success);
    QLABEL(combine);
    QM(T0,A0); QLI(A0,RX_N); QNE(24,25,different);
    QCALL(add); QJ(normalize);
    QLABEL(different);
    QNEG(T0,rightLarger); QCALL(sub); QJ(normalize);
    QLABEL(rightLarger);
    QM(T0,A1); QM(A1,12); QM(12,T0); QM(24,25);
    QCALL(sub); QJ(normalize);

    /* Reduce X20/X21 into separate destinations X22/X23. Use the first
       five dead cells of N for the arguments and return address. Common
       borrows G/H/R/K, so K may hold only the last pair's output. */
    QLABEL(reducePair);
    QLI(T0,RX_N);
    for(int k=0;k<4;k++) QSD(20+k,T0,8*k);
    QSD(RA,T0,32);
    rx_jump(e,23,RX_common,0);
    for(int k=0;k<2;k++) {
        QLI(T0,RX_N); QLD(A0,T0,16+8*k); QLD(A1,T0,8*k);
        QM(12,20); QM(13,22); QCALL(divmod);
    }
    QLI(T0,RX_N); QLD(RA,T0,32); QRET(RA);

    /* Keep live pointers above the five scratch cells of reducePair. */
    QLABEL(rescale);
    QLI(T0,RX_N); QSD(20,T0,40); QSD(22,T0,48); QSD(23,T0,56);
    QM(20,21); QM(21,23); QLI(22,RX_K); QLI(23,RX_D); QCALL(reducePair);
    QLI(T0,RX_N); QLD(20,T0,40); QLD(22,T0,48);
    QLI(21,RX_K); QLI(23,RX_D);
    QPROD(RX_P,20,23); QPROD(RX_Q,22,21); QNE(26,0,aligned);
    QLI(T0,RX_N); QLD(23,T0,56);
    QPROD(RX_D,21,23); QJ(aligned);

    /* A power of a reduced fraction is already reduced. Exponentiation by
       squaring works on both magnitudes and supports negative exponents. */
    QLABEL(power); QLD(T0,22,0); QNE(T0,0,exponent);
    QEQ(24,0,badPower); QLI(20,RX_N); QLI(21,RX_D);
    QONE(20); QONE(21); QI(24,0,1); QJ(save);
    QLABEL(exponent); QI(T0,T0,-1); QNE(T0,0,limit);
    QLD(26,22,8); QLI(T0,100000); QLT(T0,T0,26); QNE(T0,0,limit);
    QNEG(25,invert); QJ(powerSign);
    QLABEL(invert); QEQ(24,0,zeroDivide); QM(T0,20); QM(20,21); QM(21,T0);
    QLABEL(powerSign);
    QSHR(T0,26,1); QSHL(T0,T0,1); QNE(T0,26,powerCompute); QMUL(24,24,24);
    QLABEL(powerCompute);
    QLI(22,RX_N); QM(25,26); rx_jump(e,23,RX_raise,0);
    QM(20,21); QLI(22,RX_D); QM(25,26); rx_jump(e,23,RX_raise,0);
    QJ(save);
    QLABEL(raise);
    QONE(22); QCOPY(RX_Q,20); QLI(20,RX_Q);
    QLABEL(powerLoop);
    QSHR(T0,25,1); QSHL(T0,T0,1); QEQ(T0,25,powerShift);
    QPROD(RX_P,22,20); QM(A0,22); QLI(A1,RX_P); QCALL(copy);
    QLABEL(powerShift);
    QSHR(25,25,1); QEQ(25,0,powerDone);
    QPROD(RX_P,20,20); QM(A0,20); QLI(A1,RX_P); QCALL(copy); QJ(powerLoop);
    QLABEL(powerDone); QRET(23);
}


/* With proven integer inputs no denominator needs loading. Preserve all
   checked magnitude operations, saved representation and GC roots. */
static void rx_integers(RvEmit *e) {
    QLABEL(intNeg); QSUB(24,0,24); QCOPY(RX_N,20); QJ(intFinish);
    QLABEL(intRem);
    QLI(A0,RX_K); QM(A1,20); QM(12,22); QLI(13,RX_N); QCALL(divmod); QJ(intFinish);
    QLABEL(intMul); QMUL(24,24,25); QPROD(RX_N,20,22); QJ(intFinish);
    QLABEL(intCmp); QEQ(24,25,intSame);
    rv_r(e,2,0,A0,25,24); QSHL(A0,A0,1); QI(A0,A0,-1); QJ(success);
    QLABEL(intSame); QM(A1,20); QM(12,22); QCALL(cmp); QMUL(A0,A0,24); QJ(success);
    QLABEL(intDiff); QSUB(25,0,25);
    QLABEL(intSum); QM(A1,20); QM(12,22); QNE(24,25,intOpposite);
    QLI(A0,RX_N); QCALL(add); QJ(intFinish);
    QLABEL(intOpposite); QCALL(cmp); QNEG(A0,intReverse);
    QLI(A0,RX_N); QCALL(sub); QJ(intFinish);
    QLABEL(intReverse);
    QM(A1,22); QM(12,20); QM(24,25); QLI(A0,RX_N); QCALL(sub); QJ(intFinish);

    /* Only a statically nonnegative literal exponent yields integer type. */
    QLABEL(intPow); QLD(T0,22,0); QNE(T0,0,intExponent);
    QEQ(24,0,badPower); QLI(20,RX_N); QONE(20); QI(24,0,1); QJ(intFinish);
    QLABEL(intExponent); QI(T0,T0,-1); QNE(T0,0,limit);
    QLD(26,22,8); QLI(T0,100000); QLT(T0,T0,26); QNE(T0,0,limit);
    QSHR(T0,26,1); QSHL(T0,T0,1); QNE(T0,26,intRaise); QMUL(24,24,24);
    QLABEL(intRaise);
    QLI(22,RX_N); QM(25,26); rx_jump(e,23,RX_raise,0);

    /* Canonical zero, including cancellation, 0^positive and exact remainders. */
    QLABEL(intFinish);
    QLI(20,RX_N); QLD(T0,20,0); QNE(T0,0,intPublish); QM(24,0);
    QLABEL(intPublish); QLI(21,RX_D); QONE(21); QJ(save);
}

static void rx_blocks(RvEmit *e) {
    rx_magnitudes(e); rx_division(e); rx_storage(e); rx_arithmetic(e);
    if(e->link&&e->link->optimize) rx_integers(e);
}
#include "targets/blocks/blocks.inc"
static void rx_runtime(RvEmit *e) {
    if(!e->code) rx_plan(e);
    else rx_blocks(e);
    e->omit=0;
}
static int rx_type(Type t) {
    if(t==TY_INTEGER||t==TY_RATIONAL) return RV_EXACT;
    if(t==TY_BOOLEAN) return RV_BOOL;
    if(t==TY_LOGIC) return RV_TRUTH;
    om_fail("E_RV_TYPE","정확한 수 대상은 정수·분수·판정·논리를 지원합니다.");
}
/* Every numeric helper returns through this site so a diagnostic can be
   traced to its own expression, also for linked modules and recursion. */
static void rx_invoke(RvEmit *e,int label) {
    if(e->link) {
        if(e->code) core_require(e->link->keep[label]);
        else e->link->keep[label]=1;
    }
    rv_j(e,RX_LINK,e->rx[label]);
    RV_OVER(RV_SAME,A1,0,rv_fields(e,FORM_I,115,0,0,0,0,1));
}
static void rx_digits(RvEmit *e,unsigned address,const char *first,const char *end) {
    int len=(int)(end-first);
    core_require(len>0&&len<=4096);
    int n=first[0]=='0'?0:(len+8)/9;
    QLI(T0,address); QI(T1,0,n); QSD(T1,T0,0);
    for(int j=0;j<n;j++) {
        int count=len>9?9:len;
        const char *part=end-count;
        unsigned v=0;
        while(part<end) v=10*v+(unsigned)(*part++-'0');
        QLI(T1,v); QSD(T1,T0,8); QI(T0,T0,8);
        end-=count; len-=count;
    }
}
static void rx_constant(RvEmit *e,Number n,int slot) {
    const char *s=num_text(n); if(*s=='-') ++s;
    const char *slash=strchr(s,'/');
    rx_digits(e,RX_N,s,slash?slash:s+strlen(s));
    const char *den=slash?slash+1:"1";
    rx_digits(e,RX_D,den,den+strlen(den));
    QI(24,0,n.sign); rx_invoke(e,RX_save); rv_set(e,slot,A0);
}
static int rx_integer_site(RvEmit *e,int proven) {
    if(!proven||!e->link||!e->link->optimize) return 0;
    if(!e->code) ++e->link->integer_sites;
    return 1;
}
static void rx_operand(RvEmit *e,int slot,int num,int sign,int whole) {
    rv_get(e,T0,slot); QLD(sign,T0,0); QI(num,T0,8);
    if(!whole) QPTR(num+1,num);
}
static void rx_binary(RvEmit *e,CoreInst *i,int slot) {
    const char *s=i->primitive;
    int op=equal(s,"+")?RX_sum:equal(s,"-")?RX_difference:equal(s,"*")?RX_multiply:
           equal(s,"/")?RX_divide:equal(s,"%")?RX_remainder:equal(s,"^")?RX_power:RX_compare;
    int whole=rx_integer_site(e,i->a==TY_INTEGER&&i->b==TY_INTEGER&&op!=RX_divide&&
                              (op!=RX_power||i->type==TY_INTEGER));
    int entry=op;
    if(whole) {
        switch(op) {
            case RX_sum:entry=RX_intSum; break;
            case RX_difference:entry=RX_intDiff; break;
            case RX_multiply:entry=RX_intMul; break;
            case RX_remainder:entry=RX_intRem; break;
            case RX_power:entry=RX_intPow; break;
            case RX_compare:entry=RX_intCmp; break;
            default:core_require(0);
        }
    }
    rx_operand(e,slot,20,24,whole); rx_operand(e,slot+1,22,25,whole);
    rv_set(e,slot,0); rv_set(e,slot+1,0);
    rx_invoke(e,entry);
    if(op==RX_compare) {
        if(equal(s,"=")) rv_i(e,0x13,A0,3,A0,1);
        else if(equal(s,"!=")) QLT(A0,0,A0);
        else if(equal(s,"<")||equal(s,"<=")||equal(s,">")||equal(s,">=")) {
            int swap=equal(s,">")||equal(s,"<=");
            rv_r(e,2,0,A0,swap?0:A0,swap?A0:0);
            if(s[1]) rv_i(e,0x13,A0,4,A0,1);
        } else om_fail("E_RV_OP","지원되지 않는 수 연산입니다: %s",s);
    }
    rv_set(e,slot,A0);
}
/* Literal identities are local to this image. Unused scratch space holds
   immutable, common one-limb fractions, outside both copying banks.
   A full pool falls back to the normal packing path, without truncation. */
static void rx_pool(RvEmit *e) {
    int index[1024]={0};
    e->pool=om_alloc(sizeof(RxSmall)*RX_POOL);
    for(int k=0;k<e->program.functions;++k) {
        const CoreFunction *f=e->program.code+k;
        if(!f->source) continue;
        RvLayout *l=e->functions+k;
        l->constants=om_alloc((size_t)f->count*sizeof(int));
        for(int pc=0;pc<f->count;++pc) {
            CoreInst *i=f->code+pc;
            if(l->depth[pc]<0||i->op!=IR_CONST||!numeric(i->type)) continue;
            Number n=i->literal->number;
            if(!n.word||n.n>=RX_RADIX||n.d>=RX_RADIX) continue;
            unsigned h=(unsigned)(n.n*2654435761u+n.d*131u+(unsigned)n.sign)&1023;
            while(index[h]) {
                RxSmall a=e->pool[index[h]-1];
                if(a.sign==n.sign&&a.num==n.n&&a.den==n.d) break;
                h=(h+1)&1023;
            }
            if(!index[h]) {
                if(e->pool_count==RX_POOL) continue;
                e->pool[e->pool_count++]=(RxSmall){n.sign,(unsigned)n.n,(unsigned)n.d};
                index[h]=e->pool_count;
            }
            l->constants[pc]=RX_CONSTANTS+40*(index[h]-1);
        }
    }
}
static void rx_start(RvEmit *e) {
    QLI(RX_BASE,RX_RADIX); QLI(RX_HP,RX_LOW); QLI(RX_END,RX_HIGH);
    if(!e->pool_count) return;
    QLI(T0,RX_CONSTANTS); QI(T2,0,1);
    for(int j=0;j<e->pool_count;++j) {
        RxSmall a=e->pool[j];
        QI(T1,0,a.sign); QSD(T1,T0,0); QSD(a.num?T2:0,T0,8);
        if(a.num) { QLI(T1,a.num); QSD(T1,T0,16); }
        QSD(T2,T0,a.num?24:16);
        QLI(T1,a.den); QSD(T1,T0,a.num?32:24);
        QI(T0,T0,40);
    }
}
static void rx_frame(RvEmit *e,int frame) {
    QI(T0,SP,-frame); QLI(T1,RX_STACK);
    rv_guard(e,RV_AT_LEAST,T0,T1,RV_LIMIT);
    QM(T1,SP); QM(SP,T0);
    int loop=e->pc;
    QSD(0,T0,0); QI(T0,T0,8); RV_OVER(RV_SAME,T0,T1,rv_j(e,0,loop));
}
static void rx_count(RvEmit *e) {
    /* Every loop header consumes at least one tick. Counts beyond the
       initial budget may still exit via break. Never truncate to zero. */
    QLD(T1,T0,0); rv_guard(e,RV_AT_LEAST,T1,0,RV_DOMAIN);
    QLD(T1,T0,8); QLD(T2,T0,16); QLI(T0,1000001);
    RV_OVER(RV_DIFFERENT,T1,0,QM(T2,0); QI(T1,0,1));
    QI(T1,T1,-1); RvLocal large=rv_when(e,RV_DIFFERENT,T1,0);
    RV_OVER(RV_AT_LEAST,T2,T0,QM(T0,T2));
    rv_here(e,&large);
}

#undef QLABEL
#undef QJ
#undef QCALL
#undef QRET
#undef QEQ
#undef QNE
#undef QNEG
#undef QLI
#undef QI
#undef QM
#undef QLD
#undef QSD
#undef QADD
#undef QSUB
#undef QLT
#undef QMUL
#undef QDIV
#undef QREM
#undef QSHL
#undef QSHR
#undef QPTR
#undef QONE
#undef QCOPY
#undef QPROD
#undef QPRODUCT
