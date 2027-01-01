/* Each six-field record is [opcode,rd,function,a,b,extra]. For a guard
   function is an RvTest, and extra is its error tag. No PC offsets here. */
int om_arithmetic_plan(const char *op,int uns,int *out);
typedef struct { const char *op; int uns; const char *signature; } RvOperator;
static const RvOperator rv_operators[]={
#include "arithmetic_signatures.inc"
};

typedef struct { int length,fields[30]; } RvMathRule;
struct RvArithmetic { RvMathRule rows[sizeof(rv_operators)/sizeof(rv_operators[0])]; };
static void rv_arithmetic(RvEmit *e,const char *op,int uns) {
    enum { total=sizeof(rv_operators)/sizeof(rv_operators[0]) };
#ifdef OMNIS_SOURCE_COMPILER
    struct RvArithmetic *rules=e->recipes->arithmetic;
#else
    static struct RvArithmetic legacy;
    struct RvArithmetic *rules=&legacy;
#endif
    int k=0;
    while(k<total && !(rv_operators[k].uns==uns && equal(op,rv_operators[k].op))) ++k;
    if(k==total) om_fail("E_RV_OP","이 계산은 아직 기계어로 만들 수 없습니다: %s",op);
    RvMathRule *plan=rules->rows+k;
    if(!plan->length) {
        /* Only an exact match with the independently captured predecessor
           contract may reach either layout or final emission. */
        RvMathRule fresh={0};
        fresh.length=om_arithmetic_plan(rv_operators[k].op,uns,fresh.fields);
        unsigned char canonical[60];
        for(int j=0;j<fresh.length;++j) rv_put(canonical+j*2,(uint64_t)fresh.fields[j],2);
        char hash[65];
        revision_hex((const char *)canonical,(size_t)fresh.length*2,hash);
        if(!equal(hash,rv_operators[k].signature))
            om_fail("E_RV_PLAN","정수 연산이 검증한 규칙과 일치하지 않습니다: %s",op);
        *plan=fresh;
    }
    for(int j=0;j<plan->length;j+=6) {
        const int *p=plan->fields+j;
        if(p[0]==0x33) rv_r(e,p[2],p[5],p[1],p[3],p[4]);
        else if(p[0]==0x13) rv_i(e,0x13,p[1],p[2],p[3],p[5]);
        else if(p[0]==0x63) rv_guard(e,(enum RvTest)p[2],p[3],p[4],p[5]);
        else om_fail("E_RV_PLAN","허용되지 않은 정수 명령입니다.");
    }
}

static void rv_binary(RvEmit *e,CoreInst *i) {
    const char *s=i->primitive;
    if(equal(s,"and")||equal(s,"or")) {
        /* The decisive left operand has already short-circuited. */
        rv_addi(e,T2,T1,0);
        if(i->type==TY_LOGIC) {
            rv_addi(e,A0,0,2); rv_addi(e,A1,0,equal(s,"or"));
            RvLocal outer=rv_when(e,RV_DIFFERENT,T0,A0);
            RV_OVER(RV_SAME,T1,A1,rv_addi(e,T2,0,2));
            rv_here(e,&outer);
        }
        return;
    }
    if(equal(s,"%") && !(i->a==TY_INTEGER && i->b==TY_INTEGER && i->type==TY_INTEGER))
        om_fail("E_RV_OP","이 계산은 아직 기계어로 만들 수 없습니다: %s",s);
#ifdef OMNIS_SOURCE_COMPILER
    rv_arithmetic(e,s,fixed_unsigned_in(e->program.info,i->a));
#else
    /* The original arithmetic bootstrap predates per-program tables. */
    rv_arithmetic(e,s,fixed_unsigned(i->a));
#endif
    if(i->type==TY_LOGIC && (equal(s,"=")||equal(s,"!="))) {
        /* Preserve unknown as a third value, including unknown == unknown. */
        rv_addi(e,A0,0,2);
        RvLocal first=rv_when(e,RV_SAME,T0,A0);
        RvLocal second=rv_when(e,RV_DIFFERENT,T1,A0);
        rv_here(e,&first);
        rv_addi(e,T2,0,2);
        rv_here(e,&second);
    }
}
