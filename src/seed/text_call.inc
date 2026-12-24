/* Only exact member calls are syntax. Do not reserve field names. Both
   front ends and the package reader use the same argument counts. */
static int text_arity(const char *op) {
    if(equal(op,"byte_length")||equal(op,"join")||equal(op,"from_utf8")) return 1;
    if(equal(op,"byte_at")) return 2;
    return equal(op,"replace")?3:0;
}
static int parse_text_call(Parser *p,Expr *e,int depth) {
    Parser probe=*p;
    if(!equal(word(&probe),"text")||!take(&probe,".")||
       peek(&probe)->kind!=T_NAME||probe.pos+1>=probe.n||
       !punctuation(&probe.t[probe.pos+1],"(")) return 0;
    const char *op=member_name(peek(&probe)->s);
    int count=text_arity(op);
    if(!count) return 0;
    syntax_word(p); expect(p,".");
    int start=p->pos;
    e->name=read_word(p,1);
    if(p->pos>start+1&&!punctuation(peek(p),"(")) p->pos=start+1;
    mark_word(p,start);
    e->kind=equal(op,"byte_length")?EX_TEXT_LENGTH:equal(op,"byte_at")?EX_TEXT_AT:
            equal(op,"join")?EX_TEXT_JOIN:equal(op,"replace")?EX_TEXT_REPLACE:EX_TEXT_DECODE;
    expect(p,"("); e->left=expression(p,1,depth+1);
    if(count>=2) { expect(p,","); e->right=expression(p,1,depth+1); }
    if(count==3) { expect(p,","); e->elements=expression(p,1,depth+1); }
    expect(p,")");
    return 1;
}
