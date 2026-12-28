/* Both linkers consume one checked expression in generator order.
   The includer defines ExprPlanRow and decodes its own input. The row,
   spelling and expression remain owned by that linker. No plan copy. */
typedef struct {
    Expr *bound;
    const char *op,*word;
} ExprPlanStep;
static ExprPlanRow *first_expr_row(Node *n);
static int plan_name_is_constant(Expr *e);
static ExprPlanStep read_expr_step(Expr *root,ExprPlanRow *row);

static void require_plan(int valid) {
    if(!valid) om_fail("E_LOWER_PROFILE","식 명령과 검사된 원문의 구조가 일치하지 않습니다.");
}

static Expr *operand(Expr *e,int index) {
    if((e->kind==EX_REPLACE || text_ternary(e->kind) || e->kind==EX_FILE_CHUNK) && index==2) {
        require_plan(e->elements!=NULL);
        return e->elements;
    }
    if(e->kind==EX_COPY) {
        if(index==0) return e->left;
        --index;
    }
    if(e->kind==EX_CALL || e->kind==EX_RECORD || e->kind==EX_COPY) {
        require_plan(index<e->argc);
        return e->arguments[index].value;
    }
    if(e->kind==EX_LIST) {
        Expr *item=e->elements;
        while(index-- && item) item=item->next_element;
        require_plan(item!=NULL);
        return item;
    }
    require_plan(index<2 && (index?e->right:e->left)!=NULL);
    return index?e->right:e->left;
}

/* An expected fixed width introduces a checked conversion around a written
   integer literal (possibly signed). It has no separate surface child. */
static int implicit_fixed(Expr *e) {
    return e->kind==EX_FIXED && equal(e->name,"of") && !e->literal_head;
}

static const char *primitive(Expr *e) {
    switch(e->kind) {
        case EX_LENGTH: return "length";
        case EX_AT: return "at";
        case EX_APPEND: return "append";
        case EX_STRUCTURE_EQUAL: return "structural_equal";
        case EX_TEXT_LENGTH: case EX_TEXT_AT: case EX_TEXT_FIND: case EX_TEXT_JOIN: case EX_TEXT_DECODE: case EX_TEXT_NUMBER:
        case EX_FIXED: case EX_UNARY: case EX_BINARY: return e->name;
        default: return "";
    }
}

/* A surface name may bind to a function, a nominal constructor, or a
   short variant spelling. Preserve the checker's exact binding and slots. */
static void attach_slots(CoreInst *i,Expr *call) {
    if(!call->argc) return;
    i->arg_slots=om_alloc((size_t)call->argc*sizeof(int));
    for(int k=0;k<call->argc;++k) i->arg_slots[k]=call->arguments[k].slot;
}
static void emit_bound(CoreFunction *f,Node *n,Expr *e) {
    switch(e->kind) {
        case EX_REF:
            core_emit(f,n,e->line,IR_LOAD,e->type,e->slot,0,0); return;
        case EX_VARIANT:
            if(packed_constructors)
                core_emit(f,n,e->line,IR_MAKE_VARIANT,e->type,e->tag,0,0);
            else if(e->left)
                core_emit(f,n,e->line,IR_PAYLOAD,payload_type(e->type,e->tag),e->type,0,0);
            return;
        case EX_PROPAGATE:
            core_emit(f,n,e->line,IR_PROPAGATE,e->left->type,0,0,0); return;
        case EX_COPY: if(!e->argc) return; /* The base is already on the stack. */
            break;
        case EX_RECORD: case EX_CALL: break;
        default: require_plan(0); return;
    }
    CoreOp op=e->kind==EX_CALL?IR_CALL:e->kind==EX_COPY?IR_MAKE_COPY:IR_MAKE_RECORD;
    CoreInst *i=core_emit(f,n,e->line,op,e->type,e->kind==EX_CALL?e->fn:0,e->argc,0);
    attach_slots(i,e);
}

static void emit_effect(CoreFunction *f,Node *n,Expr *e,const char *family,const char *word) {
    if(equal(family,"channel")) {
        require_plan(e->kind==EX_CHANNEL && channel_op(word)==e->slot);
        core_emit(f,n,e->line,IR_CHANNEL,e->type,e->left?e->left->type:e->annotation,0,e->slot);
    } else if(equal(family,"array")) {
        require_plan(e->kind==EX_ARRAY_OP && equal(array_words[e->slot],word));
        core_emit(f,n,e->line,IR_ARRAY_OP,e->type,e->left->type,e->slot,(int)e->length);
    } else {
        int task=equal(family,"task");
        require_plan(e->kind!=EX_VALUE && e->kind==(task?task_kind(word):file_kind(word)));
        /* Resolve the instruction's canonical spelling in the common IR table. */
        for(size_t k=0;k<sizeof(core_names)/sizeof(*core_names);++k) {
            if(core_features[k]==IRF_BASE) continue;
            const char *name=core_names[k],*dot=strchr(name,'.');
            if(!dot || (size_t)(dot-name)!=strlen(family) || strncmp(name,family,(size_t)(dot-name)) || !equal(dot+1,word)) continue;
            if(k==IR_START || k==IR_SCOPE || k==IR_CLEANUP) {
                Expr *call=e->left;
                require_plan(call && call->kind==EX_CALL);
                attach_slots(core_emit(f,n,e->line,(CoreOp)k,e->type,call->fn,call->argc,e->right!=NULL),call);
            } else {
                CoreOp op=k==IR_FILE_CHUNK&&e->elements?IR_FILE_CHUNK_MAX:(CoreOp)k;
                core_emit(f,n,e->line,op,e->type,e->left?e->left->type:0,
                          k==IR_FILE_MOVE?e->right->type:0,0);
            }
            return;
        }
        require_plan(0);
    }
}

static void lower_expr(CoreFunction *f,Node *n,Expr *root) {
    location(n);
    int labels[129],open=0;
    Expr *owners[129];
    for(ExprPlanRow *row=first_expr_row(n);row;row=row->next) {
        ExprPlanStep step=read_expr_step(root,row);
        const char *op=step.op,*word=step.word;
        Expr *bound=step.bound;
        int converted=implicit_fixed(bound);
        Expr *e=converted?bound->left:bound;
        int line=e->line;
        if(equal(op,"step")) {
            if(converted) core_emit(f,n,bound->line,IR_TICK,0,0,0,0);
            core_emit(f,n,line,IR_TICK,0,0,0,0);
            /* The native ABI opens a result before evaluating its payload. */
            if(!packed_constructors && e->kind==EX_VARIANT)
                core_emit(f,n,line,IR_VARIANT,e->type,e->tag,0,0);
            continue;
        } else if(equal(op,"constant") || (equal(op,"read.name") && plan_name_is_constant(e))) {
            require_plan(e->kind==EX_VALUE);
            CoreInst *i=core_emit(f,n,line,IR_CONST,e->type,0,0,0);
            i->literal=&e->value; i->primitive=e->number_literal;
        } else if(equal(op,"read.name") || equal(op,"invoke") || equal(op,"make.copy")
                  || equal(op,"make.variant") || equal(op,"propagate")) {
            if(equal(op,"read.name")) require_plan(e->kind==EX_REF||e->kind==EX_VARIANT);
            if(equal(op,"invoke")) require_plan(e->kind==EX_CALL||e->kind==EX_RECORD||
                                               e->kind==EX_VARIANT||e->kind==EX_PROPAGATE);
            if(equal(op,"make.copy")) require_plan(e->kind==EX_COPY);
            if(equal(op,"make.variant")) require_plan(e->kind==EX_VARIANT);
            if(equal(op,"propagate")) require_plan(e->kind==EX_PROPAGATE);
            emit_bound(f,n,e);
        } else if(equal(op,"unary") || equal(op,"binary")) {
            int binary=equal(op,"binary");
            require_plan(word[0] && equal(word,primitive(e)) && e->left && !!e->right==binary);
            CoreInst *i=core_emit(f,n,line,binary?IR_BINARY:IR_UNARY,e->type,e->left->type,
                                  binary?e->right->type:(int)e->kind,binary?(int)e->kind:0);
            i->primitive=word;
        } else if(equal(op,"short")) {
            require_plan(e->kind==EX_BINARY && equal(word,e->name) &&
                         (equal(word,"and")||equal(word,"or")) && open<129);
            owners[open]=e; labels[open]=core_label(f);
            core_emit(f,n,line,IR_SHORT,e->type,equal(word,"or"),labels[open++],0);
        } else if(equal(op,"mark")) {
            require_plan(open && owners[open-1]==e);
            core_mark(f,labels[--open]);
        } else if(equal(op,"file") || equal(op,"task") || equal(op,"channel") || equal(op,"array")) {
            emit_effect(f,n,e,op,word);
        } else if(equal(op,"text.take_until")) {
            require_plan(e->kind==EX_TEXT_TAKE);
            core_emit(f,n,line,IR_TEXT_TAKE,e->type,0,0,0);
        } else if(equal(op,"text.replace")) {
            require_plan(e->kind==EX_TEXT_REPLACE);
            core_emit(f,n,line,IR_TEXT_REPLACE,e->type,0,0,0);
        } else if(equal(op,"list.replace")) {
            require_plan(e->kind==EX_REPLACE);
            core_emit(f,n,line,IR_LIST_REPLACE,e->type,0,0,0);
        } else if(equal(op,"make.list")) {
            require_plan(e->kind==EX_LIST);
            core_emit(f,n,line,IR_MAKE_LIST,e->type,(int)e->length,0,0);
        } else if(equal(op,"field.get")) {
            require_plan(e->kind==EX_FIELD);
            core_emit(f,n,line,IR_FIELD,e->type,e->left->type,e->slot,0);
        } else require_plan(0);
        if(converted) {
            require_plan(equal(op,"constant") || equal(op,"unary"));
            core_emit(f,n,bound->line,IR_UNARY,bound->type,e->type,EX_FIXED,0)->primitive="of";
        }
    }
    require_plan(!open);
}
