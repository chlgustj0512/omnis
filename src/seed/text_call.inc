/* Only exact member calls are syntax. Do not reserve field names. Both
   front ends and the package reader use the same argument counts. */
static const struct TextOperation {
    const char *name; ExprKind kind; int count;
} text_operations[]={
    {"byte_length",EX_TEXT_LENGTH,1},{"byte_at",EX_TEXT_AT,2},
    {"join",EX_TEXT_JOIN,1},{"from_utf8",EX_TEXT_DECODE,1},
    {"replace",EX_TEXT_REPLACE,3},{"from_number",EX_TEXT_NUMBER,1},
    {"exact_decimal",EX_TEXT_NUMBER,1},{"find_any",EX_TEXT_FIND,2},
    {"take_until",EX_TEXT_TAKE,3}
};
static const struct TextOperation *text_operation(const char *op) {
    for(size_t j=0;j<sizeof(text_operations)/sizeof(*text_operations);++j)
        if(equal(op,text_operations[j].name)) return &text_operations[j];
    return NULL;
}
/* Only primitive handles are stable across documents. The source checker
   interns the result after checking the arguments. An image only reads it. */
typedef struct {
    Type left,middle,last;
    Family family;
    Type first,second;
} TextTernary;
static const TextTernary *text_ternary(ExprKind kind) {
    static const TextTernary take={TY_TEXT,TY_INTEGER,TY_TEXT,F_OPTION,TY_TEXT,TY_NONE};
    static const TextTernary replace={TY_TEXT,TY_TEXT,TY_TEXT,F_RESULT,TY_TEXT,TY_TEXT};
    return kind==EX_TEXT_TAKE?&take:kind==EX_TEXT_REPLACE?&replace:NULL;
}
static int text_read_binary(ExprKind kind) {
    return kind==EX_TEXT_AT||kind==EX_TEXT_FIND;
}
static Type text_right_type(ExprKind kind) {
    return kind==EX_TEXT_AT?TY_INTEGER:TY_TEXT;
}
static int text_build_unary(ExprKind kind) {
    return kind==EX_TEXT_JOIN||kind==EX_TEXT_DECODE||kind==EX_TEXT_NUMBER;
}
static int parse_text_call(Parser *p,Expr *e,int depth) {
    Parser probe=*p;
    if(!equal(word(&probe),"text")||!take(&probe,".")||
       peek(&probe)->kind!=T_NAME||probe.pos+1>=probe.n||
       !punctuation(&probe.t[probe.pos+1],"(")) return 0;
    const char *op=member_name(peek(&probe)->s);
    const struct TextOperation *spec=text_operation(op);
    if(!spec) return 0;
    syntax_word(p); expect(p,".");
    int start=p->pos;
    e->name=read_word(p,1);
    if(p->pos>start+1&&!punctuation(peek(p),"(")) p->pos=start+1;
    mark_word(p,start);
    e->kind=spec->kind;
    expect(p,"("); e->left=expression(p,1,depth+1);
    if(spec->count>=2) { expect(p,","); e->right=expression(p,1,depth+1); }
    if(spec->count==3) { expect(p,","); e->elements=expression(p,1,depth+1); }
    expect(p,")");
    return 1;
}
