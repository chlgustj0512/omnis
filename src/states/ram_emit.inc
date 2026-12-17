/* Original board format. The program initializes its own RAM strings.
   Newer emitters use the read-only data segment in rom_emit.inc. */
typedef struct StatePlan {
    const char *strings[ST_TEXT_BYTES/8];
    int offsets[ST_TEXT_BYTES/8],count,used;
} StatePlan;
static int state_string(StatePlan *p,const char *s,int add) {
    if(equal(s,"E_RANGE")) return 0;
    for(int i=0;i<p->count;i++) if(equal(p->strings[i],s)) return p->offsets[i];
    if(!add) om_fail("E_RV_STATE_RULE","등록되지 않은 글자 상수입니다.");
    size_t n=strlen(s);
    size_t need=8+((n+7)&~(size_t)7);
    if(need>(size_t)(ST_TEXT_BYTES-p->used))
        om_fail("E_RV_TEXT_LIMIT","보드의 글자 상수 저장 한도 1024바이트를 넘습니다.");
    int j=p->count++;
    p->strings[j]=s;
    p->offsets[j]=RV_RAM+p->used;
    p->used+=(int)need;
    return p->offsets[j];
}
static void state_init(RvEmit *e) {
    StatePlan *p=e->states;
    if(!p||!p->count) return;
    rv_li(e,T0,RV_RAM);
    for(int j=0;j<p->count;j++) {
        const unsigned char *s=(const unsigned char *)p->strings[j];
        int off=p->offsets[j]-RV_RAM,n=(int)strlen(p->strings[j]);
        rv_li(e,T1,(unsigned)n);
        rv_fields(e,FORM_S,0,0,3,T0,T1,off);
        for(int k=0;k<n;k+=8) {
            uint64_t word=0;
            for(int b=0;b<8&&k+b<n;b++) word|=(uint64_t)s[k+b]<<(8*b);
            rv_li(e,T1,word);
            rv_fields(e,FORM_S,0,0,3,T0,T1,off+8+k);
        }
    }
}
