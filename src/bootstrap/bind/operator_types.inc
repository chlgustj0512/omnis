/* Type handles and syntax stay with the source. The isolated checker receives
   identity equality and type traits computed from this particular document. */
static const char *operator_class(Type t) {
    if(t<FIRST_COMPOUND) return types[t].spelling;
    if(fixed(t)) return "fixed";
    return types[t].family==F_OBSERVATION?"observation":"other";
}
static const char *operator_word(Expr *e) {
    return e->kind==EX_STRUCTURE_EQUAL?"structural_equal":e->name;
}
static const char *width_family(Type t) {
    if(fixed(t)) return fixed_bits[t]<0?"signed":"unsigned";
    if(bit_width(t)) return "bits";
    if(t==TY_INTEGER) return "integer";
    return t?"other":"";
}
static int value_width(Type t) {
    return fixed(t)?abs(fixed_bits[t]):bit_width(t);
}
static Type checked_bits(Expr *e,Type a,Type b) {
    int width=0,checked=0;
    Type dst=e->annotation;
    ++bit_checks;
    switch(om_bit_check(e->name,width_family(a),value_width(a),width_family(b),value_width(b),
                        width_family(dst),value_width(dst),&width,&checked)) {
        case OM_BIT_MISSING_WIDTH: om_fail("E_WIDTH","잘라내기와 재해석에는 결과의 폭을 직접 적으세요.");
        case OM_BIT_CONCAT_WIDTH: om_fail("E_WIDTH","비트열은 1부터 64칸까지 지원합니다.");
        case OM_BIT_INVALID: om_fail("E_TYPE","%s에 사용할 비트열의 폭과 입력 종류를 확인하세요.",e->name);
        case OM_BIT_OK: break;
    }
    if(!dst) dst=bits_type(width);
    e->annotation=dst;
    return checked?compound_type(F_RESULT,dst,TY_TEXT):dst;
}
static void checked_fixed_literal(Expr *e,Type dst) {
    Number n;
    if(!integer_literal(e,&n)) om_fail("E_TYPE","만들기에는 정수를 직접 적으세요. 계산값은 담기를 쓰세요.");
    int wide=0;
    uint64_t magnitude=fixed_raw(n,&wide);
    ++literal_checks;
    if(!om_literal_fits(width_family(dst),value_width(dst),n.sign,magnitude,wide))
        om_fail("E_RANGE","%s에 담을 수 없는 정수입니다.",types[dst].spelling);
}
static int operator_width(Type source,Type target) {
    /* No fixed-width witness is available to pass to the other operand. */
    if(!fixed(source)) return 0;
    ++operator_width_checks;
    return om_operator_width(operator_class(source),operator_class(target));
}
static Type checked_operator(Expr *e,Environment *env,int depth,Type a) {
    Type b=TY_NONE;
    if(e->kind!=EX_UNARY) {
        Type hint=operator_width(a,TY_NONE)?a:TY_NONE;
        b=check_expr_as(e->right,env,depth+1,hint);
        current_line=e->line;
        if(operator_width(b,a)) a=check_expr_as(e->left,env,depth+1,b);
    }
    const char *op=operator_word(e);
    int natural_literal=e->right && e->right->kind==EX_VALUE && b==TY_INTEGER && e->right->value.number.sign>=0;
    ++operator_checks;
    enum OmOperatorType verdict=om_operator_type(op,operator_class(a),operator_class(b),a==b,
                                       equality_may_be_unknown(a)||equality_may_be_unknown(b),natural_literal);
    Type result=TY_NONE,want=TY_NONE,actual=TY_NONE;
    switch(verdict) {
        case OM_OP_LEFT: result=a; break;
        case OM_OP_CHECKED_LEFT:
            if(!fixed(a)) om_fail("E_BIND_PROFILE","범위 검사가 필요한 고정 폭 정수가 없습니다.");
            result=compound_type(F_RESULT,a,TY_TEXT); break;
        case OM_OP_INTEGER: result=TY_INTEGER; break;
        case OM_OP_RATIONAL: result=TY_RATIONAL; break;
        case OM_OP_BOOLEAN: result=TY_BOOLEAN; break;
        case OM_OP_LOGIC: result=TY_LOGIC; break;
        case OM_OP_BAD_SIGN: om_fail("E_TYPE","부호는 수에 붙입니다.");
        case OM_OP_FIXED_MISMATCH: om_fail("E_TYPE","폭과 부호를 맞추거나 정수.넓히기로 변환하세요.");
        case OM_OP_FIXED_OPERATION: om_fail("E_TYPE","고정 폭 정수에는 합·차·곱과 비교를 사용할 수 있습니다.");
        case OM_OP_OBSERVATION_PAIR: om_fail("E_TYPE","구조같음에는 같은 종류의 관측 값 두 개가 필요합니다.");
        case OM_OP_COMPARISON: om_fail("E_TYPE","이 두 종류는 해당 방식으로 비교할 수 없습니다.");
        case OM_OP_ARITHMETIC: om_fail("E_TYPE","산술 연산에는 수가 필요합니다.");
        case OM_OP_LEFT_LOGIC: want=TY_LOGIC; actual=a; break;
        case OM_OP_RIGHT_LOGIC: want=TY_LOGIC; actual=b; break;
        case OM_OP_LEFT_INTEGER: want=TY_INTEGER; actual=a; break;
        case OM_OP_RIGHT_INTEGER: want=TY_INTEGER; actual=b; break;
    }
    if(want) om_fail("E_TYPE","%s 값이 필요한데 %s 값입니다.",type_name(want),type_name(actual));
    /* Bytecode does not carry literal syntax. An integer power therefore
       needs this witness before lowering erases the distinction. */
    if(equal(op,"^") && result==TY_INTEGER && !natural_literal)
        om_fail("E_BIND_PROFILE","정수 거듭제곱 결과에는 음수가 아닌 정수 지수 리터럴이 필요합니다.");
    return result;
}
