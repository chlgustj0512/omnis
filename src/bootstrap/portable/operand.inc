/* A local index over a checked Omnis table. A collision never substitutes
   a symbol. The independent OBC reader still checks the finished bytes. */
enum { OP_BUCKETS=128 };
_Static_assert(OP_BUCKETS>OBC_COUNT(obc_primitives),"symbol table capacity");
_Static_assert(TY_INTEGER==1 && TY_RATIONAL==2 && TY_BOOLEAN==3 && TY_TEXT==4 && TY_LOGIC==5 &&
               FIRST_COMPOUND==6 && OM_VALUE_PLANS==5+64,"literal type keys");
static struct {
    OmPrimitive by_name[OP_BUCKETS];
    OmValuePlan by_type[OM_VALUE_PLANS];
    int plans,literals,unary,binary;
} operand_stats;
static void operand_require(int ok) {
    if(!ok) om_fail("E_OPERAND","연산의 입력 수 또는 상수 기록 방법이 실행 규격과 다릅니다.");
}
static unsigned operand_bucket(const char *name) {
    unsigned h=0;
    for(;*name;++name) h=h*33u+(unsigned char)*name;
    return h%OP_BUCKETS;
}
static int operand_mask(const char *name) {
    if(equal(name,"+")||equal(name,"-")) return 3;
    int arity=fixed_arity(name);
    if(!arity) arity=bit_arity(name);
    if(arity) return arity;
    if(equal(name,"not")||equal(name,"length")||equal(name,"byte_length")||
       equal(name,"join")||equal(name,"from_utf8")||equal(name,"from_number")) return 1;
    return 2;
}
static void operand_load(void) {
    memset(&operand_stats,0,sizeof(operand_stats));
    if(!om_operands_ready()) return;
    OmPrimitive entries[OBC_COUNT(obc_primitives)];
    om_operand_plans(obc_primitives,OBC_COUNT(obc_primitives),entries,operand_stats.by_type);
    for(int p=0;p<OBC_COUNT(obc_primitives);++p) {
        const char *name=obc_primitives[p];
        operand_require(entries[p].code==p && entries[p].arity==operand_mask(name));
        unsigned index=operand_bucket(name);
        while(operand_stats.by_name[index].arity) {
            operand_require(!equal(name,obc_primitives[operand_stats.by_name[index].code]));
            index=(index+1)%OP_BUCKETS;
        }
        operand_stats.by_name[index]=entries[p];
    }
    /* Reject swapped access modes even if a particular source uses none
       of them or two representations would produce the same byte string. */
    for(int p=0;p<OM_VALUE_PLANS;++p) {
        OmValuePlan v=operand_stats.by_type[p];
        if(p<5) {
            int max=p==TY_BOOLEAN-1?LOGIC_TRUE:p==TY_LOGIC-1?LOGIC_UNKNOWN:1024*1024;
            operand_require((int)v.form==p && v.limit==max);
        } else operand_require(v.form==OM_BITS && v.limit==1+(p-5)/8);
    }
    operand_stats.plans=OBC_COUNT(obc_primitives);
}
static int operand_code(CoreInst *i) {
    int arity=i->op==IR_UNARY?1:2;
    unsigned p=operand_bucket(i->primitive);
    for(;;) {
        OmPrimitive entry=operand_stats.by_name[p];
        operand_require(entry.arity!=0);
        if(equal(i->primitive,obc_primitives[entry.code])) {
            operand_require(entry.arity&arity);
            return entry.code;
        }
        p=(p+1)%OP_BUCKETS;
    }
}
static void operand_operator(ObcStream *s,CoreInst *i) {
    int p=0;
    if(operand_stats.plans) {
        p=operand_code(i);
        if(i->op==IR_UNARY) ++operand_stats.unary;
        else ++operand_stats.binary;
    } else {
        while(p<OBC_COUNT(obc_primitives)&&!equal(obc_primitives[p],i->primitive)) ++p;
    }
    obc_uint(s,p,OBC_COUNT(obc_primitives)-1);
}
static void operand_literal(ObcStream *s,CoreInst *i) {
    if(!operand_stats.plans) { obc_literal(s,i); return; }
    int width=bit_width(i->type);
    operand_require(i->literal && ((width>=1 && width<=64) || (i->type>0 && i->type<FIRST_COMPOUND)));
    OmValuePlan plan=operand_stats.by_type[width?4+width:i->type-1];
    switch(plan.form) {
    case OM_INTEGER:case OM_RATIONAL:
        operand_require(i->primitive && *i->primitive);
        obc_string(s,i->primitive); break;
    case OM_TEXT:
        obc_string(s,i->literal->text); break;
    case OM_BOOLEAN:case OM_LOGIC:
        obc_uint(s,i->literal->boolean,plan.limit); break;
    case OM_BITS:
        operand_require(i->literal->number.n<=fixed_mask(width));
        wire_put(s,(OmWireCell){OM_WIRE_BITS,i->literal->number.n,plan.limit,0}); break;
    }
    ++operand_stats.literals;
}
