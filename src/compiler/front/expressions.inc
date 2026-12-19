/* The dot distinguishes a constructor from an existing function or a
   comparison involving a variable named option, observation or result. */
static int starts_constructor(Parser p) {
    if(peek(&p)->kind!=T_NAME) return 0;
    const char *head=canonical(peek(&p)->s);
    if(!family_word(head)&&!equal(head,"logic")&&!fixed_head(head)&&!equal(head,"integer")&&!equal(head,"bits")) return 0;
    word(&p);
    if(take(&p,".")) {
        if(fixed_head(head)) return 0;
        if(peek(&p)->kind!=T_NAME) return 0;
        const char *member=equal(head,"task")?member_name(peek(&p)->s):canonical(peek(&p)->s);
        if(equal(head,"integer")&&!equal(member,"widen")) return 0;
        if(equal(head,"logic")&&equal(member,"unknown_value")) return 1;
        if(equal(head,"task")&&equal(member,"reason")) {
            read_word(&p,1); return punctuation(peek(&p),"<");
        }
        ++p.pos; return punctuation(peek(&p),"(");
    }
    if(equal(head,"logic")||equal(head,"integer")) return 0;
    if(!take(&p,"<")) return 0;
    int nesting=1;
    while(p.pos<p.n && nesting) {
        if(take(&p,"<")) ++nesting;
        else if(take(&p,">")) --nesting;
        else if(peek(&p)->kind==T_NUMBER||peek(&p)->kind==T_NAME||peek(&p)->kind==T_QUOTED||peek(&p)->kind==T_STRING||
                punctuation(peek(&p),"@")||punctuation(peek(&p),".")||punctuation(peek(&p),",")||punctuation(peek(&p),"::") ||
                punctuation(peek(&p),"(")||punctuation(peek(&p),")")) ++p.pos;
        else return 0;
    }
    return !nesting && take(&p,".");
}
static Expr *primary(Parser *p,int depth) {
    if(depth>128) om_fail("E_RESOURCE","식의 중첩 한도를 넘었습니다.");
    Token t=*peek(p); current_line=t.line;
    if(t.kind==T_END) om_fail("E_SYNTAX","값이나 식이 필요합니다.");
    if(qualified(p)) {
        Expr *e=new_expr(EX_CALL,t.line);
        e->qualifier=read_qualifier(p,&t); ++p->pos;
        e->name=t.s; e->ref=reference(p,t);
        expect(p,"(");
        if(!take(p,")")) read_arguments(p,e,depth);
        return e;
    }
    const char *c=canonical(t.s);
    if((t.kind==T_PUNCT && (equal(t.s,"+")||equal(t.s,"-")))||(t.kind==T_NAME && equal(c,"not"))) {
        if(t.kind==T_NAME) syntax_word(p); else ++p->pos;
        Expr *e=new_expr(EX_UNARY,t.line); e->name=c; e->left=expression(p,60,depth+1); return e;
    }
    if(take(p,"(")) { Expr *e=expression(p,1,depth+1); expect(p,")"); e->grouped=1; return e; }
    Expr *e=new_expr(EX_VALUE,t.line);
    if(t.kind==T_NAME&&equal(member_name(t.s),"channel")&&starts_channel(*p)) {
        int at=p->pos; (void)read_word(p,1); mark_word(p,at); expect(p,".");
        at=p->pos; e->kind=EX_CHANNEL; e->slot=channel_op(read_word(p,1));
        if(p->pos>at+1&&!punctuation(peek(p),"(")&&e->slot>CH_DIRECT) p->pos=at+1;
        mark_word(p,at);
        if(e->slot<=CH_DIRECT) { expect(p,"<"); e->annotation=read_expression_type(p); expect(p,">"); }
        expect(p,"(");
        if(e->slot>CH_DIRECT) e->left=expression(p,1,depth+1);
        if(e->slot==CH_SEND) { expect(p,","); e->right=expression(p,1,depth+1); }
        expect(p,")"); return e;
    }
    /* Only the exact member calls are syntax. Preserve identifiers,
       qualified calls and fields with the same spelling. */
    Parser text_probe=*p;
    if(t.kind==T_NAME&&equal(c,"text")&&equal(word(&text_probe),"text")&&take(&text_probe,".")&&
       peek(&text_probe)->kind==T_NAME&&text_probe.pos+1<text_probe.n&&
       punctuation(&text_probe.t[text_probe.pos+1],"(")) {
        const char *op=member_name(peek(&text_probe)->s);
        if(equal(op,"byte_length")||equal(op,"byte_at")||equal(op,"join")||equal(op,"from_utf8")) {
            syntax_word(p); expect(p,".");
            int start=p->pos;
            e->name=read_word(p,1);
            if(p->pos>start+1&&!punctuation(peek(p),"(")) p->pos=start+1;
            mark_word(p,start);
            e->kind=equal(op,"byte_length")?EX_TEXT_LENGTH:equal(op,"byte_at")?EX_TEXT_AT:
                    equal(op,"join")?EX_TEXT_JOIN:EX_TEXT_DECODE;
            expect(p,"("); e->left=expression(p,1,depth+1);
            if(e->kind==EX_TEXT_AT) { expect(p,","); e->right=expression(p,1,depth+1); }
            expect(p,")"); return e;
        }
    }
    Parser file_probe=*p;
    if(t.kind==T_NAME && equal(member_name(t.s),"file") &&
       equal(read_word(&file_probe,1),"file") && take(&file_probe,".") &&
       peek(&file_probe)->kind==T_NAME &&
       file_kind(member_name(peek(&file_probe)->s))!=EX_VALUE &&
       file_probe.pos+1<file_probe.n && punctuation(&file_probe.t[file_probe.pos+1],"(")) {
        int start=p->pos;
        (void)read_word(p,1); mark_word(p,start); expect(p,".");
        start=p->pos;
        const char *op=read_word(p,1);
        if(p->pos>start+1&&!punctuation(peek(p),"(")) p->pos=start+1;
        mark_word(p,start);
        e->kind=file_kind(op);
        expect(p,"(");
        if(e->kind!=EX_FILE_RECEIVE) e->left=expression(p,1,depth+1);
        if(file_two_operands(e->kind)) { expect(p,","); e->right=expression(p,1,depth+1); }
        if(e->kind==EX_FILE_CHUNK&&take(p,",")) e->elements=expression(p,1,depth+1);
        expect(p,")");
    }
    else if(take(p,"[")) list_elements(p,e,"]",depth);
    else if(take_record_copy(p)) {
        e->kind=EX_COPY; e->left=expression(p,1,depth+1);
        if(take(p,",")) read_arguments(p,e,depth); else expect(p,")");
    }
    else if(starts_constructor(*p)) {
        int first=p->pos;
        e->kind=EX_VARIANT;
        Parser probe=*p; Family family=family_word(word(&probe));
        if(punctuation(peek(&probe),"<")) e->annotation=read_expression_type(p);
        else { mark_word(&probe,p->pos); *p=probe; }
        expect(p,"."); int operation_index=p->pos; const char *operation=read_word(p,((family==F_TASK||family==F_LIST)&&!e->annotation)||family==F_ARRAY);
        if(family==F_TASK&&!e->annotation) {
            if(p->pos>operation_index+1&&!punctuation(peek(p),"(")&&!equal(operation,"reason")) p->pos=operation_index+1;
            e->kind=task_kind(operation);
            if(e->kind==EX_VALUE) om_fail("E_TYPE","작업에 없는 연산입니다.");
            mark_word(p,operation_index);
            if(e->kind==EX_REASON) { expect(p,"<"); e->annotation=read_expression_type(p); expect(p,">"); }
            expect(p,"("); e->left=expression(p,1,depth+1);
            if((e->kind==EX_START||e->kind==EX_SCOPE||e->kind==EX_CLEANUP)&&take(p,",")) e->right=expression(p,1,depth+1);
            expect(p,")"); return e;
        }
        if(equal(c,"bits")||(fixed(e->annotation)&&equal(operation,"reinterpret"))) {
            if(p->pos>operation_index+1&&!punctuation(peek(p),"(")) p->pos=operation_index+1;
            mark_word(p,operation_index);
            int arity=bit_arity(operation);
            if(!arity) om_fail("E_TYPE","지원하지 않는 비트열 계산입니다.");
            e->kind=EX_FIXED; e->name=operation;
            expect(p,"("); e->left=expression(p,1,depth+1);
            if(arity==2) { expect(p,","); e->right=expression(p,1,depth+1); }
            expect(p,")"); return e;
        }
        if(fixed(e->annotation)||equal(c,"integer")) {
            if(p->pos>operation_index+1&&!punctuation(peek(p),"(")) p->pos=operation_index+1;
            mark_word(p,operation_index);
            int arity=fixed_arity(operation);
            if(!arity||equal(operation,"widen")!=equal(c,"integer"))
                om_fail("E_TYPE","정수.넓히기 또는 폭을 지정한 정수 연산이 필요합니다.");
            e->kind=EX_FIXED; e->name=operation;
            if(!e->annotation) e->annotation=TY_INTEGER;
            if(equal(operation,"of")) { e->literal_head=p->t+first; e->slot=p->pos-first; }
            expect(p,"("); e->left=expression(p,1,depth+1);
            if(arity==2) { expect(p,","); e->right=expression(p,1,depth+1); }
            expect(p,")"); return e;
        }
        if(!family) {
            if(!equal(operation,"unknown_value")) om_fail("E_TYPE","논리.모름 값이 필요합니다.");
            mark_word(p,operation_index);
            p->t[operation_index].logic_unknown=1;
            e->kind=EX_VALUE; e->value.type=TY_LOGIC; e->value.boolean=LOGIC_UNKNOWN; return e;
        }
        if(p->pos>operation_index+1 && !punctuation(peek(p),"(")) p->pos=operation_index+1;
        mark_word(p,operation_index);
        if(family==F_ARRAY) {
            expect(p,"(");
            if(equal(operation,"of")) {
                if(!e->annotation) om_fail("E_ARRAY_SIZE","배열<원소종류,길이>.만들기로 길이를 지정하세요.");
                list_elements(p,e,")",depth); return e;
            }
            int op=0;
            while(op<ARR_COUNT&&!equal(operation,array_words[op])) ++op;
            if(op==ARR_COUNT) om_fail("E_NAME","지원하지 않는 배열 연산입니다.");
            if((op==ARR_FROM)!=(e->annotation!=TY_NONE))
                om_fail("E_TYPE","목록에서 변환할 때 배열의 종류와 길이를 지정하세요. 조회는 입력 배열의 종류를 사용합니다.");
            e->kind=EX_ARRAY_OP; e->slot=op; e->left=expression(p,1,depth+1);
            if(op==ARR_GET||op==ARR_AT) { expect(p,","); e->right=expression(p,1,depth+1); }
            expect(p,")"); return e;
        }
        if(family==F_LIST) {
            expect(p,"(");
            if(equal(operation,"of")) list_elements(p,e,")",depth);
            else {
                if(e->annotation) om_fail("E_TYPE","목록 연산의 종류는 모음에서 결정합니다.");
                if(equal(operation,"at")) e->kind=EX_AT;
                else if(equal(operation,"length")) e->kind=EX_LENGTH;
                else if(equal(operation,"append")) e->kind=EX_APPEND;
                else if(equal(operation,"replace")) e->kind=EX_REPLACE;
                else om_fail("E_NAME","지원하지 않는 목록 연산입니다.");
                e->left=expression(p,1,depth+1);
                if(e->kind!=EX_LENGTH) { expect(p,","); e->right=expression(p,1,depth+1); }
                if(e->kind==EX_REPLACE) { expect(p,","); e->elements=expression(p,1,depth+1); }
                expect(p,")");
            }
            return e;
        }
        e->tag=variant_word(operation);
        if(family==F_OBSERVATION && equal(operation,"structural_equal") && !e->annotation) e->kind=EX_STRUCTURE_EQUAL;
        else if(family==F_RESULT && equal(operation,"propagate") && !e->annotation) e->kind=EX_PROPAGATE;
        else if(!e->tag||variants[e->tag].family!=family) om_fail("E_TYPE","이 자료형에 없는 갈래입니다.");
        expect(p,"(");
        if(e->tag!=V_NONE) e->left=expression(p,1,depth+1);
        if(e->kind==EX_STRUCTURE_EQUAL) { expect(p,","); e->right=expression(p,1,depth+1); }
        expect(p,")");
    } else if(t.kind==T_BITS) {
        ++p->pos; e->value=bit_literal(t.s);
    } else if(t.kind==T_NUMBER) {
        ++p->pos; e->value.number=num_literal(t.s); e->number_literal=t.s;
        e->value.type=(strchr(t.s,'.')||strchr(t.s,'e')||strchr(t.s,'E'))?TY_RATIONAL:TY_INTEGER;
    } else if(t.kind==T_STRING) { ++p->pos; e->value.type=TY_TEXT; e->value.text=t.s; e->value.length=(unsigned)strlen(t.s); }
    else if(t.kind==T_NAME && (equal(c,"true")||equal(c,"false"))) {
        syntax_word(p); e->value.type=TY_BOOLEAN; e->value.boolean=equal(c,"true");
    } else if(t.kind==T_NAME||t.kind==T_QUOTED) {
        e->keyword_candidate=t.kind==T_NAME;
        int after_name=p->pos+1;
        if(e->keyword_candidate && (variant_word(c)||equal(c,"propagate"))) {
            Parser pair=*p; (void)word(&pair);
            if(punctuation(peek(&pair),"(")) after_name=pair.pos;
        }
        p->pos=after_name; t.end=p->t[p->pos-1].end;
        e->kind=EX_REF; e->name=t.s; e->ref=reference(p,t);
        if(take(p,"(")) {
            e->kind=EX_CALL;
            if(!take(p,")")) read_arguments(p,e,depth);
        }
    } else om_fail("E_SYNTAX","값으로 사용할 수 없는 표기입니다: %s",t.s);
    if(e->kind==EX_VALUE && p->pos+1<p->n && punctuation(peek(p),"@") && p->t[p->pos+1].kind==T_STRING)
        om_fail("E_UNSUPPORTED","값 자체에는 선언의 고정 번호를 붙일 수 없습니다.");
    return e;
}
static Expr *expression(Parser *p,int min,int depth) {
    Expr *left=primary(p,depth); int comparison_seen=0,logic_seen=0;
    for(;;) {
        if(take(p,".")) {
            Token name=*peek(p);
            if(name.kind!=T_NAME&&name.kind!=T_QUOTED) om_fail("E_SYNTAX","점 뒤에 읽을 칸 이름이 필요합니다.");
            ++p->pos;
            Expr *field=new_expr(EX_FIELD,name.line); field->name=name.s;
            field->ref=reference(p,name); field->left=left; left=field; continue;
        }
        if(take(p,"[")) {
            Expr *index=new_expr(EX_AT,left->line); index->left=left;
            index->right=expression(p,1,depth+1); expect(p,"]"); left=index; continue;
        }
        if(peek(p)->kind!=T_PUNCT && peek(p)->kind!=T_NAME) break;
        const char *op=canonical(peek(p)->s); int prec=precedence(op);
        if(!prec || prec<min) break;
        if(prec==30 && comparison_seen++) om_fail("E_SYNTAX","비교 연산을 이어 쓰지 말고 괄호로 구분하세요.");
        if(prec==10||prec==20) {
            if(logic_seen && logic_seen!=prec) om_fail("E_SYNTAX","그리고와 또는을 함께 쓰면 괄호로 묶어 주세요.");
            logic_seen=prec;
        }
        if(peek(p)->kind==T_NAME) syntax_word(p); else ++p->pos;
        Expr *e=new_expr(EX_BINARY,left->line); e->name=op; e->left=left;
        e->right=expression(p,prec+(prec==70?0:1),depth+1);
        if(prec==10||prec==20) {
            Expr *sides[]={e->left,e->right};
            for(int i=0;i<2;++i) if(!sides[i]->grouped && sides[i]->kind==EX_BINARY) {
                int child_prec=precedence(sides[i]->name);
                if((child_prec==10||child_prec==20)&&child_prec!=prec)
                    om_fail("E_SYNTAX","그리고와 또는을 함께 쓰면 괄호로 묶어 주세요.");
            }
        }
        left=e;
    }
    return left;
}
