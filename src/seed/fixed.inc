/* Conversion is explicit except for a representable literal. For two
   machine integers a sign, low word and overflow bit suffice for all
   three policies. No large temporary or allocation is needed. */
static int fixed_arity(const char *name) {
    if(equal(name,"of")||equal(name,"checked")||equal(name,"wrap")||
       equal(name,"saturate")||equal(name,"widen")) return 1;
    if(equal(name,"wrap_add")||equal(name,"wrap_sub")||equal(name,"wrap_mul")||
       equal(name,"saturate_add")||equal(name,"saturate_sub")||equal(name,"saturate_mul")) return 2;
    return 0;
}
static int fixed_math(const char *op) { return equal(op,"+")||equal(op,"-")||equal(op,"*"); }
static inline int fixed_result_in(const TypeInfo *info,Type t) {
    return info[t].family==F_RESULT&&fixed_in(info,info[t].first)&&info[t].second==TY_TEXT;
}
static int fixed_result(Type t) { return fixed_result_in(run_types(),t); }
static uint64_t fixed_mask(int width) {
    if(width<1||width>64) om_fail("E_WIDTH","비트 마스크의 폭은 1부터 64까지여야 합니다.");
    return UINT64_MAX>>(64-width);
}
static inline uint64_t fixed_limit_in(const TypeInfo *info,Type t,int negative) {
    int bits=scalar_key_in(info,t);
    if(bits>0) return negative?0:fixed_mask(bits);
    return (UINT64_C(1)<<(-bits-1))-(negative?0:1);
}
static inline uint64_t fixed_limit(Type t,int negative) {
    return fixed_limit_in(run_types(),t,negative);
}
static uint64_t fixed_raw(Number n,int *wide) {
    if(n.word) return n.n;
    uint64_t m=0;
    for(size_t j=n.num.n;j;) {
        uint32_t part=n.num.d[--j];
        if(m>(UINT64_MAX-part)/10000) *wide=1;
        m=m*10000+part;
    }
    return m;
}
static int integer_literal(Expr *e,Number *n) {
    int neg=0;
    if(e->kind==EX_UNARY&&(equal(e->name,"-")||equal(e->name,"+"))) {
        neg=equal(e->name,"-"); e=e->left;
    }
    if(e->kind!=EX_VALUE||e->value.type!=TY_INTEGER) return 0;
    *n=neg?num_neg(e->value.number):e->value.number; return 1;
}
static inline int fixed_literal_fits_in(const TypeInfo *info,Number n,Type t) {
    int wide=0; uint64_t m=fixed_raw(n,&wide);
    return !wide&&m<=fixed_limit_in(info,t,n.sign<0);
}
static inline int fixed_literal_fits(Number n,Type t) {
    return fixed_literal_fits_in(run_types(),n,t);
}
static void fixed_literal(Expr *e,Type t) {
    Number n;
    if(!integer_literal(e,&n)) om_fail("E_TYPE","만들기에는 정수를 직접 적으세요. 계산값은 담기를 쓰세요.");
    if(!fixed_literal_fits(n,t)) om_fail("E_RANGE","%s에 담을 수 없는 정수입니다.",run_types()[t].spelling);
}
static void contextual_fixed(Expr *e,Type t) {
    Number n;
    if(!fixed(t)||!integer_literal(e,&n)) return;
    Expr *literal=new_expr(e->kind,e->line); *literal=*e;
    literal->next_element=NULL;
    *e=(Expr){.kind=EX_FIXED,.annotation=t,.name="of",.left=literal,
              .line=e->line,.grouped=e->grouped,.next_element=e->next_element};
}
static Value fixed_finish(const char *op,Type result,uint64_t mag,int negative,int wide) {
    int checked=fixed_result(result);
    Type t=checked?run_types()[result].first:result;
    uint64_t limit=fixed_limit(t,negative);
    if(wide||mag>limit) {
        if(checked) return (Value){.type=result,.inline_type=TY_TEXT,.tag=V_ERR,.text="E_RANGE"};
        if(!strncmp(op,"saturate",8)) mag=limit;
        else if(!strncmp(op,"wrap",4)) {
            int width=scalar_width(t);
            uint64_t mask=fixed_mask(width),r=(negative?0-mag:mag)&mask;
            negative=fixed_signed(t)&&(r>>(width-1))!=0;
            mag=negative?(0-r)&mask:r;
        } else om_fail("E_RANGE","%s의 범위를 벗어났습니다.",run_types()[t].spelling);
    }
    Number value={.sign=mag?(negative?-1:1):0,.word=1,.n=mag,.d=1};
    return (Value){.type=result,.number=value,.tag=checked?V_OK:V_INVALID,.inline_type=checked?t:0};
}
static Value fixed_convert(const char *op,Type result,Number n) {
    if(equal(op,"widen")) return (Value){.type=TY_INTEGER,.number=n};
    int wide=0; uint64_t mag=fixed_raw(n,&wide);
    return fixed_finish(op,result,mag,n.sign<0,wide);
}
static const char *fixed_operator(const char *op) {
    const char *suffix=strchr(op,'_');
    if(!suffix) return op;
    return equal(suffix,"_add")?"+":equal(suffix,"_sub")?"-":"*";
}
static Value fixed_binary(const char *op,Type t,Number a,Number b) {
    char calc=*fixed_operator(op);
    uint64_t x=a.n,y=b.n;
    int na=a.sign<0,nb=(b.sign<0)^(calc=='-');
    if(calc=='*') return fixed_finish(op,t,x*y,na!=nb,y&&x>UINT64_MAX/y);
    if(na==nb) return fixed_finish(op,t,x+y,na,x>UINT64_MAX-y);
    return x>=y?fixed_finish(op,t,x-y,na,0):fixed_finish(op,t,y-x,nb,0);
}
