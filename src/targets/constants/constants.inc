/* The plan is generated in Omnis. Verify the grammar and the mathematical
   result before handing any field to the existing instruction encoder. */
int om_constant_plan(uint64_t value,int *out);
typedef struct { uint64_t key; int length, pairs[22]; } RvConstant;
struct RvConstants { RvConstant rows[256]; };

static void rv_constant_require(int valid) {
    if(!valid) om_fail("E_RV_CONSTANT","상수 명령이 원래 정수와 일치하지 않습니다.");
}

static void rv_verify_constant(uint64_t expected,const int *plan,int count) {
    rv_constant_require(count>=2 && count<=22 && !(count&1) && plan[0]==0);
    uint64_t value=0;
    for(int k=0;k<count;k+=2) {
        unsigned op=(unsigned)plan[k],arg=(unsigned)plan[k+1];
        if(op==1) {
            rv_constant_require(arg==11 && value && value<=(UINT64_MAX>>11));
            value<<=11;
        } else {
            rv_constant_require(op==0 && arg<2048 && (!k || (plan[k-2]==1 && arg)));
            value+=arg;
        }
    }
    rv_constant_require(value==expected);
}

static void rv_li(RvEmit *e,int d,uint64_t value) {
    if(e->omit) return;
    /* Bounded value cache, no pointers into the VM or into a source file. */
#ifdef OMNIS_SOURCE_COMPILER
    RvConstant *plans=e->recipes->constants->rows;
#else
    static struct RvConstants legacy;
    RvConstant *plans=legacy.rows;
#endif
    RvConstant *entry=plans+((value^(value>>17)^(value>>37)^(value>>53))&255);
    if(!entry->length || entry->key!=value) {
        RvConstant fresh={.key=value};
        fresh.length=om_constant_plan(value,fresh.pairs);
        rv_verify_constant(value,fresh.pairs,fresh.length);
        *entry=fresh;
    }
    for(int k=0;k<entry->length;k+=2)
        rv_i(e,0x13,d,entry->pairs[k],k?d:0,entry->pairs[k+1]);
}
