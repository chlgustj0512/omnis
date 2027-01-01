/* 12 register-pair choices, then 3 signed and 4 unsigned policies per width.
   The flag slot is relative to a live stack frame and is never cached. */
int om_width_plan(const char *op,int width,int uns,int mode,unsigned short *out);
static const unsigned char rv_width_hashes[][32]={
#include "width_signatures.inc"
};
_Static_assert(sizeof(rv_width_hashes)/32==12+64*7,"missing width rule");

typedef struct { int length,key; unsigned short fields[84]; } RvWidthRule;
struct RvWidths { RvWidthRule rows[64]; };
static void rv_width_emit(RvEmit *e,int k,const char *op,int width,int uns,int mode) {
#ifdef OMNIS_SOURCE_COMPILER
    struct RvWidths *rules=e->recipes->widths;
#else
    static struct RvWidths legacy;
    struct RvWidths *rules=&legacy;
#endif
    int key;
    if(uns<0 || uns>1 || mode<0 || (op ? mode>1 : (mode>2+uns || width<1 || width>64)))
        om_fail("E_RV_WIDTH_PLAN","고정 폭 계산의 설정을 확인하세요.");
    if(op) {
        int id=equal(op,"+")?0:equal(op,"-")?1:equal(op,"*")?2:-1;
        if(id<0) om_fail("E_RV_WIDTH_PLAN","지원하지 않는 고정 폭 계산입니다.");
        key=id*4+2*uns+mode;
    } else key=12+(width-1)*7+uns*3+mode;
    RvWidthRule *plan=rules->rows+(key%64);
    if(!plan->length || plan->key!=key) {
        RvWidthRule fresh={.key=key};
        fresh.length=om_width_plan(op,width,uns,mode,fresh.fields);
        unsigned char bytes[168];
        for(int j=0;j<fresh.length;j++) rv_put(bytes+2*j,fresh.fields[j],2);
        char hash[65];
        revision_hex((const char *)bytes,(size_t)(2*fresh.length),hash);
        static const char hex[]="0123456789abcdef";
        for(int i=0;i<32;i++) {
            unsigned b=rv_width_hashes[key][i];
            if(hash[2*i]!=hex[b>>4] || hash[2*i+1]!=hex[b&15])
                om_fail("E_RV_WIDTH_PLAN","고정 폭 연산이 검증한 명령과 다릅니다.");
        }
        *plan=fresh;
    }
    for(int j=0;j<plan->length;j+=6) {
        const unsigned short *p=plan->fields+j;
        if(p[0]==51) rv_r(e,p[2],p[5],p[1],p[3],p[4]);
        else if(p[0]==19) rv_i(e,19,p[1],p[2],p[3],p[5]<2048?p[5]:p[5]-4096);
        else if(p[0]==35) rv_sd(e,p[4],e->layout->shadow+e->operands+k);
        else if(p[0]==99 && j+12==plan->length && p[2]==0 && p[5]==8 && p[6]==19) {
            RV_OVER(RV_SAME,p[3],p[4],rv_i(e,19,p[7],p[8],p[9],p[11]));
            j+=6;
        } else om_fail("E_RV_WIDTH_PLAN","잘못된 고정 폭 명령입니다.");
    }
}

static void rv_pair(RvEmit *e,char op,int uns,int low_only) {
    const char *name=op=='+'?"+":op=='-'?"-":op=='*'?"*":"";
    rv_width_emit(e,0,name,0,uns,low_only);
}
