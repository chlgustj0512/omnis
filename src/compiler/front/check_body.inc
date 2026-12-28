/* An opt-in editor query snapshots the same lexical bindings the type checker
   will use in this statement, before an initializer introduces its own name. */
static const char *context_selector;
static Binding *context_bindings;
static int context_count;
#include "case_plans.inc"
static int check_match(Node *n,Environment *env) {
    Type subject=check_expr(n->expr,env,0);
    if((types[subject].family<F_OPTION||types[subject].family>F_RESULT)&&types[subject].family!=F_TASK_REASON) om_fail("E_TYPE","대조할 선택·관측·결과 값이 필요합니다.");
    n->cases=om_alloc(sizeof(*n->cases));
    int saved=env->count,all_return=1;
    for(Node *b=n->child;b;b=b->next) {
        location(b);
        if(b->kind!=K_CASE) om_fail("E_PATTERN","대조의 자식은 경우여야 합니다.");
        register_pattern(b,n->cases,subject,env);
        if(!check_body(b->child,env)) all_return=0;
        env->count=saved;
    }
    location(n);
    require_coverage(n->cases,subject);
    return all_return;
}
#include "control_paths.inc"
static Node *enclosing_loop(Node *node) {
    for(Node *p=node->parent;p;p=p->parent) if(p->kind==K_LOOP) return p;
    return NULL;
}
static void resolve_jump(Node *n) {
    Node *target=enclosing_loop(n);
    while(target) {
        if(n->target_site.id ? target->id && equal(target->id,n->target_site.id) :
           !n->target || equal(n->target,target->path_text)) break;
        target=enclosing_loop(target);
    }
    if(!target) om_fail("E_LOOP","중단·건너뜀 대상은 이 문장을 감싸는 반복이어야 합니다.");
    n->target_site.declaration=target;
    if(n->kind==K_BREAK) target->has_break=1; else target->has_continue=1;
}
static int check_body(Node *n,Environment *env) {
    int ended=0;
    for(;n;n=n->next) {
        location(n);
#ifdef OMNIS_BOOTSTRAP_NATIVE
        env->site=n;
#endif
        if(context_selector&&!n->unit&&(equal(context_selector,n->path_text)||(n->id&&!_stricmp(context_selector,n->id)))) {
            context_count=env->count;
            context_bindings=om_alloc(sizeof(Binding)*(size_t)(context_count+1));
            if(context_count) memcpy(context_bindings,env->bindings,sizeof(Binding)*(size_t)context_count);
        }
        if(ended) (void)closes_statement(n,1,0);
        int open=0;
        if(n->kind!=K_IF && n->kind!=K_MATCH && n->kind!=K_LOOP && n->child) om_fail("E_STRUCTURE","이 문장은 자식을 가질 수 없습니다.");
        switch(n->kind) {
            case K_CONST: case K_VAR: {
                Type t=check_expr_as(n->expr,env,0,n->declared);
                if(n->declared) { require_value(n->declared,t,n->expr); t=n->declared; }
                bind(env,n,t,n->kind==K_VAR); break;
            }
            case K_SET: {
                Binding *b=lookup(env,n->target,&n->target_site,1);
                n->slot=b->slot; n->declared=b->type;
                require_value(b->type,check_expr_as(n->expr,env,0,b->type),n->expr); break;
            }
            case K_RETURN: check_contract(output_declaration(env->fn),n->expr,env,0); break;
            case K_MATCH: open=!check_match(n,env); break;
            case K_BREAK: case K_CONTINUE: resolve_jump(n); break;
            case K_LOOP: {
                int saved=env->count;
                n->has_break=n->has_continue=0;
                if(n->mode==LOOP_EACH) {
                    Type list=check_expr(n->expr,env,0);
                    if(!sequence_type(list)) om_fail("E_TYPE","각각 반복에는 목록 또는 배열이 필요합니다.");
                    bind(env,n,types[list].first,0);
                } else if(n->mode!=LOOP_FOREVER) {
                    require_type(n->mode==LOOP_TIMES?TY_INTEGER:TY_BOOLEAN,check_expr(n->expr,env,0));
                }
                int body_returns=check_body(n->child,env); env->count=saved;
                open=!closes_loop(n,body_returns);
                break;
            }
            case K_CALL: {
                if(n->expr->kind!=EX_CALL) om_fail("E_STRUCTURE","호출 문장에는 함수 호출식이 필요합니다.");
                Type output=check_expr(n->expr,env,0);
                if(n->expr->kind!=EX_CALL) om_fail("E_STRUCTURE","전파한 성공값의 사용 위치를 지정하세요.");
                if(carries_result(output))
                    om_fail("E_UNHANDLED","성공·실패 결과를 반환하거나 대조에서 처리하세요.");
                break;
            }
            case K_IF: {
                Type condition=check_expr(n->expr,env,0); require_type(TY_LOGIC,condition);
                require_arms(n,condition==TY_LOGIC);
                int saved=env->count;
                for(Node *b=n->child;b;b=b->next) {
                    if(!check_body(b->child,env)) open=1;
                    env->count=saved;
                }
                break;
            }
            default: om_fail("E_STRUCTURE","함수 본문에서 사용할 수 없는 문장입니다.");
        }
        ended=closes_statement(n,0,open);
    }
    return ended;
}
static Node *body_start(Function *f) {
    Node *n=f->node->child;
    while(n&&(n->kind==K_INPUT||n->kind==K_OUTPUT)) n=n->next;
    return n;
}
#include "result_flow.inc"
#ifdef OMNIS_BOOTSTRAP_NATIVE
/* Count completed semantic passes, including repeat visits during linking.
   This is independent of code generation cache hits. */
static unsigned long long checked_documents,checked_statements,checked_functions,body_checks;
#endif
static void check_document(void) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    begin_root_check();
#ifdef OM_REUSE_LIBRARY
    if(collecting_units && steps!=unit_parse_steps) unit_replayable=0;
#endif
#endif
#ifdef OMNIS_APP_INPUTS
    check_instances(0);
#endif
    prepare_record_types();
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(rejected_source) {
        source_name=rejected_source; current_path="-"; current_line=rejected_layout.line;
        om_fail(rejected_layout.code,"원문 판독기가 바이트 %d에서 문장 구조를 거부했습니다.",rejected_layout.offset);
    }
    if(rejected_word) {
        location(rejected_word);
        current_line+=word_failure.error_line-1;
        om_fail(word_failure.error,"옴니스가 문장의 낱말, 선언 이름 또는 속성을 거부했습니다.");
    }
#endif
    Allocation *before_ids=allocations; size_t bytes_before_ids=allocated;
    DocumentIds ids={0};
    for(int i=0;i<node_count;++i) if(nodes[i]->id) {
        location(nodes[i]);
        if(!document_unique(&ids,node_count,nodes[i]->id))
            om_fail("E_ID","문장 고정 번호가 중복됩니다: %s",nodes[i]->id);
    }
    release_since(before_ids,bytes_before_ids);
    /* Keep pointers stable during checking and lowering. Each function must
       be a distinct root of this already bounded document. */
    int capacity=0;
    for(Node *n=roots;n;n=n->next) if(n->kind==K_FUNCTION) ++capacity;
    functions=om_alloc((size_t)capacity*sizeof(*functions));
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_roots && capacity>MAX_NODES)
        function_roots.member_links=om_alloc((size_t)capacity*ROOT_KEYS*sizeof(int));
#endif
    for(Node *n=roots;n;n=n->next) {
        location(n);
        if(n->kind==K_RECORD) continue;
        if(n->kind!=K_FUNCTION) om_fail("E_STRUCTURE","최상위 문장은 함수 또는 묶음이어야 합니다.");
        if(find_record(n->name,NULL,n->module,n->unit)) om_fail("E_NAME","함수와 묶음의 이름이 겹칩니다: %s",n->name);
        if(has_own_function(n,n->name)) om_fail("E_NAME","함수 이름이 중복됩니다: %s",n->name);
        if(function_count>=capacity) om_fail("E_STRUCTURE","함수 선언 수가 문서와 다릅니다.");
        Function *f=&functions[function_count++]; f->node=n; f->name=n->name;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        if(indexed_roots) index_root(&function_roots,n,function_count-1);
#endif
        int stage=0;
        for(Node *c=n->child;c;c=c->next) {
            location(c);
            if(c->kind==K_INPUT||c->kind==K_OUTPUT) check_type_access(n,c->declared,1);
            if(c->kind==K_INPUT) {
                if(stage) om_fail("E_STRUCTURE","입력 선언은 출력과 본문보다 앞에 있어야 합니다.");
                if(c->child) om_fail("E_STRUCTURE","입력에 자식을 둘 수 없습니다.");
                if(f->params==MAX_PARAMS) om_fail("E_RESOURCE","함수 입력 한도를 넘었습니다.");
                f->inputs[f->params++]=c;
            } else if(c->kind==K_OUTPUT) {
                if(stage||c->child) om_fail("E_STRUCTURE","출력은 본문 앞에 한 번 선언합니다.");
                stage=1; f->result=c->declared;
            } else {
                if(!stage) om_fail("E_STRUCTURE","본문 앞에 출력 종류가 필요합니다."); stage=2;
            }
        }
        location(n); if(!f->result) om_fail("E_STRUCTURE","함수의 출력 종류가 필요합니다.");
    }
    if(!roots) om_fail("E_STRUCTURE","문서에 선언이 없습니다.");
#ifdef OMNIS_BOOTSTRAP_NATIVE
#ifdef OM_REUSE_LIBRARY
    if(collecting_units) declared_types=type_count;
#endif
    begin_member_check();
    begin_fill_check();
    begin_path_check();
    begin_case_check();
    begin_result_check();
    begin_collection_check();
    begin_record_results();
    begin_stages();
#endif
    /* Reuse scratch space, never name resolution, between functions. */
    Environment env={0};
    for(int i=0;i<function_count;++i) {
#ifdef OM_REUSE_LIBRARY
        /* Flow analysis charges loop visits to the executable budget and
           checks result ownership against the final record layouts. */
        if(unit_body(i)) { check_result_flow(&functions[i]); continue; }
        unsigned long before=steps;
#endif
#ifdef OMNIS_BOOTSTRAP_NATIVE
        ++body_checks;
#endif
        Function *f=&functions[i]; env.fn=f; env.count=0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        env.known=0; env.site=NULL;
#endif
        for(int j=0;j<f->params;++j) { location(f->inputs[j]); bind(&env,f->inputs[j],f->inputs[j]->declared,0); }
        if(!check_body(body_start(f),&env)) { location(f->node); om_fail("E_RETURN","모든 경로에서 값을 반환해야 합니다."); }
#ifdef OM_REUSE_LIBRARY
        if(collecting_units && steps!=before) unit_replayable=0;
#endif
        check_result_flow(f);
    }
#ifdef OMNIS_BOOTSTRAP_NATIVE
#ifdef OMNIS_APP_INPUTS
    check_instances(1);
#endif
    ++checked_documents;
    checked_statements+=(unsigned)node_count;
    checked_functions+=(unsigned)function_count;
    stage_enabled=split_enabled=collections_enabled=results_enabled=cases_enabled=path_enabled=planned_fills=indexed_members=indexed_roots=0;
#endif
}
