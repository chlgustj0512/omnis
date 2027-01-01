/* A recipe has one bounds check bit, then at most two OP-IMM instructions.
   Check the full recipe before emitting anything. Cache only normalized
   integers. No links into the interpreter's allocation arena survive. */
enum RvConvert { CV_BITS,CV_FIELD,CV_WIDEN,CV_NEGATE,CV_EXTEND,CV_WRAP,CV_COUNT };
int om_conversion_plan(const char *name,int width,int sign,int *out);

static void rv_conversion_require(int good) {
    if(!good) om_fail("E_RV_CONVERSION","정수 변환의 범위 또는 명령이 전달 규약과 다릅니다.");
}
static void rv_conversion_verify(enum RvConvert kind,int width,int sign,const int *p,int n) {
    /* Check legal register destinations, original operand and numeric semantics
       independently of the Omnis rule. No other opcodes can reach rv_i. */
    if(kind==CV_WIDEN) {
        rv_conversion_require(n==1 && p[0]==(!sign && width==64));
        return;
    }
    rv_conversion_require(!p[0]);
    if(kind==CV_BITS || kind==CV_FIELD) {
        int r=kind==CV_BITS?T2:T0;
        if(width==64) { rv_conversion_require(n==1); return; }
        rv_conversion_require(n==9 && p[1]==r && p[2]==1 && p[3]==r &&
            p[4]+width==64 && p[5]==r && p[6]==5 && p[7]==r &&
            (p[8]&63)==p[4] && (p[8]>>6)==16*sign);
        return;
    }
    if(kind==CV_NEGATE) {
        rv_conversion_require(n==9 && p[1]==T1 && !p[2] && p[3]==T0 && !p[4] &&
            p[5]==T0 && !p[6] && !p[7] && !p[8]);
        return;
    }
    rv_conversion_require(n>=5 && p[1]==T2 && !p[2] && p[3]==T0 && !p[4]);
    if(kind==CV_WRAP) rv_conversion_require(n==5);
    else rv_conversion_require(kind==CV_EXTEND && n==9 && p[5]==A0 &&
        (sign ? (p[6]==5 && p[7]==T0 && p[8]==1087) : (!p[6] && !p[7] && !p[8])));
}
typedef struct { int n,p[9]; } RvConversionRule;
struct RvConversions { RvConversionRule rows[CV_COUNT][64][2]; };
static void rv_conversion(RvEmit *e,enum RvConvert kind,int width,int sign) {
    static const char *const names[CV_COUNT]={"bits","field","widen","negate","extend","wrap"};
#ifdef OMNIS_SOURCE_COMPILER
    struct RvConversions *rules=e->recipes->conversions;
#else
    static struct RvConversions legacy;
    struct RvConversions *rules=&legacy;
#endif
    rv_conversion_require((unsigned)kind<CV_COUNT && width>=1 && width<=64 && (unsigned)sign<=1);
    RvConversionRule *row=&rules->rows[kind][width-1][sign];
    if(!row->n) {
        RvConversionRule fresh={0};
        fresh.n=om_conversion_plan(names[kind],width,sign,fresh.p);
        rv_conversion_verify(kind,width,sign,fresh.p,fresh.n);
        *row=fresh;
    }
    if(row->p[0]) rv_guard(e,RV_AT_LEAST,T0,0,RV_RANGE);
    for(int j=1;j<row->n;j+=4) {
        const int *q=row->p+j;
        rv_i(e,0x13,q[0],q[1],q[2],q[3]);
    }
}
