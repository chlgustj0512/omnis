/* Resolve names before classifying a spelling as a constructor. */
static int needs_context(Expr *e,Environment *env,int depth) {
    if(depth>128) om_fail("E_RESOURCE","식의 검사 깊이 한도를 넘었습니다.");
    if(e->kind==EX_REF||e->kind==EX_CALL) resolve_short_form(e,env);
    switch(context_search(e)) {
        case OM_KNOWN: return 0;
        case OM_NEEDS: return 1;
        case OM_LEFT: if(e->left) return needs_context(e->left,env,depth+1); break;
        case OM_PAIR:
            if(e->kind==EX_REPLACE||e->kind==EX_APPEND)
                return needs_context(e->left,env,depth+1)&&needs_context(e->kind==EX_REPLACE?e->elements:e->right,env,depth+1);
            break;
        case OM_ELEMENTS:
            if(e->kind!=EX_LIST) break;
            for(Expr *v=e->elements;v;v=v->next_element) if(!needs_context(v,env,depth+1)) return 0;
            return 1;
    }
    invalid_context(); return 0;
}
/* Same acceptance rules for bootstrap and user builds. The latter also
   records the actual child, including deferred or already typed list items. */
static _Noreturn void value_mismatch(Type want,Type got,const Expr *value) {
#ifdef OMNIS_TYPE_ORIGINS
    TypeFrame frame={.outer=active_type_frame,.value=value,.expected=want,.actual=got};
    active_type_frame=&frame;
#else
    (void)value;
#endif
    om_fail("E_TYPE","%s 값이 필요한데 %s 값입니다.",type_name(want),type_name(got));
}
static void require_value(Type want,Type got,const Expr *value) {
    if(!source_compatible(want,got)) value_mismatch(want,got,value);
}
static Type common_element(Type prior,Type next,const Expr *value) {
#ifdef OMNIS_BOOTSTRAP_BIND
    if(context_contracts) {
        ++element_joins;
        switch(om_context_join(!prior,prior==next,prior<FIRST_COMPOUND?types[prior].spelling:"",
                               next<FIRST_COMPOUND?types[next].spelling:"")) {
            case OM_NEXT:return next;
            case OM_PRIOR:if(!prior) invalid_context(); return prior;
            case OM_CONFLICT:value_mismatch(prior,next,value);
        }
    }
#endif
    if(!prior||source_compatible(next,prior)) return next;
    require_value(prior,next,value); return prior;
}
static Type check_list(Expr *e,Environment *env,int depth,Type expected) {
    const TypeInfo *info=run_types();
    enum OmContextSource basis=context_source(e,expected);
    Type list=TY_NONE;
    switch(basis) {
        case OM_ANNOTATION:
            if(!sequence_type(e->annotation)) invalid_context();
            list=e->annotation; note_context(e,expected,"annotation"); break;
        case OM_EXPECTED:
            if(info[expected].family!=F_LIST) invalid_context();
            list=expected; note_context(e,expected,"expected"); break;
        case OM_SIBLINGS: note_context(e,expected,"siblings"); break;
        default: invalid_context();
    }
    if(info[list].family==F_ARRAY) {
        Type item=info[list].first;
        if(e->length!=info[list].array_length)
            om_fail("E_ARRAY_SIZE","배열 길이 %u와 적은 원소 수 %u가 다릅니다.",info[list].array_length,(unsigned)e->length);
        for(Expr *v=e->elements;v;v=v->next_element)
            require_value(item,check_expr_as(v,env,depth+1,item),v);
        return e->annotation;
    }
    Type element=info[list].family==F_LIST?info[list].first:TY_NONE;
    if(!element) {
        for(Expr *item=e->elements;item;item=item->next_element) if(!needs_context(item,env,depth+1)) {
            Type found=check_expr(item,env,depth+1);
            Type joined=common_element(element,found,item);
#ifdef OMNIS_TYPE_ORIGINS
            /* Keep the first item that establishes the current type.
               A widening replaces it. Deferred items never establish it. */
            if(joined!=element) active_type_frame->sibling=item;
#endif
            element=joined;
        }
        if(!element) om_fail("E_TYPE","목록의 항목 종류를 알 수 없습니다. 선언에 목록<정수>처럼 종류를 써 주세요.");
    }
    for(Expr *item=e->elements;item;item=item->next_element) {
        Type found=item->type?item->type:check_expr_as(item,env,depth+1,element);
        require_value(element,found,item);
    }
    return compound_type(F_LIST,element,TY_NONE);
}
#ifdef OMNIS_BOOTSTRAP_BIND
#include "../bootstrap/bind/operator_types.inc"
#endif
static int operator_width_hint(Type source,Type target) {
#ifdef OMNIS_BOOTSTRAP_BIND
    if(operator_contracts) return operator_width(source,target);
#endif
    return fixed(source) && (!target || target==TY_INTEGER);
}
/* Only complete, independently typed expressions can supply missing
   context to a comparison. This is a static check, never an evaluation
   order. Leave self-typed operands alone (notably numeric promotions). */
static int peer_comparison(const Expr *e) {
    return e->kind==EX_STRUCTURE_EQUAL ||
           (e->kind==EX_BINARY && (equal(e->name,"=")||equal(e->name,"!=")));
}
static void check_operands(Expr *e,Environment *env,int depth,Type *a,Type *b) {
    int comparison=peer_comparison(e);
    if(comparison && needs_context(e->left,env,depth)) {
        if(needs_context(e->right,env,depth))
            om_fail("E_TYPE","비교할 두 값의 자료형을 알 수 없습니다. 한쪽에 전체 자료형을 적어 주세요.");
        *b=check_expr(e->right,env,depth);
        *a=check_expr_as(e->left,env,depth,*b);
    } else {
        *a=check_expr(e->left,env,depth);
        if(e->kind==EX_UNARY) { *b=TY_NONE; return; }
        Type hint=operator_width_hint(*a,TY_NONE) ||
                  (comparison && needs_context(e->right,env,depth)) ? *a:TY_NONE;
        *b=check_expr_as(e->right,env,depth,hint);
        if(operator_width_hint(*b,*a)) *a=check_expr_as(e->left,env,depth,*b);
    }
}
#ifdef OMNIS_TYPE_ORIGINS
static Type check_expr_inner(Expr *e,Environment *env,int depth,Type expected);
static Type check_expr_as(Expr *e,Environment *env,int depth,Type expected) {
    TypeFrame frame={.outer=active_type_frame,.value=e,.expected=expected};
    active_type_frame=&frame;
    Type result=check_expr_inner(e,env,depth,expected);
    active_type_frame=frame.outer;
    return result;
}
static Type check_expr_inner(Expr *e,Environment *env,int depth,Type expected) {
#else
static Type check_expr_as(Expr *e,Environment *env,int depth,Type expected) {
#endif
    if(depth>128) om_fail("E_RESOURCE","식의 검사 깊이 한도를 넘었습니다.");
    if(e->kind==EX_ARRAY_OP) {
        if(e->slot==ARR_FROM) {
            Type list=compound_type(F_LIST,types[e->annotation].first,TY_NONE);
            require_type(list,check_expr_as(e->left,env,depth+1,list));
            return e->type=compound_type(F_OPTION,e->annotation,TY_NONE);
        }
        Type a=check_expr(e->left,env,depth+1);
        if(e->slot==ARR_TO) {
            Type item=to_list_element(a);
            if(!item) om_fail("E_TYPE","목록으로 바꾸려면 고정 배열 또는 파일의 바이트조각이 필요합니다.");
            return e->type=compound_type(F_LIST,item,TY_NONE);
        }
        if(types[a].family!=F_ARRAY) om_fail("E_TYPE","0부터 세는 배열 연산에는 고정 배열이 필요합니다.");
        Type item=types[a].first;
        if(e->slot==ARR_LENGTH) return e->type=TY_INTEGER;
        require_type(TY_INTEGER,check_expr(e->right,env,depth+1));
        if(e->slot==ARR_AT) return e->type=compound_type(F_OPTION,item,TY_NONE);
        unsigned count=types[a].array_length,offset;
        if(e->right->kind!=EX_VALUE||!count||!num_bounded_unsigned(e->right->value.number,count-1,&offset))
            om_fail("E_ARRAY_OFFSET","고정조회에는 배열 안의 0기반 정수 리터럴이 필요합니다. 계산한 위치는 배열.조회를 쓰세요.");
        e->length=offset;
        return e->type=item;
    }
    if(e->kind==EX_CHANNEL) {
        int op=e->slot;
        Type a=e->left?check_expr_as(e->left,env,depth+1,0):e->annotation;
        Family family=types[a].family;
        Type item=types[a].first, value=TY_BOOLEAN;
        if(op==CH_CODE) {
            if(family!=F_CHANNEL_ERROR) om_fail("E_CHANNEL_TYPE","연결 오류값이 필요합니다.");
            return e->type=TY_TEXT;
        }
        if(op<=CH_DIRECT) {
            if(!channel_element(a)) om_fail("E_CHANNEL_TYPE","항목의 최대 크기가 정해진 자료형을 사용하세요.");
            value=compound_type(F_CHANNEL_RX,a,0);
        } else {
            if(op==CH_CLOSE?!channel_end(family):family!=(op==CH_SEND?F_CHANNEL_TX:F_CHANNEL_RX))
                om_fail("E_CHANNEL_TYPE","이 연산에 맞는 송신끝 또는 수신끝을 사용하세요.");
            if(op==CH_SENDER) return e->type=compound_type(F_CHANNEL_TX,item,0);
            if(op==CH_SEND&&check_expr_as(e->right,env,depth+1,item)!=item)
                om_fail("E_CHANNEL_TYPE","보내는 값의 종류가 연결 항목과 다릅니다.");
            if(op==CH_RECEIVE||op==CH_RECOVER) value=item;
        }
        return e->type=compound_type(F_RESULT,value,compound_type(F_CHANNEL_ERROR,0,0));
    }
    if(e->kind==EX_FILE_RECEIVE||e->kind==EX_FILE_MOVE) {
        Type receiver=compound_type(F_FILE_RECEIVER,0,0),error=compound_type(F_FILE_ERROR,0,0);
        Type result=receiver;
        if(e->kind==EX_FILE_MOVE) {
            result=compound_type(F_FILE_READER,0,0);
            require_type(result,check_expr_as(e->left,env,depth+1,0));
            require_type(receiver,check_expr_as(e->right,env,depth+1,0));
        }
        return e->type=compound_type(F_RESULT,result,error);
    }
    if(e->kind==EX_FILE_CODE||e->kind==EX_FILE_OS_CODE) {
        Type err=check_expr_as(e->left,env,depth+1,0);
        if(types[err].family!=F_FILE_ERROR) om_fail("E_FILE_TYPE","파일 오류값이 필요합니다.");
        return e->type=e->kind==EX_FILE_CODE?TY_TEXT:compound_type(F_OPTION,TY_INTEGER,0);
    }
    const TextSignature *text=text_signature(e->kind);
    if(text) {
        if(text->input==TEXT_NUMERIC) {
            Type input=check_expr_as(e->left,env,depth+1,0);
            if(!numeric(input)) om_fail("E_TYPE","글자.%s에는 정수나 분수가 필요합니다.",
                                       equal(e->name,"exact_decimal")?"정확소수":"수에서");
        } else if(text->input==TEXT_LIST) {
            Type list=compound_type(F_LIST,text->left,0);
            require_type(list,check_expr_as(e->left,env,depth+1,list));
        } else if(text->input==TEXT_EDIT) {
            require_value(text->left,check_expr_as(e->left,env,depth+1,text->left),e->left);
            require_value(text->middle,check_expr_as(e->right,env,depth+1,text->middle),e->right);
            require_value(text->last,check_expr_as(e->elements,env,depth+1,text->last),e->elements);
        } else {
            require_type(text->left,check_expr_as(e->left,env,depth+1,0));
            if(text->middle) require_type(text->middle,check_expr_as(e->right,env,depth+1,0));
        }
        return e->type=text->family==F_PLAIN?text->first:compound_type(text->family,text->first,text->second);
    }
    if(e->kind==EX_CHUNK_LENGTH||e->kind==EX_CHUNK_AT) {
        require_type(compound_type(F_FILE_CHUNK,0,0),check_expr_as(e->left,env,depth+1,0));
        if(e->kind==EX_CHUNK_LENGTH) return e->type=TY_INTEGER;
        require_type(TY_INTEGER,check_expr_as(e->right,env,depth+1,0));
        return e->type=compound_type(F_OPTION,TY_INTEGER,0);
    }
    if(e->kind==EX_FILE_OPEN||e->kind==EX_FILE_BYTE||e->kind==EX_FILE_CHUNK) {
        Type input=check_expr_as(e->left,env,depth+1,0);
        int opening=e->kind==EX_FILE_OPEN;
        if(types[input].family!=(opening?F_FILE_SOURCE:F_FILE_READER))
            om_fail("E_FILE_TYPE","읽기열기에는 파일 읽기권한, 바이트읽기에는 열린 읽기표가 필요합니다.");
        Type err=compound_type(F_FILE_ERROR,0,0);
        if(opening) {
            Type reason=compound_type(F_TASK_REASON,err,0);
            (void)compound_type(F_RESULT,TY_BOOLEAN,reason);
            return e->type=compound_type(F_RESULT,compound_type(F_FILE_READER,0,0),err);
        }
        require_type(TY_INTEGER,check_expr_as(e->right,env,depth+1,0));
        if(e->elements) require_value(TY_INTEGER,check_expr_as(e->elements,env,depth+1,0),e->elements);
        Type item=e->kind==EX_FILE_CHUNK?compound_type(F_FILE_CHUNK,0,0):TY_INTEGER;
        return e->type=compound_type(F_RESULT,compound_type(F_OPTION,item,0),err);
    }
    if(e->kind>=EX_START&&e->kind<=EX_IS_CLEANUP) {
        Type argument=check_expr_as(e->left,env,depth+1,0);
        if(e->kind==EX_START||e->kind==EX_SCOPE||e->kind==EX_CLEANUP) {
            if(e->left->kind!=EX_CALL||types[argument].family!=F_RESULT)
                om_fail("E_TASK_TYPE","시작에는 결과를 반환하는 함수 호출이 필요합니다.");
            if(e->right) require_type(TY_INTEGER,check_expr_as(e->right,env,depth+1,0));
            Type ticket=compound_type(F_TASK,types[argument].first,types[argument].second);
            Type reason=compound_type(F_TASK_REASON,types[argument].second,0);
            (void)compound_type(F_RESULT,types[argument].first,reason);
            if(e->kind==EX_CLEANUP&&carries_result(types[argument].first))
                om_fail("E_UNHANDLED","정리 함수의 성공값에 처리할 결과를 남길 수 없습니다.");
            Type accepted=e->kind==EX_CLEANUP?TY_BOOLEAN:ticket;
            return e->type=compound_type(F_RESULT,accepted,compound_type(F_START_ERROR,0,0));
        }
        if(e->kind==EX_ISSUES) {
            if(types[argument].family!=F_TASK&&types[argument].family!=F_ISSUE)
                om_fail("E_TASK_TYPE","문제목록에는 작업표나 하위 작업문제가 필요합니다.");
            Type list=compound_type(F_LIST,compound_type(F_ISSUE,0,0),0);
            return e->type=compound_type(F_OPTION,list,0);
        }
        if(e->kind==EX_ISSUE_ID||e->kind==EX_REASON||e->kind==EX_IS_CLEANUP) {
            if(types[argument].family!=F_ISSUE) om_fail("E_TASK_TYPE","작업문제가 필요합니다.");
            if(e->kind==EX_ISSUE_ID) return e->type=TY_INTEGER;
            if(e->kind==EX_IS_CLEANUP) return e->type=TY_BOOLEAN;
            return e->type=compound_type(F_OPTION,compound_type(F_TASK_REASON,e->annotation,0),0);
        }
        if(e->kind==EX_CANCELLED||e->kind==EX_CHILD_FAILED) {
            if(types[argument].family!=F_STOP_REASON) om_fail("E_TASK_TYPE","중단의 종류를 확인할 때는 작업 중단사유를 넣으세요.");
            return e->type=TY_BOOLEAN;
        }
        if(types[argument].family!=F_TASK) om_fail("E_TASK_TYPE","기다림과 취소요청에는 작업표가 필요합니다.");
        if(e->kind==EX_CANCEL) return e->type=TY_BOOLEAN;
        return e->type=compound_type(F_RESULT,types[argument].first,compound_type(F_TASK_REASON,types[argument].second,0));
    }
    task_run->site.line=e->line;
    if(e->kind==EX_REF||e->kind==EX_CALL) resolve_short_form(e,env);
    contextual_fixed(e,expected);
    if(e->kind==EX_FIXED) {
        if(bit_arity(e->name)) {
            Type a=check_expr(e->left,env,depth+1);
            Type b=e->right?check_expr(e->right,env,depth+1):TY_NONE;
#ifdef OMNIS_BOOTSTRAP_BIND
            if(width_contracts) return e->type=checked_bits(e,a,b);
#endif
            return e->type=bit_type(e,a,b);
        }
        Type dst=e->annotation;
        enum { CONVERSION_PLAIN, CONVERSION_LITERAL, CONVERSION_CHECKED } form=CONVERSION_PLAIN;
        if(e->right) {
            require_type(dst,check_expr_as(e->left,env,depth+1,dst));
            require_type(dst,check_expr_as(e->right,env,depth+1,dst));
        } else {
            Type input=check_expr(e->left,env,depth+1);
#ifdef OMNIS_BOOTSTRAP_BIND
            if(width_contracts) {
                ++conversion_checks;
                switch(om_fixed_conversion(e->name,width_family(input))) {
                    case OM_CONVERT_INVALID: om_fail("E_TYPE","정수 사이에서만 폭을 바꿀 수 있습니다.");
                    case OM_CONVERT_LITERAL: form=CONVERSION_LITERAL; break;
                    case OM_CONVERT_CHECKED: form=CONVERSION_CHECKED; break;
                    case OM_CONVERT_TARGET: break;
                }
            } else
#endif
            {
                if(!fixed(input)&&(input!=TY_INTEGER||equal(e->name,"widen")))
                    om_fail("E_TYPE","정수 사이에서만 폭을 바꿀 수 있습니다.");
                if(equal(e->name,"of")) form=CONVERSION_LITERAL;
                else if(equal(e->name,"checked")) form=CONVERSION_CHECKED;
            }
            if(form==CONVERSION_LITERAL) {
#ifdef OMNIS_BOOTSTRAP_BIND
                if(width_contracts) checked_fixed_literal(e->left,dst); else
#endif
                fixed_literal(e->left,dst);
                if(dst==expected&&e->literal_head) {
                    Token *tokens=e->literal_head; int k=e->slot;
                    for(int j=0;j<k;j++) tokens[j].inferable=1;
                    /* Leave grouping around a sign or nested expression. */
                    if(tokens[k+1].kind==T_NUMBER&&punctuation(tokens+k+2,")"))
                        tokens[k].inferable=tokens[k+2].inferable=1;
                }
            }
        }
        return e->type=form==CONVERSION_CHECKED?compound_type(F_RESULT,dst,TY_TEXT):dst;
    }
    if(e->kind==EX_VALUE) return e->type=e->value.type;
    if(e->kind==EX_LIST) return e->type=check_list(e,env,depth,expected);
    if(e->kind==EX_RECORD||e->kind==EX_COPY) {
        Node *record=e->ref.declaration;
        if(e->kind==EX_COPY) {
            Type base=check_expr(e->left,env,depth+1);
            if(types[base].family!=F_RECORD) om_fail("E_TYPE","묶음.복사의 첫 인자는 묶음 값이어야 합니다.");
            record=record_decls[base];
        }
        require_construct(env->fn?env->fn->node:NULL,record);
        unsigned char *seen=om_alloc((size_t)record->slot+1);
        for(int i=0;i<e->argc;++i) {
            if(!e->arguments[i].name) require_assignment(0,NULL,0,0);
            Node *f=record_field(record,e->arguments[i].name,&e->arguments[i].site);
            require_assignment(0,f,1,seen[f->slot]);
            seen[f->slot]=1; e->arguments[i].slot=f->slot;
            check_contract(f,e->arguments[i].value,env,depth+1);
        }
        require_completion(record,e->kind==EX_COPY,seen);
        return e->type=record->record_type;
    }
    if(e->kind==EX_FIELD) {
        Type subject=check_expr(e->left,env,depth+1);
        if(types[subject].family!=F_RECORD) om_fail("E_TYPE","칸을 읽으려면 묶음 값이 필요합니다.");
#ifdef OMNIS_APP_INPUTS
        const char *name=env->fn?instance_field(env->fn->node,subject,e->name,e->ref.id):e->name;
        Node *f=record_field(record_decls[subject],name,&e->ref);
#else
        Node *f=record_field(record_decls[subject],e->name,&e->ref);
#endif
        e->slot=f->slot; return e->type=f->declared;
    }
    if(e->kind==EX_LENGTH||e->kind==EX_AT||e->kind==EX_APPEND||e->kind==EX_REPLACE) {
        Type hint=TY_NONE;
        Expr *item=e->kind==EX_REPLACE?e->elements:e->right;
        if(e->kind!=EX_LENGTH) switch(context_source(e,expected)) {
            case OM_OPTION_ELEMENT:
                if(e->kind!=EX_AT||types[expected].family!=F_OPTION) invalid_context();
                hint=compound_type(F_LIST,types[expected].first,TY_NONE);
                note_context(e,expected,"option-element"); break;
            case OM_OPTION_LIST:
                if(e->kind!=EX_REPLACE||types[expected].family!=F_OPTION||types[types[expected].first].family!=F_LIST) invalid_context();
                hint=types[expected].first; note_context(e,expected,"option-list"); break;
            case OM_EXPECTED:
                if(e->kind!=EX_APPEND||types[expected].family!=F_LIST) invalid_context();
                hint=expected; note_context(e,expected,"expected"); break;
            case OM_ITEM_OR_COLLECTION:
                if(e->kind!=EX_APPEND && e->kind!=EX_REPLACE) invalid_context();
                if(needs_context(e->left,env,depth+1)) {
                    hint=compound_type(F_LIST,check_expr(item,env,depth+1),TY_NONE);
                    note_context(e,expected,"item");
                } else { note_context(e,expected,"collection"); }
                break;
            case OM_COLLECTION: note_context(e,expected,"collection"); break;
            default: invalid_context();
        }
        Type list=check_expr_as(e->left,env,depth+1,hint);
        if(types[list].family!=F_LIST) om_fail("E_TYPE","목록 값이 필요합니다.");
        if(e->kind==EX_LENGTH) return e->type=TY_INTEGER;
        Type element=types[list].first;
        if(e->kind==EX_AT) {
            require_value(TY_INTEGER,check_expr(e->right,env,depth+1),e->right);
            return e->type=compound_type(F_OPTION,element,TY_NONE);
        }
        if(e->kind==EX_REPLACE) require_value(TY_INTEGER,check_expr(e->right,env,depth+1),e->right);
        require_value(element,item->type?item->type:check_expr_as(item,env,depth+1,element),item);
        return e->type=e->kind==EX_REPLACE?compound_type(F_OPTION,list,TY_NONE):list;
    }
    if(e->kind==EX_VARIANT) {
        Family family=variants[e->tag].family;
        Type type=TY_NONE;
        switch(context_source(e,expected)) {
            case OM_ANNOTATION:
                if(!e->annotation||run_types()[e->annotation].family!=family) invalid_context();
                type=e->annotation; note_context(e,expected,"annotation"); break;
            case OM_EXPECTED:
                if(!expected||run_types()[expected].family!=family) invalid_context();
                type=expected; note_context(e,expected,"expected"); break;
            case OM_PAYLOAD:
                if((e->tag!=V_SOME&&e->tag!=V_CONFIRMED)||!e->left) invalid_context();
                note_context(e,expected,"payload"); break;
            case OM_MISSING: om_fail("E_TYPE","갈래의 전체 자료형이 필요합니다. 선언에 종류를 쓰거나 값 앞에 종류를 붙이세요.");
            default: invalid_context();
        }
        if(type) {
            Type payload=payload_type(type,e->tag);
            if(payload) require_value(payload,check_expr_as(e->left,env,depth+1,payload),e->left);
        } else {
            type=compound_type(family,check_expr(e->left,env,depth+1),TY_NONE);
        }
        return e->type=type;
    }
    if(e->kind==EX_REF) { Binding *b=lookup(env,e->name,&e->ref,0); e->slot=b->slot; return e->type=b->type; }
    if(e->kind==EX_PROPAGATE) {
        Type enclosing=env->fn->result;
#ifdef OMNIS_TYPE_ORIGINS
        active_type_frame->propagation_owner=env->fn;
#endif
        if(types[enclosing].family!=F_RESULT) {
            om_fail("E_TYPE","전파를 사용하는 함수는 결과를 반환해야 합니다.");
        }
        Type hint=expected?compound_type(F_RESULT,expected,types[enclosing].second):TY_NONE;
        Type operand=check_expr_as(e->left,env,depth+1,hint);
        if(types[operand].family!=F_RESULT||types[operand].second!=types[enclosing].second) {
            if(types[operand].family!=F_RESULT) om_fail("E_TYPE","전파에는 성공과 실패를 담은 결과 값이 필요합니다.");
            om_fail("E_TYPE","전파할 결과의 실패 종류가 함수의 실패 종류와 일치해야 합니다.");
        }
        return e->type=types[operand].first;
    }
    if(e->kind==EX_CALL) {
        Node *owner=env->fn->node;
#ifdef OMNIS_APP_INPUTS
        InstanceTarget target;
        if(instance_function(owner,e->name,&target)) {
            if(e->qualifier||e->ref.id||has_own_function(owner,e->name))
                om_fail("E_INPUT_BINDING","함수 빈칸과 모듈·고정 번호·같은 이름의 선언이 겹칩니다: %s",e->name);
            e->fn=function_index(target.name,NULL,target.module,owner->unit);
        } else
#endif
            e->fn=function_index(e->name,e->ref.id,e->qualifier?e->qualifier:owner->module,owner->unit);
        Function *f=&functions[e->fn];
        check_access(owner,f->node);
        e->ref.declaration=f->node;
        require_arity(f,e->argc);
        unsigned seen=0;
        for(int i=0;i<e->argc;++i) {
            int dest=argument_slot(f,&e->arguments[i]);
            require_assignment(1,f->inputs[dest],e->arguments[i].name!=NULL,!!(seen&(1u<<dest)));
            seen|=1u<<dest; e->arguments[i].slot=dest; e->arguments[i].site.declaration=f->inputs[dest];
            check_contract(f->inputs[dest],e->arguments[i].value,env,depth+1);
        }
        return e->type=f->result;
    }
    Type a,b;
    check_operands(e,env,depth+1,&a,&b);
    task_run->site.line=e->line;
#ifdef OMNIS_BOOTSTRAP_BIND
    if(operator_contracts) return e->type=checked_operator(e,a,b);
#endif
    if(e->kind==EX_UNARY) {
        if(equal(e->name,"not")) { require_type(TY_LOGIC,a); return e->type=a; }
        if(fixed(a)) return e->type=equal(e->name,"-")?compound_type(F_RESULT,a,TY_TEXT):a;
        if(!numeric(a)) om_fail("E_TYPE","부호는 수에 붙입니다.");
        return e->type=a;
    }
    if(fixed(a)||fixed(b)) {
        if(a!=b) om_fail("E_TYPE","폭과 부호를 맞추거나 정수.넓히기로 변환하세요.");
        if(e->kind==EX_BINARY&&fixed_math(e->name)) return e->type=compound_type(F_RESULT,a,TY_TEXT);
        if(e->kind==EX_BINARY&&precedence(e->name)==30) return e->type=TY_BOOLEAN;
        om_fail("E_TYPE","고정 폭 정수에는 합·차·곱과 비교를 사용할 수 있습니다.");
    }
    if(e->kind==EX_STRUCTURE_EQUAL) {
        if(types[a].family!=F_OBSERVATION||a!=b) om_fail("E_TYPE","구조같음에는 같은 종류의 관측 값 두 개가 필요합니다.");
        return e->type=TY_BOOLEAN;
    }
    int prec=precedence(e->name);
    if(prec==10||prec==20) { require_type(TY_LOGIC,a); require_type(TY_LOGIC,b); return e->type=(a==TY_LOGIC||b==TY_LOGIC)?TY_LOGIC:TY_BOOLEAN; }
    if(prec==30) {
        if(!(numeric(a)&&numeric(b)) && !((a==b||(truth_type(a)&&truth_type(b)))&&(equal(e->name,"=")||equal(e->name,"!="))))
            om_fail("E_TYPE","이 두 종류는 해당 방식으로 비교할 수 없습니다.");
        return e->type=(equality_may_be_unknown(a)||equality_may_be_unknown(b))?TY_LOGIC:TY_BOOLEAN;
    }
    if(!numeric(a)||!numeric(b)) om_fail("E_TYPE","산술 연산에는 수가 필요합니다.");
    if(equal(e->name,"%")) { require_type(TY_INTEGER,a); require_type(TY_INTEGER,b); return e->type=TY_INTEGER; }
    if(equal(e->name,"^")) {
        require_type(TY_INTEGER,b);
        /* A runtime exponent may be negative, so its result type is rational. */
        if(a==TY_INTEGER && e->right->kind==EX_VALUE && e->right->value.number.sign>=0) return e->type=TY_INTEGER;
        return e->type=TY_RATIONAL;
    }
    return e->type=(equal(e->name,"/")||a==TY_RATIONAL||b==TY_RATIONAL)?TY_RATIONAL:TY_INTEGER;
}
static int check_body(Node *n,Environment *env);
