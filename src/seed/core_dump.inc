/* Stream a diagnostic listing. Table indices are local to this listing. */
static void print_core_string(const char *value) {
    /* A trace may print on both sides of a collection or arena rollback.
       Never cache a pointer into that arena across calls. Common type names
       fit on the stack. Release any overflow storage before returning. */
    char local[256];
    Buffer escaped={local,0,sizeof(local)};
    Allocation *base=*allocation_head();
    json_string(&escaped,value);
    fputs(escaped.data,stdout);
    if(escaped.data!=local) release_scratch(base);
}
static void print_origin_for(Node *n,int line,int multiple) {
    printf("\"line\":%d,\"path\":",line); print_core_string(n->path_text);
#if defined(OM_GROW_DOCUMENT) && defined(OMNIS_SOURCE_COMPILER)
    if(multiple && !n->unit) {
        fputs(",\"appFile\":",stdout); print_core_string(obc_basename(n->filename));
    }
#else
    (void)multiple;
#endif
    if(n->id) { fputs(",\"id\":",stdout); print_core_string(n->id); }
}
static void print_origin(Node *n,int line) {
#if defined(OM_GROW_DOCUMENT) && defined(OMNIS_SOURCE_COMPILER)
    print_origin_for(n,line,multiple_app_files);
#else
    print_origin_for(n,line,0);
#endif
}
static void print_numbers(const int *values,int count) {
    putchar('[');
    for(int k=0;k<count;++k) printf("%s%d",k?",":"",values[k]);
    putchar(']');
}
static void print_inst(CoreInst *i) {
    fputs("{\"op\":",stdout); print_core_string(core_names[i->op]);
    printf(",\"type\":%d,",i->type); print_origin(i->source,i->line);
    switch(i->op) {
        case IR_CONST: {
            const Value *v=i->literal; fputs(",\"value\":",stdout);
            if(numeric(v->type)) print_core_string(num_text(v->number));
            else if(bit_width(v->type)) {
                char digits[67]; print_core_string(bit_string(digits,bit_width(v->type),v->number.n));
            }
            else if(truth_type(v->type)) print_core_string(v->boolean==LOGIC_UNKNOWN?"unknown":v->boolean?"true":"false");
            else print_core_string(v->text);
            break;
        }
        case IR_LOAD: case IR_STORE: printf(",\"slot\":%d",i->a); break;
        case IR_UNARY: case IR_BINARY:
            fputs(",\"operator\":",stdout); print_core_string(i->primitive);
            printf(",\"leftType\":%d",i->a);
            if(i->op==IR_BINARY) printf(",\"rightType\":%d",i->b);
            break;
        case IR_SHORT: printf(",\"when\":%s,\"target\":%d",i->a?"true":"false",i->b); break;
        case IR_CLEANUP: case IR_SCOPE: case IR_START: case IR_CALL:
            printf(",\"callee\":%d,\"argumentSlots\":",i->a); print_numbers(i->arg_slots,i->b); break;
        case IR_JUMP: printf(",\"target\":%d",i->a); break;
        case IR_BRANCH: printf(",\"false\":%d,\"true\":%d,\"unknown\":%d",i->a,i->b,i->c); break;
        case IR_TAG_BRANCH: printf(",\"first\":%d,\"second\":%d",i->a,i->b); break;
        case IR_VARIANT: case IR_MAKE_VARIANT: fputs(",\"tag\":",stdout); print_core_string(variants[i->a].word); break;
        case IR_CHANNEL: printf(",\"operation\":\"%s\",\"operandType\":%d",channel_ops[i->c],i->a); break;
        case IR_FILE_MOVE: printf(",\"readerType\":%d,\"receiverType\":%d",i->a,i->b); break;
        case IR_FILE_CHUNK: case IR_FILE_CHUNK_MAX: case IR_CHUNK_LENGTH: case IR_CHUNK_AT:
        case IR_FILE_OPEN: case IR_FILE_BYTE: case IR_FILE_CODE: case IR_FILE_OS_CODE: case IR_IS_CLEANUP: case IR_CHILD_FAILED: case IR_REASON: case IR_ISSUES: case IR_ISSUE_ID:
        case IR_WAIT: case IR_CANCEL: case IR_CANCELLED: printf(",\"inputType\":%d",i->a); break;
        case IR_PAYLOAD: printf(",\"containerType\":%d",i->a); break;
        case IR_LIST: case IR_MAKE_LIST: printf(",\"length\":%d",i->a); break;
        case IR_PUT: printf(",\"index\":%d,\"containerType\":%d",i->a,i->b); break;
        case IR_FIELD: printf(",\"recordType\":%d,\"index\":%d",i->a,i->b); break;
        case IR_ITER_INIT: case IR_ITER_NEXT:
            printf(",\"iterator\":%d",i->a);
            if(i->op==IR_ITER_NEXT) printf(",\"slot\":%d,\"exit\":%d",i->b,i->c);
            break;
        case IR_TICK: case IR_DROP: case IR_RECORD: case IR_COPY: case IR_PROPAGATE:
        case IR_ARRAY_OP:
            printf(",\"operation\":\"%s\",\"inputType\":%d",array_words[i->b],i->a);
            if(i->b==ARR_GET) printf(",\"offset\":%d",i->c);
            break;
        case IR_TEXT_TAKE: case IR_TEXT_REPLACE: case IR_LIST_REPLACE: case IR_FILE_RECEIVE: case IR_RETURN: case IR_END: break;
        case IR_MAKE_COPY: case IR_MAKE_RECORD:
            fputs(",\"fieldSlots\":",stdout); print_numbers(i->arg_slots,i->b); break;
    }
    putchar('}');
}
static void print_core(void) {
    fputs("{\"format\":\"omnis-core-ir/1\",\"types\":[",stdout);
    for(Type t=0;t<type_count;++t) {
        if(t) putchar(',');
        fputs("{\"name\":",stdout); print_core_string(types[t].spelling);
        Family family=types[t].family;
        if(family==F_RECORD) {
            Node *n=record_decls[t]; fputs(",\"family\":\"record\",",stdout); print_origin(n,n->line);
            fputs(",\"fields\":[",stdout);
            for(Node *p=n->child;p;p=p->next) {
                if(p!=n->child) putchar(',');
                fputs("{\"name\":",stdout); print_core_string(p->name);
                printf(",\"type\":%d,\"slot\":%d,",p->declared,p->slot); print_origin(p,p->line); putchar('}');
            }
            putchar(']');
        } else if(family!=F_PLAIN) {
            fputs(",\"family\":",stdout); print_core_string(family_words[family]);
            printf(",\"first\":%d,\"second\":%d",types[t].first,types[t].second);
            if(family==F_ARRAY) printf(",\"length\":%u",types[t].array_length);
        }
        putchar('}');
    }
    fputs("],\"functions\":[",stdout);
    for(int j=0;j<function_count;++j) {
        CoreFunction *f=&core_functions[j]; if(j) putchar(',');
        fputs("{\"name\":",stdout); print_core_string(f->source->name); putchar(',');
        if(f->source->module) {
            fputs("\"module\":",stdout); print_core_string(f->source->module);
            fputs(",\"visibility\":",stdout); print_core_string(visibility_names[f->source->visibility]); putchar(',');
        }
        print_origin(f->source,f->source->line);
        printf(",\"parameters\":%d,\"result\":%d,\"iterators\":%d,\"stack\":%d,\"locals\":",
            f->params,f->result,f->iterators,f->stack_size);
        print_numbers(f->locals,f->slots); fputs(",\"code\":[",stdout);
        for(int k=0;k<f->count;++k) { if(k) putchar(','); print_inst(&f->code[k]); }
        fputs("]}",stdout);
    }
    puts("]}");
}
