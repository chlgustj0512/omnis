#define OM_DIAG_ARGUMENT_HOOKS 1
/* A selection names one checked source call, not one execution of it.
   Count *all* calls, including read-only, zero-argument and nested calls,
   in the same preorder as value_flow.inc. Never use bytecode offsets here. */
typedef struct ArgCall ArgCall;
struct ArgCall { Expr *call; const char *op; ArgCall *next; };
typedef struct {
    ArgCall *first,*last;
    Expr *wrapped;
    const char *mode;
    int total;
} ArgList;
typedef struct {
    Expr *location;
    Expr replacement;
} ArgEdit;

static void index_arg_call(Expr *e,void *context) {
    ArgList *list=context;
    if(e->kind==EX_START||e->kind==EX_SCOPE||e->kind==EX_CLEANUP) {
        list->wrapped=e->left;
        list->mode=e->kind==EX_START?"task.start":e->kind==EX_SCOPE?"task.scope":"task.cleanup";
    }
    if(e->kind!=EX_CALL) return;
    ArgCall *row=om_alloc(sizeof(*row));
    row->call=e; row->op=e==list->wrapped?list->mode:"call";
    if(list->last) list->last->next=row; else list->first=row;
    list->last=row; ++list->total;
}
static ArgList *argument_index(ArgList **cache,Node *site) {
    ArgList **entry=&cache[site->document_index];
    if(!*entry) {
        *entry=om_alloc(sizeof(**entry));
        visit_expressions(site->expr,index_arg_call,*entry);
    }
    return *entry;
}
/* Only an entire literal (optionally with one integer sign) is writable.
   A reference, a computed value and a literal of another type stay intact. */
static const char *argument_kind(Expr *v,Number *integer) {
    int sign=v->kind==EX_UNARY&&(equal(v->name,"+")||equal(v->name,"-"));
    Expr *leaf=sign?v->left:v;
    if(leaf->kind!=EX_VALUE) return "expression";
    if(leaf->value.type==TY_INTEGER) {
        *integer=leaf->value.number;
        if(sign&&equal(v->name,"-")) *integer=num_neg(*integer);
        return "integer";
    }
    if(!sign&&leaf->value.type==TY_BOOLEAN) return "boolean";
    if(!sign&&leaf->value.type==TY_TEXT) return "text";
    return "expression";
}
static void write_argument(Buffer *out,Argument *arg) {
    Node *param=arg->site.declaration;
    Number integer={0};
    const char *kind=argument_kind(arg->value,&integer);
    append(out,"{\"id\":"); json_string(out,param->id);
    append(out,",\"name\":"); json_string(out,param->name);
    append(out,",\"type\":"); write_type(out,param->declared);
    append(out,",\"kind\":"); json_string(out,kind);
    if(!equal(kind,"expression")) {
        append(out,",\"value\":"); write_expression(out,arg->value);
    }
    append(out,"}");
}
static void write_arg_site(Buffer *out,ArgCall *row,int index,int total) {
    append(out,"{\"operation\":"); json_string(out,row->op);
    write_flow_index(out,"left",index+1);
    write_flow_index(out,"right",total-index);
    append(out,",\"target\":"); write_location(out,row->call->ref.declaration,0);
}
static void arg_print(Buffer *out) {
    if(puts(out->data)==EOF||fflush(stdout)) om_fail("E_IO","입력 편집 정보를 출력할 수 없습니다.");
}
static int list_arguments(ArgList **cache,const char *selector) {
    Node *n=read_site_statement(selector);
    ArgList *list=argument_index(cache,n);
    Buffer out={0};
    append(&out,"{\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"statement\":"); write_location(&out,n,0);
    append(&out,",\"order\":\"preorder\",\"calls\":[");
    int index=0;
    for(ArgCall *r=list->first;r;r=r->next) {
        if(index) append(&out,",");
        write_arg_site(&out,r,index++,list->total);
        append(&out,",\"arguments\":[");
        for(int i=0;i<r->call->argc;i++) {
            if(i) append(&out,",");
            write_argument(&out,r->call->arguments+i);
        }
        append(&out,"]}");
    }
    append(&out,"]}"); arg_print(&out); return 0;
}
static int arg_boolean(const char *s) {
    const char *value=canonical(identifier(s));
    if(equal(value,"true")) return 1;
    if(equal(value,"false")) return 0;
    om_fail("E_PATCH","판정에는 참 또는 거짓을 지정하세요. 모름은 판정과 다릅니다.");
}
static Argument *arg_formal(Expr *call,const char *token) {
    const char *names[MAX_PARAMS],*ids[MAX_PARAMS];
    if(call->argc<1||call->argc>MAX_PARAMS) om_fail("E_PATCH","호출에 해당 입력이 없습니다.");
    for(int i=0;i<call->argc;i++) {
        Node *param=call->arguments[i].site.declaration;
        names[i]=param->name; ids[i]=param->id;
    }
    int byid=*token=='@';
    const char *key=byid?validate_id(token+1):identifier(token);
    int i=om_pick_member(names,ids,call->argc,byid?"":key,byid?key:"",1);
    if(i<0||i>=call->argc||!equal(byid?ids[i]:names[i],key))
        om_fail("E_PATCH","이 호출에 지정한 입력 이름 또는 고정 번호가 없습니다.");
    return call->arguments+i;
}
static void arg_prepare(ArgEdit *edits,int k,Expr *v,const char *type,const char *before,const char *after) {
    int repeated=0,match=0,same=0;
    for(int i=0;i<k;i++) if(edits[i].location==v) repeated=1;
    Number original={0};
    const char *kind=argument_kind(v,&original); diag_kind(kind);
    Expr replacement=*v;
    int allowed=0;
    if(equal(kind,type)) {
        if(equal(kind,"integer")) {
            diag_step("old","integer"); Number old=edit_integer(before); diag_step("new","integer"); Number next=edit_integer(after);
            match=!num_compare(original,old); same=!num_compare(original,next);
            put_integer(&replacement,next); allowed=1;
        } else if(equal(kind,"text")) {
            match=equal(before,v->value.text); same=equal(after,v->value.text);
            replacement.value.text=after; allowed=1;
        } else if(equal(kind,"boolean")) {
            diag_step("old","boolean"); int old=arg_boolean(before); diag_step("new","boolean"); int next=arg_boolean(after);
            match=old==v->value.boolean; same=next==v->value.boolean;
            replacement.value.boolean=next; allowed=1;
        }
    }
    switch(om_argument_check(kind,type,match,same,repeated)) {
        case OM_ARG_DUPLICATE:diag_step("site","duplicate"); om_fail("E_PATCH","같은 입력을 두 번 바꿀 수 없습니다.");
        case OM_ARG_EXPRESSION:diag_step("site","expression"); om_fail("E_PATCH","인자 전체가 정수, 글자 또는 판정 상수여야 합니다.");
        case OM_ARG_TYPE:diag_step("kind","type"); om_fail("E_TYPE","선택한 입력값과 지정한 종류가 다릅니다.");
        case OM_ARG_STALE:diag_step("old","stale"); om_fail("E_PATCH","선택한 입력의 기존 값이 다릅니다.");
        case OM_ARG_SAME:diag_step("new","unchanged"); om_fail("E_PATCH","기존 값과 새 값이 같습니다.");
        case OM_ARG_ALLOWED:break;
    }
    if(!allowed||repeated||!match||same) om_fail("E_BIND_PROFILE","입력 편집 검사기의 판정이 일치하지 않습니다.");
    edits[k]=(ArgEdit){v,replacement};
}
enum ArgumentMode { ARG_LIST,ARG_PLAN,ARG_EDIT,ARG_VERIFY };
static int standalone_arguments(int argc,wchar_t **argv,enum ArgumentMode mode) {
    atexit(cleanup);
    int first=mode==ARG_PLAN?4:6;
    if(mode==ARG_LIST?argc!=5:argc<first+7||(argc-first)%7)
        om_fail("E_ARGUMENT","패키지와 판본 뒤에 문장, 방향, 순번, 입력, 종류, 기존 값, 새 값을 지정하세요.");
    const char *file=utf8(argv[2]);
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    WordEntry *shared[MAX_NODES]={0};
    edit_words=shared;
    (void)edit_base(file,utf8(argv[3]));
    ArgList **cache=om_alloc((size_t)node_count*sizeof(*cache));
    if(mode==ARG_LIST) return list_arguments(cache,utf8(argv[4]));
    int count=(argc-first)/7;
    ArgEdit *edits=om_alloc((size_t)count*sizeof(*edits));
    Buffer plan={0};
    append(&plan,"{\"format\":\"omnis-arguments/1\",\"packageId\":"); json_string(&plan,package_id);
    append(&plan,",\"revision\":"); json_string(&plan,loaded_revision);
    append(&plan,",\"scope\":\"all-executions\",\"changes\":[");
    for(int k=0;k<count;k++) {
        wchar_t **p=argv+first+7*k;
        Node *n=read_site_statement(utf8(p[0]));
        ArgList *list=argument_index(cache,n);
        const char *direction=identifier(utf8(p[1])),*s=utf8(p[2]);
        if(equal(direction,"왼쪽")) direction="left";
        if(equal(direction,"오른쪽")) direction="right";
        if(!equal(direction,"left")&&!equal(direction,"right"))
            om_fail("E_ARGUMENT","방향은 왼쪽 또는 오른쪽으로 지정하세요.");
        unsigned long rank=strtoul(s,NULL,10);
        if(!*s||strspn(s,"0123456789")!=strlen(s)||!rank||rank>INT_MAX)
            om_fail("E_ARGUMENT","호출 순번은 1부터 시작합니다.");
        int index=om_argument_position(list->total,direction,(int)rank);
        if(index<0) om_fail("E_PATCH","지정한 순서에 호출이 없습니다.");
        if(index>=list->total||(equal(direction,"left")?index+1:list->total-index)!=(int)rank)
            om_fail("E_BIND_PROFILE","검사기가 반환한 호출 순서가 일치하지 않습니다.");
        ArgCall *row=list->first;
        for(int j=0;j<index;j++) row=row->next;
        Argument *arg=arg_formal(row->call,utf8(p[3]));
        const char *kind=canonical(identifier(utf8(p[4])));
        arg_prepare(edits,k,arg->value,kind,utf8(p[5]),utf8(p[6]));
        if(k) append(&plan,",");
        write_arg_site(&plan,row,index,list->total);
        append(&plan,",\"statement\":"); write_location(&plan,n,0);
        append(&plan,",\"by\":"); json_string(&plan,direction);
        write_flow_index(&plan,"n",(int)rank);
        append(&plan,",\"input\":"); write_argument(&plan,arg);
        append(&plan,",\"after\":"); write_expression(&plan,&edits[k].replacement);
        append(&plan,"}");
    }
    append(&plan,"]}");
    const char *ticket=revision_hash(plan.data,plan.length);
    if(mode==ARG_PLAN) {
        Buffer out={0};
        append(&out,"{\"ticket\":"); json_string(&out,ticket);
        append(&out,",\"plan\":"); append(&out,plan.data); append(&out,"}");
        arg_print(&out);return 0;
    }
    if(!equal(ticket,utf8(argv[5]))) om_fail("E_PATCH","검토한 위치 조건, 변경 내용 또는 순서가 다릅니다.");
    /* Resolve the whole batch first. Never publish a prefix on failure. */
    for(int k=0;k<count;k++) *edits[k].location=edits[k].replacement;
    const char *candidate=utf8(argv[4]);
    tool_document_location(file);
    if(mode==ARG_EDIT) return commit_edit(candidate);
    const char *expected=verified_edit(file);
    tool_document_location(candidate);
    size_t size=0;
    const char *actual=read_file_bytes(candidate,ONS_LIMIT,&size);
    if(size!=strlen(expected)||memcmp(actual,expected,size))
        om_fail("E_EDIT_MISMATCH","후보가 검토한 입력 변경 전체와 일치하지 않습니다.");
    Buffer out={0};append(&out,"{\"verified\":true");
    write_flow_index(&out,"count",count);
    append(&out,",\"revision\":");json_string(&out,loaded_revision);append(&out,"}");
    arg_print(&out); return 0;
}
