/* Shared by source, packages and OBC. Only primitive handles are stable
   across documents. For a list input, left is its element type. A number
   admits both integer and rational. F_PLAIN returns first directly. */
typedef struct {
    const char *name;
    enum { TEXT_READ, TEXT_LIST, TEXT_NUMERIC, TEXT_EDIT } input;
    Type left,middle,last;
    Family family;
    Type first,second;
} TextSignature;
enum { TEXT_FIRST=EX_TEXT_LENGTH };
static const TextSignature text_signatures[]={
    [EX_TEXT_LENGTH-TEXT_FIRST]={"byte_length",TEXT_READ,TY_TEXT,TY_NONE,TY_NONE,F_PLAIN,TY_INTEGER,TY_NONE},
    [EX_TEXT_AT-TEXT_FIRST]={"byte_at",TEXT_READ,TY_TEXT,TY_INTEGER,TY_NONE,F_OPTION,TY_INTEGER,TY_NONE},
    [EX_TEXT_FIND-TEXT_FIRST]={"find_any",TEXT_READ,TY_TEXT,TY_TEXT,TY_NONE,F_OPTION,TY_INTEGER,TY_NONE},
    [EX_TEXT_JOIN-TEXT_FIRST]={"join",TEXT_LIST,TY_TEXT,TY_NONE,TY_NONE,F_PLAIN,TY_TEXT,TY_NONE},
    [EX_TEXT_DECODE-TEXT_FIRST]={"from_utf8",TEXT_LIST,TY_INTEGER,TY_NONE,TY_NONE,F_RESULT,TY_TEXT,TY_TEXT},
    [EX_TEXT_NUMBER-TEXT_FIRST]={"from_number",TEXT_NUMERIC,TY_NONE,TY_NONE,TY_NONE,F_PLAIN,TY_TEXT,TY_NONE},
    [EX_TEXT_REPLACE-TEXT_FIRST]={"replace",TEXT_EDIT,TY_TEXT,TY_TEXT,TY_TEXT,F_RESULT,TY_TEXT,TY_TEXT},
    [EX_TEXT_TAKE-TEXT_FIRST]={"take_until",TEXT_EDIT,TY_TEXT,TY_INTEGER,TY_TEXT,F_OPTION,TY_TEXT,TY_NONE}
};
static const TextSignature *text_signature(ExprKind kind) {
    unsigned index=(unsigned)kind-TEXT_FIRST;
    if(index>=sizeof(text_signatures)/sizeof(*text_signatures)||!text_signatures[index].name) return NULL;
    return &text_signatures[index];
}
static ExprKind text_operation(const char *op) {
    /* Same input and result, distinct operation names at execution. */
    if(equal(op,"exact_decimal")) return EX_TEXT_NUMBER;
    for(size_t j=0;j<sizeof(text_signatures)/sizeof(*text_signatures);++j)
        if(text_signatures[j].name&&equal(op,text_signatures[j].name)) return (ExprKind)(TEXT_FIRST+j);
    return EX_VALUE;
}
static int text_arity(const TextSignature *sig) {
    return 1+(sig->middle!=TY_NONE)+(sig->last!=TY_NONE);
}
static inline int text_result_matches_in(const TypeInfo *info,const TextSignature *sig,Type t) {
    if(sig->family==F_PLAIN) return t==sig->first;
    return info[t].family==sig->family&&info[t].first==sig->first&&info[t].second==sig->second;
}
static inline int text_result_matches(const TextSignature *sig,Type t) { return text_result_matches_in(types,sig,t); }
static const TextSignature *text_ternary(ExprKind kind) {
    const TextSignature *sig=text_signature(kind);
    return sig&&sig->last?sig:NULL;
}
static int text_read_binary(ExprKind kind) {
    const TextSignature *sig=text_signature(kind);
    return sig&&sig->input==TEXT_READ&&sig->middle;
}
static int text_build_unary(ExprKind kind) {
    const TextSignature *sig=text_signature(kind);
    return sig&&(sig->input==TEXT_LIST||sig->input==TEXT_NUMERIC);
}
static int parse_text_call(Parser *p,Expr *e,int depth) {
    Parser probe=*p;
    if(!equal(word(&probe),"text")||!take(&probe,".")||
       peek(&probe)->kind!=T_NAME||probe.pos+1>=probe.n||
       !punctuation(&probe.t[probe.pos+1],"(")) return 0;
    const char *op=member_name(peek(&probe)->s);
    ExprKind kind=text_operation(op);
    const TextSignature *spec=text_signature(kind);
    if(!spec) return 0;
    const char *family=peek(p)->s;
    syntax_word(p); expect(p,".");
    int start=p->pos;
    e->name=read_word(p,1);
    if(p->pos>start+1&&!punctuation(peek(p),"(")) p->pos=start+1;
    mark_word(p,start);
    e->kind=kind;
    expect(p,"(");
    int count=text_arity(spec);
    Expr **args[]={&e->left,&e->right,&e->elements};
    for(int i=0;i<count;++i) {
        /* An early close leaves the location on the previous value. An
           empty slot points at the token where an expression should start. */
        int closed=i&&punctuation(peek(p),")");
        if(i&&!closed) expect(p,",");
        if(punctuation(peek(p),")")||punctuation(peek(p),",")) {
            if(!closed) (void)expression_start(p,depth+1);
            om_fail("E_SYNTAX","'%s.%s'에는 입력 %d개가 필요합니다. %d번째 입력이 비어 있습니다.",
                    family,p->t[start].s,count,i+1);
        }
        *args[i]=expression(p,1,depth+1);
    }
    if(punctuation(peek(p),","))
        om_fail("E_SYNTAX","'%s.%s'에는 입력 %d개가 필요합니다. 마지막 입력 뒤의 쉼표를 확인하세요.",
                family,p->t[start].s,count);
    expect(p,")");
    return 1;
}
