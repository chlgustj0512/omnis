#include "result_owners.inc"
#include "staged_results.inc"
#include "result_rules.inc"
#include "record_results.inc"
/* Returns whether the expression hands an obligation to its caller. A
   structural comparison only inspects a stored value. A function argument
   passes the obligation to the checked parameter of the receiving function. */
static int result_value(Expr *e,ResultFlow *flow,int consume,const StageSite *staged,ResultFields *fields);
static int result_expression(Expr *e,ResultFlow *flow,int consume,const StageSite *staged) {
    return result_value(e,flow,consume,staged,NULL);
}
/* Direct field reads remain attached to their owning local. */
static Node *result_place(Expr *e,int *offset) {
    *offset=0;
    while(e->kind==EX_FIELD) {
        if(!e->ref.declaration) om_fail("E_INTERNAL","읽을 칸 선언이 연결되지 않았습니다.");
        *offset+=e->ref.declaration->field_offset;
        e=e->left;
    }
    if(e->kind!=EX_REF) return NULL;
    if(!e->ref.declaration) om_fail("E_INTERNAL","읽을 값 선언이 연결되지 않았습니다.");
    return e->ref.declaration;
}
#include "collection_rules.inc"
static int result_scalar_expression(Expr *e,ResultFlow *flow,int consume,const StageSite *staged) {
    switch(e->kind) {
        case EX_VALUE: return 0;
        case EX_LIST: {
            int pending=0,index=0;
            StageSite here={.expression=e};
            const StageSite *waiting=staged;
            for(Expr *item=e->elements;item;item=item->next_element,++index) {
                here.next=index;
                int owes=result_expression(item,flow,consume,waiting);
                waiting=stage_after(&here,waiting,ST_ELEMENT,index,owes);
                pending|=owes;
            }
            return pending;
        }
        case EX_ARRAY_OP: case EX_AT: case EX_LENGTH:
            return collection_read(e,flow,consume,staged);
        case EX_APPEND: {
            int left=result_expression(e->left,flow,consume,staged);
            StageSite here={.expression=e,.next=1};
            const StageSite *waiting=stage_after(&here,staged,ST_ELEMENT,0,left);
            int right=result_expression(e->right,flow,consume,waiting);
            return left||right;
        }
        case EX_REPLACE: return collection_replace(e,flow,consume,staged);
        case EX_TEXT_TAKE: case EX_TEXT_REPLACE:
            result_expression(e->left,flow,0,staged);
            result_expression(e->right,flow,0,staged);
            result_expression(e->elements,flow,0,staged);
            return carries_result(e->type);
        case EX_REF: case EX_FIELD: case EX_RECORD: case EX_COPY: break;
        case EX_VARIANT: {
            int inner=e->left && result_expression(e->left,flow,consume,staged);
            return inner || variants[e->tag].family==F_RESULT;
        }
        case EX_PROPAGATE:
            result_expression(e->left,flow,1,staged);
            if(e->left->kind!=EX_VARIANT||e->left->tag!=V_OK) check_leaving(flow,RF_PROPAGATE,staged,NULL,NULL);
            return carries_result(e->type);
        case EX_CLEANUP: case EX_SCOPE: case EX_START: {
            /* Admission can fail before the callee observes any arguments.
               Keep obligations attached to named owners. A temporary result
               would have no owner on the refusal path. */
            Expr *call=e->left;
            for(int j=0;j<call->argc;j++) {
                Expr *arg=call->arguments[j].value;
                int offset;
                int owes=result_expression(arg,flow,0,staged);
                int stored=owes && result_place(arg,&offset)!=NULL;
                if(stage_decision(ST_ADMIT,staged!=NULL,owes,stored)==ST_REJECT) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
                    if(explain_results)
                        om_fail("E_UNHANDLED","'%s' 작업의 %d번째 입력 '%s'에 임시 결과가 있습니다. 접수가 거절되어도 확인할 수 있도록 먼저 보관하세요.",
                                call->ref.declaration->name,j+1,call->arguments[j].site.declaration->name);
#endif
                    om_fail("E_UNHANDLED","작업 접수가 실패해도 입력 결과를 처리할 수 있게 먼저 결과를 보관하거나 대조하세요.");
                }
            }
            if(e->right) result_expression(e->right,flow,0,staged);
            return 1;
        }
        case EX_FILE_CODE: case EX_FILE_OS_CODE:
            result_expression(e->left,flow,0,staged); return 0;
        case EX_CHANNEL:
            if(e->left) result_expression(e->left,flow,0,staged);
            if(e->right) result_expression(e->right,flow,0,staged);
            return carries_result(e->type);
        case EX_FILE_RECEIVE: return 1;
        case EX_FILE_OPEN: case EX_FILE_BYTE: case EX_FILE_MOVE: case EX_FILE_CHUNK:
            result_expression(e->left,flow,0,staged);
            if(e->right) result_expression(e->right,flow,0,staged);
            if(e->elements) result_expression(e->elements,flow,0,staged);
            return 1;
        case EX_IS_CLEANUP: case EX_CHILD_FAILED: case EX_ISSUES: case EX_REASON: case EX_ISSUE_ID:
        case EX_WAIT: case EX_CANCEL: case EX_CANCELLED:
            result_expression(e->left,flow,0,staged); return carries_result(e->type);
        case EX_CALL: {
            StageSite here={.expression=e};
            const StageSite *waiting=staged;
            for(int i=0;i<e->argc;++i) {
                here.next=i;
                int owes=result_expression(e->arguments[i].value,flow,1,waiting);
                waiting=stage_after(&here,waiting,ST_CALL,i,owes);
            }
            return carries_result(e->type);
        }
        case EX_TEXT_LENGTH: case EX_TEXT_AT: case EX_TEXT_FIND: case EX_TEXT_JOIN: case EX_TEXT_DECODE: case EX_TEXT_NUMBER:
        case EX_CHUNK_LENGTH: case EX_CHUNK_AT: case EX_FIXED: case EX_UNARY:
            result_expression(e->left,flow,0,staged);
            if(e->right) result_expression(e->right,flow,0,staged);
            return carries_result(e->type);
        case EX_STRUCTURE_EQUAL:
            result_expression(e->left,flow,0,staged); result_expression(e->right,flow,0,staged); return 0;
        case EX_BINARY: {
            result_expression(e->left,flow,0,staged);
            if(equal(e->name,"and")||equal(e->name,"or")) {
                if(e->left->kind==EX_VALUE) {
                    int skip=e->left->value.boolean==(equal(e->name,"or")?LOGIC_TRUE:LOGIC_FALSE);
                    if(!skip) result_expression(e->right,flow,0,staged);
                } else {
                    ResultFlow evaluated=fork_results(flow);
                    result_expression(e->right,&evaluated,0,staged);
                    merge_paths(flow,&evaluated); recycle_results(&evaluated);
                }
            } else result_expression(e->right,flow,0,staged);
            return carries_result(e->type);
        }
    }
    om_fail("E_INTERNAL","결과 검사에서 식 종류를 확인할 수 없습니다.");
}
static int result_value(Expr *e,ResultFlow *flow,int consume,const StageSite *staged,ResultFields *fields) {
    int width=traits[e->type].width;
    if(width>OM_RESULT_FIELDS) om_fail("E_RESOURCE","이 묶음에서 추적할 결과 칸 수가 한도를 넘습니다.");
    if(fields) memset(fields,0,sizeof(*fields));
    if(e->kind==EX_RECORD||e->kind==EX_COPY) {
        int pending=0;
        StageSite here={.expression=e};
        const StageSite *waiting=staged;
        ResultFields inherited;
        if(e->kind==EX_COPY) {
            if(!fields) fields=&inherited;
            pending=result_value(e->left,flow,consume,staged,fields);
            waiting=stage_after(&here,waiting,ST_ASSEMBLE,-1,pending);
        }
        for(int i=0;i<e->argc;++i) {
            Node *field=e->arguments[i].site.declaration;
            int start=field->field_offset,part_width=traits[field->declared].width;
            if(e->kind==EX_COPY && split_region(REC_OVERWRITE,fields->bits,width,start,part_width,NULL)<0)
                om_fail("E_UNHANDLED","복사할 때 '%s' 칸의 이전 결과가 사라집니다. 그 결과를 먼저 처리하세요.",field->name);
            ResultFields part;
            here.next=i;
            int owes=result_value(e->arguments[i].value,flow,consume,waiting,fields?&part:NULL);
            waiting=stage_after(&here,waiting,ST_ASSEMBLE,i,owes);
            if(owes) {
                pending=1;
                if(fields) for(int j=0;j*64<part_width;++j)
                    put_result_word(fields,start+j*64,part.bits[j]);
            }
        }
        return pending;
    }
    if(e->kind==EX_REF||e->kind==EX_FIELD) {
        int offset;
        Node *owner=result_place(e,&offset);
        if(owner) {
            if(!width) return 0;
            ResultFields *held=pending_fields(flow,owner,0);
            if(!held) return 0;
            int passed;
            if(e->kind==EX_REF && types[e->type].family!=F_RECORD && width==1) {
                passed=1;
                if(fields) fields->bits[0]=1;
                if(consume) held->bits[0]=change_obligations(held->bits[0],1,0);
            } else {
                passed=split_region(consume?REC_MOVE:REC_PEEK,held->bits,traits[owner->binding_type].width,
                                    offset,width,fields);
            }
            if(consume) forget_handled(flow,owner,held);
            return passed;
        }
        ResultFields source;
        result_value(e->left,flow,consume,staged,&source);
        int pending=split_region(REC_EXTRACT,source.bits,traits[e->left->type].width,
                                 e->ref.declaration->field_offset,width,fields);
        if(pending<0) om_fail("E_UNHANDLED","꺼내지 않은 칸에 결과가 남습니다. 묶음을 먼저 저장하세요.");
        return pending;
    }
    int pending=result_scalar_expression(e,flow,consume,staged);
    if(fields&&pending) for(int i=0;i*64<width;++i) {
        int left=width-i*64;
        fields->bits[i]=low_bits(left>64?64:(unsigned)left);
    }
    return pending;
}
static void bind_obligation(ResultFlow *flow,Node *declaration,int pending,const ResultFields *fields) {
    int width=traits[declaration->binding_type].width;
    if(!width || (fields?!first_result_word(fields):!pending)) return;
    ResultFields *held=pending_fields(flow,declaration,1);
    if(first_result_word(held)) om_fail("E_INTERNAL","처리하지 않은 결과에 새 결과를 배정했습니다.");
    for(int i=0;i*64<width;++i) {
        int left=width-i*64;
        uint64_t mask=fields?fields->bits[i]:low_bits(left>64?64:(unsigned)left);
        held->bits[i]=change_obligations(0,mask,1);
    }
}
static int result_body(Node *start,ResultFlow *flow);
static void collect_path(ResultFlow *paths,int *has_path,const ResultFlow *flow) {
    if(*has_path) merge_paths(paths,flow);
    else { recycle_results(paths); *paths=fork_results(flow); }
    *has_path=1;
}
static void result_jump(Node *jump,ResultFlow *flow) {
    LoopFlow *to=flow->loop;
    while(to && to->node!=jump->target_site.declaration) to=to->outer;
    if(!to) om_fail("E_INTERNAL","반복의 검사 경계를 찾을 수 없습니다.");
    int skip=jump->kind==K_CONTINUE;
    check_leaving(flow,skip?RF_CONTINUE:RF_BREAK,0,to,NULL);
    if(skip) collect_path(&to->continues,&to->has_continue,flow);
    else collect_path(&to->breaks,&to->has_break,flow);
}
/* Follow the first iteration separately (a literal list/count may be
   empty or a singleton). Subsequent loop entries converge by union. */
static int result_loop(Node *n,ResultFlow *flow) {
    int elements=0, guaranteed=n->first_iteration;
    unsigned iterations=UINT_MAX;
    if(n->mode==LOOP_EACH) {
        elements=result_expression(n->expr,flow,1,0);
        if(n->expr->kind==EX_LIST) iterations=n->expr->length;
    } else if(n->mode==LOOP_TIMES) {
        result_expression(n->expr,flow,0,0);
        if(n->expr->kind==EX_VALUE) num_bounded_unsigned(n->expr->value.number,UINT_MAX,&iterations);
    }
    if(!iterations) return 1;
    ResultFlow entry=fork_results(flow), exits={0};
    LoopFlow loop={.node=n,.outer=flow->loop,.base_tail=flow->pending_tail};
    int has_exit=!guaranteed && n->mode!=LOOP_WHILE;
    if(has_exit) exits=fork_results(flow);
    for(unsigned pass=0;pass<iterations;++pass) {
        om_tick();
        ResultFlow body=fork_results(&entry); body.loop=&loop;
        if(n->mode==LOOP_WHILE) {
            result_expression(n->expr,&body,0,0);
            if(!guaranteed) {
                collect_path(&exits,&has_exit,&body);
                if(n->expr->kind==EX_VALUE) { recycle_results(&body); break; }
            }
        }
        if(n->mode==LOOP_EACH) {
            loop.own_tail=elements && pass+1<iterations;
            body.pending_tail+=loop.own_tail;
            bind_obligation(&body,n,elements,NULL);
        }
        int falls_through=result_body(n->child,&body);
        if(loop.has_continue) {
            collect_path(&body,&falls_through,&loop.continues);
            recycle_results(&loop.continues); loop.has_continue=0;
        }
        if(!falls_through) { recycle_results(&body); break; }
        if(n->mode==LOOP_EACH) {
            location(n); check_leaving(&body,RF_SCOPE,0,NULL,n);
            body.pending_tail=flow->pending_tail;
        }
        if(n->mode==LOOP_EACH||n->mode==LOOP_TIMES) collect_path(&exits,&has_exit,&body);
        if(pass+1==iterations) { recycle_results(&body); break; }
        if(!pass) { recycle_results(&entry); entry=body; continue; }
        int changed=merge_paths(&entry,&body);
        recycle_results(&body);
        if(!changed) break;
    }
    recycle_results(&entry);
    if(loop.has_break) {
        collect_path(&exits,&has_exit,&loop.breaks);
        recycle_results(&loop.breaks);
    }
    if(has_exit) {
        exits.loop=flow->loop; exits.pending_tail=flow->pending_tail;
        recycle_results(flow); *flow=exits;
    }
    return has_exit;
}
static int result_body(Node *start,ResultFlow *flow) {
    for(Node *n=start;n;n=n->next) {
        location(n);
        switch(n->kind) {
            case K_CONST: case K_VAR: {
                ResultFields fields;
                result_value(n->expr,flow,1,0,&fields);
                bind_obligation(flow,n,0,&fields); break;
            }
            case K_SET: {
                ResultFields fields;
                result_value(n->expr,flow,1,0,&fields);
                Node *target=n->target_site.declaration;
                check_leaving(flow,RF_REPLACE,0,NULL,target);
                bind_obligation(flow,target,0,&fields); break;
            }
            case K_RETURN:
                result_expression(n->expr,flow,1,0); check_leaving(flow,RF_RETURN,0,NULL,NULL); return 0;
            case K_CALL:
                result_expression(n->expr,flow,1,0); break;
            case K_LOOP:
                if(!result_loop(n,flow)) return 0;
                break;
            case K_BREAK: case K_CONTINUE: result_jump(n,flow); return 0;
            case K_MATCH: case K_IF: {
                int subject=result_expression(n->expr,flow,n->kind==K_MATCH,0);
                ResultFlow joined={.pool=flow->pool,.pending_tail=flow->pending_tail,.loop=flow->loop}; int continues=0;
                for(Node *b=n->child;b;b=b->next) {
                    if(n->kind==K_IF && n->expr->kind==EX_VALUE) {
                        int value=n->expr->value.boolean;
                        Kind selected=value==LOGIC_UNKNOWN?K_UNKNOWN:value?K_THEN:K_ELSE;
                        if(b->kind!=selected) continue;
                    }
                    ResultFlow branch=fork_results(flow);
                    if(b->name) bind_obligation(&branch,b,subject&&carries_result(b->binding_type),NULL);
                    if(result_body(b->child,&branch)) {
                        if(b->name) { location(b); check_leaving(&branch,RF_SCOPE,0,NULL,b); }
                        merge_paths(&joined,&branch); continues=1;
                    }
                    recycle_results(&branch);
                }
                if(!continues) return 0;
                recycle_results(flow); *flow=joined; break;
            }
            default: om_fail("E_INTERNAL","결과 검사에서 본문 종류를 확인할 수 없습니다.");
        }
    }
    for(Node *n=start;n;n=n->next) if(n->kind==K_VAR||n->kind==K_CONST) {
        location(n); check_leaving(flow,RF_SCOPE,0,NULL,n);
    }
    return 1;
}
static void check_result_flow(Function *f) {
    Allocation *base=allocations; size_t bytes=allocated;
    ResultPool pool={0};
    ResultFlow flow={.pool=&pool};
    for(int i=0;i<f->params;++i)
        bind_obligation(&flow,f->inputs[i],carries_result(f->inputs[i]->declared),NULL);
    result_body(body_start(f),&flow);
    release_since(base,bytes);
}
