/* Check nominal leaves only. Each record's own fields are checked once,
   so mutually recursive types need no recursive expansion here. */
static void check_type_access(Node *owner,Type t,int exposed) {
    if(t<FIRST_COMPOUND) return;
    if(types[t].family==F_RECORD) {
        Node *to=record_decls[t];
        check_access(owner,to);
        if(exposed && owner->alias && owner->visibility==S_PUBLIC && !to->alias)
            om_fail("E_IMPORT","공개 자료형 '%s'의 모듈도 잠금 파일에 지정하세요.",to->name);
        if(exposed && owner->visibility>to->visibility)
            om_fail("E_VISIBILITY","'%s'의 공개 범위가 자료형 '%s'보다 넓습니다.",owner->name,to->name);
    } else {
        check_type_access(owner,types[t].first,exposed);
        check_type_access(owner,types[t].second,exposed);
    }
}
static int has_modules(void) {
    for(Node *n=roots;n;n=n->next) if(n->module) return 1;
    return 0;
}
#include "records.inc"
static int local_index(Environment *env,const char *name,const char *id,int writing) {
#ifdef OMNIS_BOOTSTRAP_BIND
#ifdef OM_WIDE_LOCALS
    /* Shadowing is forbidden. Filter out unrelated spellings before
       constructing the two argument lists for the Omnis rule. */
    const char *keys[1]; int writable[1],at=-1;
    for(int i=env->count;i--;) {
        Binding *b=env->bindings+i;
        const char *key=id?b->node->id:b->node->name;
        if(key && equal(key,id?id:name)) {
            keys[0]=key; writable[0]=b->mutable; at=i; break;
        }
    }
    ++local_queries; local_writes+=(unsigned)writing;
    int index=om_local_find(keys,writable,at>=0,id?id:name,writing);
    if(index==0) return at;
#else
    const char *keys[MAX_LOCALS]; int writable[MAX_LOCALS];
    for(int i=0;i<env->count;++i) {
        Node *decl=env->bindings[i].node;
        keys[i]=id?(decl->id?decl->id:""):decl->name;
        writable[i]=env->bindings[i].mutable;
    }
    ++local_queries; local_writes+=(unsigned)writing;
    int index=om_local_find(keys,writable,env->count,id?id:name,writing);
#endif
    if(index==OM_LOCAL_IMMUTABLE) om_fail("E_IMMUTABLE","상수나 입력은 바꿀 수 없습니다: %s",name);
    return index;
#else
    for(int i=env->count;i--;) if(matches_reference(env->bindings[i].node,name,id)) {
        if(writing && !env->bindings[i].mutable) om_fail("E_IMMUTABLE","상수나 입력은 바꿀 수 없습니다: %s",name);
        return i;
    }
    return -1;
#endif
}
#ifdef OMNIS_BOOTSTRAP_NATIVE
#include "../bootstrap/lower/local_names.inc"
#endif
static Binding *lookup(Environment *env,const char *name,Reference *ref,int writing) {
    int i;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(env->site && om_names_available()) i=resolved_local(env,name,ref->id,writing);
    else
#endif
    i=local_index(env,name,ref->id,writing);
    if(i>=0) {
        Binding *b=&env->bindings[i]; ref->declaration=b->node;
#if defined(OMNIS_BOOTSTRAP_BIND) && !defined(OMNIS_SOURCE_COMPILER)
        report_local_use(ref,b,writing);
#endif
        return b;
    }
    if(ref->id) om_fail("E_ID","이 위치에서 접근할 수 없는 고정 번호입니다: %s",ref->id);
    om_fail("E_NAME","선언되지 않은 이름입니다: %s",name);
}
#ifdef OM_WIDE_LOCALS
static void reserve_binding(Environment *env) {
    int used=env->fn->slots;
    if(used<env->capacity) return;
    if(used>=node_count) om_fail("E_BIND_PROFILE","지역 선언 수가 원문 문장 수보다 많습니다.");
    int size=used?2*used:16;
    if(size>node_count) size=node_count;
    Binding *next=om_alloc((size_t)size*sizeof(*next));
    if(env->count) memcpy(next,env->bindings,(size_t)env->count*sizeof(*next));
    env->bindings=next; env->capacity=size;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(om_names_available()) {
        Node **decl=om_alloc((size_t)size*sizeof(*decl));
        int *words=om_alloc(2*(size_t)size*sizeof(int));
        if(env->known) {
            memcpy(decl,env->declared,(size_t)env->known*sizeof(*decl));
            memcpy(words,env->words,(size_t)env->known*sizeof(int));
            memcpy(words+size,env->first_possible,(size_t)env->known*sizeof(int));
        }
        env->declared=decl; env->words=words; env->first_possible=words+size;
        env->candidates=om_alloc((size_t)size*sizeof(*env->candidates));
    }
#endif
}
#endif
static void bind(Environment *env,Node *n,Type type,int mutable) {
    if(local_index(env,n->name,NULL,0)>=0) om_fail("E_NAME","같은 이름을 다시 선언하거나 가릴 수 없습니다: %s",n->name);
#ifdef OM_WIDE_LOCALS
    reserve_binding(env);
    int width=traits[type].width;
    if(width>OM_RESULT_FIELDS)
        om_fail("E_RESOURCE","한 값에서 추적할 결과 칸 수가 한도를 넘습니다.");
#ifdef OMNIS_BOOTSTRAP_BIND
    /* The Omnis rule checks one independent field mask starting at zero.
       The declaration number, not a growing bit offset, identifies it. */
    OmLocalLayout layout;
    ++local_layouts;
    int limit=node_count>OM_RESULT_FIELDS?node_count:OM_RESULT_FIELDS;
    int state=om_local_layout(env->count,env->fn->slots,0,width,limit,&layout);
    if(state!=OM_LAYOUT_OK || env->count>=env->capacity ||
       layout.slot!=env->fn->slots || layout.next_slot!=layout.slot+1 ||
       layout.flow!=0 || layout.next_flow!=width)
        om_fail("E_BIND_PROFILE","지역 선언과 결과 칸의 배치가 다릅니다.");
    n->slot=layout.slot; env->fn->slots=layout.next_slot;
#else
    n->slot=env->fn->slots++;
#endif
#else
    /* The initial seed still binds into fixed-size declaration tables. */
#ifdef OMNIS_BOOTSTRAP_BIND
    OmLocalLayout layout;
    ++local_layouts;
    int state=om_local_layout(env->count,env->fn->slots,env->fn->flow_slots,traits[type].width,MAX_LOCALS,&layout);
    if(state==OM_LAYOUT_LOCALS) om_fail("E_RESOURCE","함수의 지역 이름 한도를 넘었습니다.");
    if(state==OM_LAYOUT_FLOW || layout.next_flow>MAX_LOCALS) om_fail("E_RESOURCE","함수에서 추적할 결과 칸 수가 한도를 넘습니다.");
    if(env->count>=MAX_LOCALS) om_fail("E_BIND_PROFILE","지역 선언 공간의 한도를 넘었습니다.");
    n->slot=layout.slot; n->flow_slot=layout.flow;
    env->fn->slots=layout.next_slot; env->fn->flow_slots=layout.next_flow;
#else
    if(env->count==MAX_LOCALS||env->fn->slots==MAX_LOCALS) om_fail("E_RESOURCE","함수의 지역 이름 한도를 넘었습니다.");
    n->slot=env->fn->slots++;
    n->flow_slot=env->fn->flow_slots;
    env->fn->flow_slots+=traits[type].width;
    if(env->fn->flow_slots>MAX_LOCALS) om_fail("E_RESOURCE","함수에서 추적할 결과 칸 수가 한도를 넘습니다.");
#endif
#endif
    n->binding_type=type;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(om_names_available()) remember_local(env,n);
#endif
    env->bindings[env->count++]=(Binding){n,type,n->slot,mutable};
}
static int function_index(const char *name,const char *id,const char *scope,int unit) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_roots) {
        int k=resolve_root(&function_roots,name,id,scope,unit,0);
        if(k>=0) return k;
    } else
#endif
    for(int i=0;i<function_count;++i) if(scoped_reference(functions[i].node,name,id,scope,unit)) return i;
    if(id) om_fail("E_ID","함수 고정 번호를 찾을 수 없습니다: %s",id);
    om_fail("E_NAME","선언되지 않은 함수입니다: %s",name);
}
static int has_own_function(Node *owner,const char *name) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_roots) return resolve_root(&function_roots,name,NULL,owner->module,owner->unit,1)>=0;
#endif
    for(int i=0;i<function_count;++i) if(functions[i].node->unit==owner->unit &&
        same_module(functions[i].node->module,owner->module) && equal(functions[i].name,name)) return 1;
    return 0;
}
static int argument_slot(Function *f,Argument *arg) {
    int dest=-1;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_members) dest=member_slot(f->node,arg->name,&arg->site,f->params);
    else
#endif
#ifdef OMNIS_BOOTSTRAP_BIND
    if(call_contracts) {
        const char *keys[MAX_PARAMS];
        for(int j=0;j<f->params;++j) keys[j]=arg->site.id?f->inputs[j]->id:f->inputs[j]->name;
        ++call_positions;
        dest=om_call_slot(keys,f->params,arg->site.id?arg->site.id:arg->name);
    } else
#endif
    if(arg->name) {
        for(int j=0;j<f->params;++j) if(matches_reference(f->inputs[j],arg->name,arg->site.id)) dest=j;
    } else if(f->params==1) dest=0;
    if(dest>=0) return dest;
    if(arg->site.id) om_fail("E_ID","이 함수의 입력 번호가 아닙니다.");
    if(arg->name) om_fail("E_ARGUMENT","알 수 없는 입력 이름입니다: %s",arg->name);
    om_fail("E_ARGUMENT","입력이 여러 개면 인자마다 이름을 써 주세요.");
}
static Type check_expr_as(Expr *e,Environment *env,int depth,Type expected);
static Type check_expr(Expr *e,Environment *env,int depth) { return check_expr_as(e,env,depth,TY_NONE); }
/* Preserve older programs that explicitly declared a function or variable
   with a built-in spelling. Identity-bound references always stay references. */
static void resolve_short_form(Expr *e,Environment *env) {
    if(e->kind==EX_CALL) {
        Node *owner=env->fn->node;
        Node *record=find_record(e->name,e->ref.id,e->qualifier?e->qualifier:owner->module,owner->unit);
#ifdef OMNIS_APP_INPUTS
        if(record&&instance_function(owner,e->name,NULL))
            om_fail("E_INPUT_BINDING","함수 빈칸과 묶음 생성자를 함께 지정할 수 없습니다: %s",e->name);
#endif
        if(record) { check_access(owner,record); e->kind=EX_RECORD; e->ref.declaration=record; return; }
    }
    if(!e->keyword_candidate||e->ref.id) return;
    const char *spelling=canonical(e->name);
    Variant tag=variant_word(spelling);
    if(!tag && !equal(spelling,"propagate")) return;
    if(e->kind==EX_REF) {
        if(tag!=V_NONE && tag!=V_UNCONFIRMED) return;
        if(local_index(env,e->name,NULL,0)>=0) return;
        if(tag==V_UNCONFIRMED) {
            e->kind=EX_VALUE; e->value.type=TY_LOGIC; e->value.boolean=LOGIC_UNKNOWN; return;
        }
        e->no_parentheses=1;
    } else {
        if(!env->data_only && has_own_function(env->fn->node,e->name)) return;
        int arity=tag==V_NONE?0:1;
        if(e->argc!=arity || (arity && e->arguments[0].name)) om_fail("E_ARGUMENT","%s 값의 인자는 %d개입니다.",e->name,arity);
        if(arity) e->left=e->arguments[0].value;
        e->argc=0;
    }
    e->kind=tag?EX_VARIANT:EX_PROPAGATE;
    e->tag=tag;
}
#ifdef OMNIS_BOOTSTRAP_BIND
static const char *context_form(Expr *e) {
    switch(e->kind) {
        case EX_LIST:return "list"; case EX_VARIANT:return "variant"; case EX_AT:return "at";
        case EX_PROPAGATE:return "propagate";
        case EX_APPEND:return "append"; case EX_REPLACE:return "replace"; default:return "other";
    }
}
static const char *context_tag(Expr *e) { return e->kind==EX_VARIANT?variants[e->tag].word:""; }
static void note_context(Expr *e,Type expected,const char *basis) {
    if(context_contracts) { e->context_basis=basis; e->context_expected=expected; }
}
#else
#define note_context(e,expected,basis) ((void)0)
#endif
static enum OmContextSearch context_search(Expr *e) {
#ifdef OMNIS_BOOTSTRAP_BIND
    if(context_contracts) {
        ++context_searches;
        return om_context_search(context_form(e),context_tag(e),e->annotation!=0);
    }
#endif
    if(e->annotation) return OM_KNOWN;
    switch(e->kind) {
        case EX_VARIANT: return (e->tag==V_SOME||e->tag==V_CONFIRMED)?OM_LEFT:OM_NEEDS;
        case EX_AT: case EX_PROPAGATE: return OM_LEFT;
        case EX_LIST: return OM_ELEMENTS;
        case EX_REPLACE: case EX_APPEND: return OM_PAIR;
        default: return OM_KNOWN;
    }
}
static enum OmContextSource context_source(Expr *e,Type expected) {
    const TypeInfo *info=run_types();
    Family family=info[expected].family;
#ifdef OMNIS_BOOTSTRAP_BIND
    if(context_contracts) {
        ++context_sources;
        return om_context_source(context_form(e),context_tag(e),e->annotation!=0,family_words[family],
                                 family_words[info[info[expected].first].family],
                                 e->kind==EX_VARIANT?family_words[variants[e->tag].family]:"");
    }
#endif
    if(e->annotation) return OM_ANNOTATION;
    if(e->kind==EX_LIST) return family==F_LIST?OM_EXPECTED:OM_SIBLINGS;
    if(e->kind==EX_VARIANT) {
        if(family==variants[e->tag].family) return OM_EXPECTED;
        return e->tag==V_SOME||e->tag==V_CONFIRMED?OM_PAYLOAD:OM_MISSING;
    }
    if(e->kind==EX_AT && family==F_OPTION) return OM_OPTION_ELEMENT;
    if(e->kind==EX_APPEND && family==F_LIST) return OM_EXPECTED;
    if(e->kind==EX_REPLACE && family==F_OPTION && info[info[expected].first].family==F_LIST) return OM_OPTION_LIST;
    return e->kind==EX_APPEND||e->kind==EX_REPLACE?OM_ITEM_OR_COLLECTION:OM_COLLECTION;
}
static void invalid_context(void) { om_fail("E_BIND_PROFILE","이 식에 적용할 수 없는 문맥 규칙입니다."); }
