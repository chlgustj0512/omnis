/* Source-level value dependencies in one checked ONS package. Several assignments
   or callers are alternatives, including paths that did not run in a capture. */
typedef struct FlowEdge FlowEdge;
struct FlowEdge {
    Node *statement;
    Expr *value;
    const char *role;
    int index;
    FlowEdge *next;
};
typedef struct { FlowEdge *first,*last; } FlowList;
typedef struct { FlowList origins,uses; UserEdge *feeds; } FlowBinding;
typedef struct {
    FlowBinding *bindings;
    Node *statement,*function,*file_site;
    Expr *file_call;
    int calls,reads,file_count,offset_read;
} ValueFlow;

static void add_flow_edge(FlowList *list,Node *statement,const char *role,Expr *value,int index) {
    FlowEdge *edge=om_alloc(sizeof(*edge));
    *edge=(FlowEdge){.statement=statement,.value=value,.role=role,.index=index};
    if(list->last) list->last->next=edge; else list->first=edge;
    list->last=edge;
}
static void flow_origin(ValueFlow *f,Node *binding,const char *role,Expr *value,int index) {
    add_flow_edge(&f->bindings[binding->document_index].origins,f->statement,role,value,index);
}
static void index_value_expr(Expr *e,void *context) {
    ValueFlow *f=context;
    if(f->statement==f->file_site&&(e->kind==EX_FILE_BYTE||e->kind==EX_FILE_CHUNK)) {
        ++f->file_count; f->file_call=e;
    }
    if(e->kind==EX_REF) {
        if(f->statement==f->file_site&&f->file_call&&e==f->file_call->right)
            f->offset_read=f->reads;
        add_flow_edge(&f->bindings[e->ref.declaration->document_index].uses,f->statement,"read",NULL,f->reads++);
    } else if(e->kind==EX_CALL) {
        int call=f->calls++;
        add_flow_edge(&f->bindings[e->ref.declaration->document_index].uses,f->statement,"call",NULL,call);
        for(int j=0;j<e->argc;++j) {
            Argument *arg=&e->arguments[j];
            flow_origin(f,arg->site.declaration,"argument",arg->value,call);
        }
    } else if(e->kind==EX_PROPAGATE) {
        flow_origin(f,f->function,"propagatedFailure",e->left,-1);
    }
}
static void index_package_values(ValueFlow *f) {
    f->bindings=om_alloc((size_t)node_count*sizeof(*f->bindings));
    for(int j=0;j<node_count;++j) {
        Node *n=nodes[j],*root=n;
        while(root->parent) root=root->parent;
        if(root->kind!=K_FUNCTION) continue;
        f->statement=n; f->function=root; f->reads=f->calls=0;
        if(n->kind==K_CONST||n->kind==K_VAR) flow_origin(f,n,"initial",n->expr,-1);
        else if(n->kind==K_SET) flow_origin(f,n->target_site.declaration,"assignment",n->expr,-1);
        else if(n->kind==K_RETURN) flow_origin(f,root,"return",n->expr,-1);
        else if(n->kind==K_LOOP&&n->mode==LOOP_EACH) flow_origin(f,n,"element",n->expr,-1);
        else if(n->kind==K_CASE&&n->binding_type) flow_origin(f,n,"pattern",n->parent->expr,-1);
        visit_expressions(n->expr,index_value_expr,f);
    }
}
static void add_flow_dependency(Expr *e,void *context) {
    if(e->kind==EX_REF||e->kind==EX_CALL) select_node(context,e->ref.declaration);
}
typedef struct { FlowBinding *bindings; Node *recipient; } FlowRecipient;
static void note_recipient(Expr *e,void *context) {
    if(e->kind!=EX_REF&&e->kind!=EX_CALL) return;
    FlowRecipient *r=context;
    UserEdge **list=&r->bindings[e->ref.declaration->document_index].feeds;
    if(*list&&(*list)->user==r->recipient) return;
    UserEdge *edge=om_alloc(sizeof(*edge)); *edge=(UserEdge){r->recipient,*list}; *list=edge;
}
static void index_recipients(ValueFlow *f) {
    /* Each recipient is processed together, so the head check also removes
       repeats across multiple assignments without a node-by-node matrix. */
    for(int i=node_count-1;i>=0;--i) {
        FlowRecipient r={f->bindings,nodes[i]};
        for(FlowEdge *e=f->bindings[nodes[i]->document_index].origins.first;e;e=e->next)
            visit_expressions(e->value,note_recipient,&r);
    }
}
static void write_flow_index(Buffer *out,const char *key,int index) {
    char field[64];
    snprintf(field,sizeof(field),",\"%s\":%d",key,index); append(out,field);
}
static void write_flow_edges(Buffer *out,FlowList list,Selection *upstream) {
    append(out,"[");
    for(FlowEdge *e=list.first;e;e=e->next) {
        if(e!=list.first) append(out,",");
        append(out,"{\"statement\":"); write_location(out,e->statement,0);
        append(out,",\"role\":"); json_string(out,e->role);
        if(e->index>=0) write_flow_index(out,equal(e->role,"read")?"readIndex":"callIndex",e->index);
        if(e->value) {
            append(out,",\"expression\":"); write_expression(out,e->value);
            visit_expressions(e->value,add_flow_dependency,upstream);
        }
        append(out,"}");
    }
    append(out,"]");
}
static int report_value_flow(const char *path,const char *selector,int file_offset,int downstream) {
    int packed=0; (void)load_checked(path,&packed); tool_document_location(path);
    if(!packed) om_fail("E_VIEW","값의 출처를 조회하려면 정규 패키지(ONS)를 지정하세요.");
    Node *focus=read_site_statement(selector);
    if(!file_offset&&focus->kind!=K_FUNCTION&&!focus->binding_type)
        om_fail("E_VIEW","값 선언이나 함수를 선택하세요.");
    ValueFlow f={.file_site=file_offset?focus:NULL,.offset_read=-1};
    index_package_values(&f);
    if(downstream) index_recipients(&f);
    Selection selected=empty_selection();
    Buffer out={0};
    append(&out,"{\"scope\":\"package\",\"packageId\":"); json_string(&out,package_id);
    append(&out,",\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"selected\":"); write_location(&out,focus,0);
    if(file_offset) {
        if(f.file_count!=1) om_fail("E_VIEW","파일 위치를 조회하려면 읽기 연산이 정확히 하나인 문장을 선택하세요.");
        append(&out,",\"operation\":"); json_string(&out,f.file_call->kind==EX_FILE_BYTE?"byte":"chunk");
        append(&out,",\"offset\":"); write_expression(&out,f.file_call->right);
        if(f.offset_read>=0) write_flow_index(&out,"offsetReadIndex",f.offset_read);
        visit_expressions(f.file_call->right,add_flow_dependency,&selected);
    } else select_node(&selected,focus);
    append(&out,",\"bindings\":[");
    for(size_t k=0;k<selected.count;++k) {
        Node *n=selected.nodes[k];
        FlowBinding *b=&f.bindings[n->document_index];
        if(k) append(&out,",");
        append(&out,"{\"declaration\":"); write_location(&out,n,0);
        if(downstream) {
            append(&out,",\"feeds\":[");
            for(UserEdge *e=b->feeds;e;e=e->next) {
                if(e!=b->feeds) append(&out,",");
                write_location(&out,e->user,0); select_node(&selected,e->user);
            }
            append(&out,"]");
        } else {
            append(&out,",\"origins\":"); write_flow_edges(&out,b->origins,&selected);
        }
        append(&out,",\"uses\":"); write_flow_edges(&out,b->uses,&selected);
        append(&out,"}");
    }
    append(&out,"]}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","값의 출처를 출력할 수 없습니다.");
    return 0;
}

/* Call ordinals follow the same checked-expression order as the report.
   Resolve the formal declaration, so source order of named arguments is immaterial. */
typedef struct { int seen,index; Node *input; Expr *argument; } CallArgument;
static void find_call_argument(Expr *e,void *context) {
    CallArgument *arg=context;
    if(e->kind!=EX_CALL||arg->seen++!=arg->index) return;
    for(int k=0;k<e->argc;++k) if(e->arguments[k].site.declaration==arg->input)
        arg->argument=e->arguments[k].value;
}
static int change_argument_literal(Expr *argument,const char *before,const char *after,
                                   const char *source,const char *destination) {
    Number old=edit_integer(before),value=edit_integer(after);
    if(!num_compare(old,value)) om_fail("E_PATCH","기존 값과 새 값이 같습니다.");
    Expr *match=NULL; find_integer(argument,old,&match);
    if(!argument||match!=argument) om_fail("E_PATCH","선택한 인자 전체가 지정한 정수 리터럴이어야 합니다.");
    put_integer(match,value);
    tool_document_location(source);
    return commit_edit(destination);
}
static int replace_argument_integer(char **argv) {
    (void)edit_base(argv[2],argv[3]);
    Node *n=read_site_statement(argv[5]),*input=selected_declaration(argv[7]);
    if(!input||input->kind!=K_INPUT) om_fail("E_ID","호출에 대응하는 입력 선언을 선택하세요.");
    const char *s=argv[6]; unsigned long ordinal=strtoul(s,NULL,10);
    if(!*s||strspn(s,"0123456789")!=strlen(s)||ordinal>INT_MAX)
        om_fail("E_PATCH","호출 순번은 0부터 시작하는 정수입니다.");
    CallArgument arg={.index=(int)ordinal,.input=input};
    visit_expressions(n->expr,find_call_argument,&arg);
    if(!arg.argument) om_fail("E_PATCH","호출 순번과 입력 선언에 맞는 인자가 없습니다.");
    return change_argument_literal(arg.argument,argv[8],argv[9],argv[2],argv[4]);
}
