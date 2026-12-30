/* Bit strings do not imply a sign or byte ordering. Leading zeroes are
   part of the type. The exact-integer field holds an unsigned bit pattern. */
static Number bit_number(uint64_t bits) {
    return (Number){.sign=bits!=0,.word=1,.n=bits,.d=1};
}
static char *bit_string(char *out,int width,uint64_t bits) {
    out[0]='0'; out[1]='b'; out[width+2]=0;
    for(int j=0;j<width;j++) out[width+1-j]='0'+(char)((bits>>j)&1);
    return out;
}
static Value bit_literal(const char *text) {
    if(strncmp(text,"0b",2)) om_fail("E_BITS","비트열은 0b로 시작합니다.");
    int width=0;
    uint64_t bits=0;
    for(const char *p=text+2;*p;p++) {
        if(*p=='_'&&width&&(p[1]=='0'||p[1]=='1')) continue;
        if(*p!='0'&&*p!='1') om_fail("E_BITS","비트열에는 0과 1을 쓰고 사이에 밑줄을 넣을 수 있습니다.");
        if(++width>64) om_fail("E_WIDTH","비트열은 최대 64칸입니다.");
        bits=(bits<<1)|(*p=='1');
    }
    if(!width) om_fail("E_BITS","0b 뒤에 0 또는 1을 쓰세요.");
    return (Value){.type=bits_type(width),.number=bit_number(bits)};
}
static int bit_checked(const char *op) {
    return equal(op,"slice")||equal(op,"shift_left")||equal(op,"shift_right");
}
static int bit_arity(const char *op) {
    if(equal(op,"bit_not")||equal(op,"reinterpret")) return 1;
    return (equal(op,"bit_and")||equal(op,"bit_or")||equal(op,"bit_xor")||
            equal(op,"concat")||bit_checked(op))?2:0;
}
/* Validate both source expressions and untrusted bytecode with the same
   width rules. dst is the data type *inside* the result for checked ops. */
static int bit_valid(const char *op,Type a,Type b,Type dst) {
    int w=bit_width(a),v=bit_width(dst);
    if(equal(op,"reinterpret")) return !b&&
        ((fixed(a)&&v==scalar_width(a))||(fixed(dst)&&w==scalar_width(dst)));
    if(!w||!v) return 0;
    if(equal(op,"concat")) return bit_width(b)&&w+bit_width(b)==v;
    if(bit_checked(op)) return (b==TY_INTEGER||fixed(b))&&(equal(op,"slice")?v<=w:a==dst);
    return a==dst&&(equal(op,"bit_not")?!b:a==b);
}
static Type bit_type(Expr *e,Type a,Type b) {
    Type dst=e->annotation;
    if(!dst) {
        if(equal(e->name,"slice")||equal(e->name,"reinterpret"))
            om_fail("E_WIDTH","잘라내기와 재해석에는 결과의 폭을 직접 적으세요.");
        if(equal(e->name,"concat")&&bit_width(a)&&bit_width(b))
            dst=bits_type(bit_width(a)+bit_width(b));
        else dst=a;
    }
    if(!bit_valid(e->name,a,b,dst))
        om_fail("E_TYPE","%s에 사용할 비트열의 폭과 입력 종류를 확인하세요.",e->name);
    e->annotation=dst;
    return bit_checked(e->name)?compound_type(F_RESULT,dst,TY_TEXT):dst;
}
static Value bit_unary(const char *op,Type dst,Value a) {
    if(fixed(dst)) return fixed_convert("wrap",dst,a.number);
    uint64_t n=a.number.sign<0?0-a.number.n:a.number.n;
    if(equal(op,"bit_not")) n=~n;
    return (Value){.type=dst,.number=bit_number(n&fixed_mask(bit_width(dst)))};
}
static Value bit_binary(const char *op,Type t,Value a,Value b) {
    uint64_t x=a.number.n,n;
    if(run_types()[t].family==F_RESULT) {
        Type dst=run_types()[t].first;
        unsigned maximum=(unsigned)(bit_width(a.type)-(equal(op,"slice")?bit_width(dst):1)),count;
        if(!num_bounded_unsigned(b.number,maximum,&count))
            return (Value){.type=t,.inline_type=TY_TEXT,.tag=V_ERR,.text="E_RANGE"};
        /* The validated count is 0..63 even for a 64-bit operand. */
        n=equal(op,"shift_left")?x<<count:x>>count;
        return (Value){.type=t,.inline_type=dst,.tag=V_OK,
                       .number=bit_number(n&fixed_mask(bit_width(dst)))};
    }
    uint64_t y=b.number.n;
    if(equal(op,"bit_and")) n=x&y;
    else if(equal(op,"bit_or")) n=x|y;
    else if(equal(op,"bit_xor")) n=x^y;
    else n=(x<<bit_width(b.type))|y;
    return (Value){.type=t,.number=bit_number(n)};
}
