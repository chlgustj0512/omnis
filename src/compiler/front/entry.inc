/* Entry data uses the normal literal grammar and type checker. Reject names,
   executable calls and effects before checking call signatures (a bytecode
   image need not retain its source parameter names). */
static void require_entry_data(Expr *e,Environment *env,int depth) {
    if(depth>128) om_fail("E_RESOURCE","입력값 중첩 한도를 넘었습니다.");
    if(e->kind==EX_REF||e->kind==EX_CALL) resolve_short_form(e,env);
    if(e->kind==EX_VALUE) return;
    int sign=e->kind==EX_UNARY&&(equal(e->name,"+")||equal(e->name,"-"));
    int fraction=e->kind==EX_BINARY&&equal(e->name,"/");
    if(!(sign||fraction||e->kind==EX_LIST||e->kind==EX_VARIANT||e->kind==EX_RECORD||
         (e->kind==EX_FIXED&&equal(e->name,"of"))))
        om_fail("E_ENTRY_DATA","시작 입력에는 값과 자료 생성자만 쓸 수 있습니다.");
    if(e->left) require_entry_data(e->left,env,depth+1);
    if(e->right) require_entry_data(e->right,env,depth+1);
    for(int i=0;i<e->argc;++i) require_entry_data(e->arguments[i].value,env,depth+1);
    for(Expr *v=e->elements;v;v=v->next_element) require_entry_data(v,env,depth+1);
}
/* Which constructors can supply this input? A grant may be provided
   separately at the top level, never by a data expression inside a record. */
typedef enum { ENTRY_DATA, ENTRY_GRANT, ENTRY_SUPPLIED, ENTRY_LIVE, ENTRY_FIELDS, ENTRY_ELEMENT,
               ENTRY_BRANCH, ENTRY_UNCLASSIFIED } EntryForm;
static EntryForm entry_form(Type type) {
    const TypeInfo *info=run_types();
    switch(info[type].family) {
        case F_PLAIN: case F_OPTION: case F_OBSERVATION: case F_LIST:
            return ENTRY_DATA; /* atoms, none, unknown_value(text), [] */
        case F_FILE_SOURCE: return ENTRY_GRANT;
        case F_RECORD: return run_names()[type]&&!can_construct(NULL,run_names()[type])?ENTRY_LIVE:ENTRY_FIELDS;
        case F_ARRAY: return info[type].array_length?ENTRY_ELEMENT:ENTRY_DATA;
        case F_RESULT: case F_TASK_REASON: return ENTRY_BRANCH;
        case F_TASK: case F_FILE_READER: case F_FILE_RECEIVER: case F_CHANNEL_RX: case F_CHANNEL_TX:
            return ENTRY_LIVE;
        case F_START_ERROR: case F_STOP_REASON: case F_ISSUE:
        case F_FILE_ERROR: case F_FILE_CHUNK: case F_CHANNEL_ERROR:
            return ENTRY_SUPPLIED;
    }
    return ENTRY_UNCLASSIFIED;
}
static Expr *entry_data(const char *text,Type expected) {
    static Node external;
    Function scope={.node=&external};
    Environment env={.fn=&scope,.data_only=1};
    Node *prior=reading_owner;
    TypeUse *prior_uses=type_uses;
    reading_owner=&external;
    Parser p=lex(text,1,0);
    Expr *e=expression(&p,1,0);
    if(peek(&p)->kind!=T_END) om_fail("E_ENTRY_DATA","시작 입력 하나에는 값 하나를 지정하세요.");
    require_entry_data(e,&env,0);
    require_type(expected,check_expr_as(e,&env,0,expected));
    /* The checker above retains its original diagnostics for invalid values. */
    EntryForm form=entry_form(expected);
    if(form==ENTRY_GRANT || form==ENTRY_SUPPLIED || form==ENTRY_LIVE)
        om_fail("E_ENTRY_DATA","이 입력에는 실행 중에 받은 값이나 별도의 권한이 필요합니다.");
    reading_owner=prior; type_uses=prior_uses;
    return e;
}
/* A null data spelling means an explicit --read-file, never a value
   supplied by the program. Check the type before opening the host path. */
static inline Expr *entry_argument(Type type,const char *data) {
    if(data) return entry_data(data,type);
    if(entry_form(type)!=ENTRY_GRANT)
        om_fail("E_ENTRY","--read-file은 파일.읽기권한 입력에만 전달할 수 있습니다.");
    return NULL;
}
static void evaluate_entry_inputs(int fn,Value *args,Expr **literals) {
    if(literals) {
        Frame frame={0};
        GcRoot pending;
        const Function *entry=&run_decls()[fn];
        gc_push(&pending,args,entry->params);
        for(int k=0;k<entry->params;++k) if(literals[k]) {
            args[k]=eval(literals[k],&frame,0);
            args[k].type=entry->inputs[k]->declared;
        }
        gc_pop(&pending);
    }
}
static int prepare_entry(int fn,int use_core,Value *args,Expr **literals) {
    if(!use_core&&task_types_present()) { compile_core(fn); use_core=1; }
    /* A reused caller may have a newly compiled (and deeper) callee. */
    if(use_core&&revision_cache)
        for(int j=0;j<function_count;++j) core_functions[j].task_frames=0;
    if(use_core&&!uses_obc(task_run)&&channel_needs_liveness(&task_run->io)) {
        obc_proof_work=0;
        for(int j=0;j<function_count;++j)
            if(core_functions[j].source) verify_obc_flow(&core_functions[j],1);
    }
    prepare_chunk_inputs(&task_run->io);
    om_memory_begin();
    gc_begin();
    evaluate_entry_inputs(fn,args,literals);
    return use_core;
}
static void collect_returned(Value result) {
    if(task_run->temps) om_fail("E_INTERNAL","계산이 끝난 뒤 임시 값의 참조가 남았습니다.");
    gc_peak();
    /* Rendering and recording the answer share the run allowance. Under
       separate budgets, a larger limit can defer the last collection and
       leave too little room even though all call frames have returned.
       Retain the answer, including any reachable shared storage. */
    int retire=core_limited_run() && gc_live_bytes()>0;
#ifdef OM_REGION_CELLS
    if(om_region_reserved) retire=0;
#endif
    if(retire || task_run->gc.cycles || gc_due()) {
        GcRoot returned;
        gc_push(&returned,&result,1); gc_collect(); gc_pop(&returned);
    }
}
static void finish_entry(Value result) {
    collect_returned(result);
    /* The entry has returned. Display and verification have their own
       bounded traversal. A precharged OBC retains the old combined limit.
       Never replenish during a call, iteration, suspension or child task. */
    if(task_run->budget.origin!=EXEC_PRECHARGED_OBC) *task_run->budget.ticks=0;
}
static Value run_prepared_entry(int fn,int use_core,Value *args,const int *slots) {
    Value result=use_core?run_core_args(fn,args,slots):run_function(fn,args,1);
    finish_entry(result);
    return result;
}
static Value execute_entry(int fn,int use_core) {
    return run_prepared_entry(fn,prepare_entry(fn,use_core,NULL,NULL),NULL,NULL);
}
static void render_value(Buffer *out,Value value,int nested) {
    const TypeInfo *info=run_types();
    if(nested>128) om_fail("E_RESOURCE","값 출력의 중첩 한도를 넘었습니다.");
    om_tick();
    if(sequence_type(value.type)) {
        append(out,info[value.type].family==F_ARRAY?"배열[":"[");
        for(unsigned i=0;i<value.length;++i) {
            if(i) append(out,", ");
            render_value(out,list_item(value,i),nested+1);
        }
        append(out,"]");
    } else if(info[value.type].family==F_RECORD) {
        Node *record=run_names()[value.type];
        append(out,qualified_spelling(record,record->name)); append(out,"(");
        for(Node *f=record->child;f;f=f->next) {
            if(f!=record->child) append(out,", ");
            append(out,display_name(f->name)); append(out,": ");
            render_value(out,record_value_at(value,f->slot),nested+1);
        }
        append(out,")");
    } else if(info[value.type].family==F_FILE_CHUNK) {
        static const char hex[]="0123456789abcdef";
        append(out,"0x");
        for(unsigned i=0;i<value.length;++i) {
            unsigned byte=(unsigned char)value.text[i];
            char pair[]={hex[byte>>4],hex[byte&15]};
            append_bytes(out,pair,2);
        }
    } else if(info[value.type].family==F_CHANNEL_RX) append(out,"수신끝");
    else if(info[value.type].family==F_CHANNEL_TX) append(out,"송신끝");
    else if(info[value.type].family==F_CHANNEL_ERROR) append(out,channel_errors[value.boolean]);
    else if(info[value.type].family==F_FILE_SOURCE) append(out,"파일읽기권한");
    else if(info[value.type].family==F_FILE_READER) append(out,"파일읽기표");
    else if(info[value.type].family==F_FILE_RECEIVER) append(out,"파일인수권");
    else if(info[value.type].family==F_FILE_ERROR) {
        append(out,file_error_text(value.boolean));
        if(value.length) {
            char detail[36]; snprintf(detail,sizeof(detail),"(%s %u)",FILE_HOST_NAME,value.length); append(out,detail);
        }
    } else if(info[value.type].family==F_ISSUE) {
        TaskReceipt *receipt=(TaskReceipt *)value.payload;
        char id[24]; snprintf(id,sizeof(id),"%u",receipt->serial);
        append(out,receipt->is_cleanup?"정리문제(":"작업문제("); append(out,id); append(out,", ");
        render_value(out,unwrap(receipt->result),nested+1); append(out,")");
    } else if(info[value.type].family==F_TASK) append(out,"작업표");
    else if(info[value.type].family==F_START_ERROR) append(out,value.boolean==2?"정리구역없음":value.boolean?"잘못된예산":"시작공간부족");
    else if(info[value.type].family==F_STOP_REASON) append(out,value.boolean==STOP_CHILD?"하위작업실패":value.boolean==STOP_CANCELLED?"취소":"자원중단");
    else if(info[value.type].family) {
        append(out,variants[value.tag].korean);
        if(value.inline_type||value.payload) { append(out,"("); render_value(out,unwrap(value),nested+1); append(out,")"); }
    } else if(bit_width(value.type)) {
        char digits[67]; append(out,bit_string(digits,bit_width(value.type),value.number.n));
    } else if(numeric(value.type)||fixed(value.type)) append(out,num_text(value.number));
    else if(truth_type(value.type)) append(out,value.boolean==LOGIC_UNKNOWN?"모름":value.boolean?"참":"거짓");
    else append(out,nested?quote_name(value.text,'"'):value.text);
}
#include "seed/result_at.inc"
/* The runner never enters a linked library directly. Inspection may also
   resolve a lock alias, without extending the executable entry namespace. */
static int entry_by_name_in(const Function *decls,int count,const char *name,int include_imports) {
    int index=-1;
    name=identifier(name);
    const char *sep=strstr(name,"::");
    const char *scope=sep?om_copy(name,(size_t)(sep-name)):NULL;
    for(int i=0;i<count;++i) {
        Node *n=decls[i].node;
        if(n->unit && (!include_imports || !n->alias)) continue;
        const char *module=n->unit?n->alias:n->module;
        if(module ? !(sep&&same_module(module,scope)&&equal(n->name,sep+2)) : !equal(n->name,name)) continue;
        if(index>=0) om_fail("E_ENTRY","시작 이름이 모듈 이름과 겹칩니다.");
        index=i;
    }
    if(index<0) om_fail("E_NAME","선언되지 않은 시작 함수입니다: %s",name);
    return index;
}
static int find_callable_in(const Function *decls,int count,const char *name) {
    int index=-1;
    tool_document_location(task_run->site.file);
    if(name) {
        index=entry_by_name_in(decls,count,name,0);
        check_access(NULL,decls[index].node);
    }
    else for(int i=0;i<count;++i) {
        const Function *f=decls+i;
        if(f->node->unit || f->node->module || !(equal(f->name,"main")||equal(f->name,"주함수"))) continue;
        if(index>=0) om_fail("E_ENTRY","main과 주함수가 모두 있습니다. 시작 함수 이름을 지정하세요.");
        index=i;
    }
    if(index<0) om_fail("E_ENTRY","main 또는 주함수가 필요합니다. 다른 이름은 실행할 때 지정하세요.");
    return index;
}
static int find_entry_in(const Function *decls,int count,const char *name) {
    int index=find_callable_in(decls,count,name);
    if(decls[index].params) {
        location(decls[index].node);
        om_fail("E_ENTRY","시작 함수에는 입력이 없어야 합니다.");
    }
    return index;
}
static inline int entry_by_name(const char *name,int include_imports) {
    return entry_by_name_in(functions,function_count,name,include_imports);
}
static int find_callable(const char *name) {
    return find_callable_in(functions,function_count,name);
}
static int find_entry(const char *name) {
    return find_entry_in(functions,function_count,name);
}

/* A path nominates a candidate, never a verified program. Read every
   occurrence, including a repeated path that may now have changed. */
typedef struct { const char *path,*data; size_t bytes; } ObcInput;
static inline ObcInput read_obc_input(const char *path) {
    ObcInput input={.path=path};
    tool_document_location(path);
    input.data=read_file_bytes(path,ONS_LIMIT,&input.bytes);
    return input;
}
