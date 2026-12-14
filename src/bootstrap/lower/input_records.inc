/* Query the checked type table. A nominal leaf is a declaration, never an
   invitation to traverse its fields (recursive records must terminate). */
typedef enum { PATH_DIRECT,PATH_SOME,PATH_CONFIRMED,PATH_OK,PATH_ERR,PATH_LIST,PATH_ARRAY,
               PATH_TASK_VALUE,PATH_TASK_ERROR,PATH_FAILURE,PATH_TX,PATH_RX,PATH_COUNT } InputStep;
static const Alias input_steps[PATH_COUNT]={
    {"direct","직접"},{"some","있음"},{"confirmed","확인"},{"ok","성공"},{"err","실패"},
    {"list","목록"},{"array","배열"},{"task_value","작업값"},{"task_error","작업오류"},
    {"execution_failed","실행실패"},{"send_end","송신끝"},{"receive_end","수신끝"}
};
typedef struct {
    int limit,details,uses;
    InputStep expected[32],path[32];
    Selection declarations;
    Buffer paths;
} InputQuery;

static void parse_input_path(InputQuery *q,const char *s) {
    q->limit=0;
    while(1) {
        const char *sep=strchr(s,'/');
        size_t len=sep?(size_t)(sep-s):strlen(s);
        if(!len || q->limit>=32) om_fail("E_ARGUMENT","입력 자료형 경로의 깊이와 구분을 확인하세요.");
        const char *part=om_copy(s,len);
        int k=0;
        while(k<PATH_COUNT && !equal(part,input_steps[k].en) && !equal(part,input_steps[k].ko)) ++k;
        if(k==PATH_COUNT || (!k && (q->limit || sep)))
            om_fail("E_ARGUMENT","입력 자료형 경로를 확인하세요: %s",part);
        if(k) q->expected[q->limit++]=(InputStep)k;
        if(!sep) break;
        s=sep+1;
    }
}
static void input_declarations(InputQuery *q,Node *param,Type t,int depth);
static void follow_input(InputQuery *q,Node *param,Type t,int depth,InputStep step) {
    if(q->limit>=0 && (q->limit<=depth || step!=q->expected[depth])) return;
    require_type_plan(depth<32);
    q->path[depth]=step;
    input_declarations(q,param,t,depth+1);
}
static void input_declarations(InputQuery *q,Node *param,Type t,int depth) {
    TypeInfo shape=types[t];
    switch(shape.family) {
        case F_RECORD: break;
        case F_RESULT: case F_TASK:
            follow_input(q,param,shape.first,depth,shape.family==F_RESULT?PATH_OK:PATH_TASK_VALUE);
            follow_input(q,param,shape.second,depth,shape.family==F_RESULT?PATH_ERR:PATH_TASK_ERROR);
            return;
        case F_OPTION: follow_input(q,param,shape.first,depth,PATH_SOME); return;
        case F_OBSERVATION: follow_input(q,param,shape.first,depth,PATH_CONFIRMED); return;
        case F_LIST: follow_input(q,param,shape.first,depth,PATH_LIST); return;
        case F_ARRAY: follow_input(q,param,shape.first,depth,PATH_ARRAY); return;
        case F_TASK_REASON: follow_input(q,param,shape.first,depth,PATH_FAILURE); return;
        case F_CHANNEL_TX: follow_input(q,param,shape.first,depth,PATH_TX); return;
        case F_CHANNEL_RX: follow_input(q,param,shape.first,depth,PATH_RX); return;
        default: return;
    }
    if(q->limit>=0 && q->limit!=depth) return;
    Node *decl=record_decls[t];
    require_type_plan(decl && decl->id);
    select_node(&q->declarations,decl);
    ++q->uses;
    if(!q->details) return;
    Buffer *b=&q->paths;
    if(q->uses>1) append(b,",");
    append(b,"{\"module\":"); json_string(b,param->parent->module?param->parent->module:"");
    append(b,",\"input\":"); json_string(b,param->name);
    append(b,",\"via\":\"");
    if(!depth) append(b,"direct");
    for(int k=0;k<depth;++k) {
        if(k) append(b,"/");
        append(b,input_steps[q->path[k]].en);
    }
    append(b,"\",\"recordModule\":"); json_string(b,decl->module?decl->module:"");
    append(b,",\"record\":"); json_string(b,decl->name); append(b,"}");
}
static int standalone_inputs(int argc,wchar_t **argv) {
    atexit(cleanup);
    const char *file=utf8(argv[2]),*function=identifier(utf8(argv[3]));
    const char *owner=NULL,*name=NULL,*revision=NULL;
    InputQuery q={.limit=-1};
    tool_document_location(file);
    for(int i=4;i<argc;++i) {
        const wchar_t *arg=argv[i];
        if(!wcscmp(arg,L"--paths") && !q.details) { q.details=1; continue; }
        if(i+1>=argc) om_fail("E_ARGUMENT","입력 조회 조건의 값이 필요합니다.");
        const char *value=utf8(argv[++i]);
        if(!wcscmp(arg,L"--module") && !owner) owner=*value?identifier(value):"";
        else if(!wcscmp(arg,L"--input") && !name) name=identifier(value);
        else if(!wcscmp(arg,L"--via") && q.limit<0) parse_input_path(&q,identifier(value));
        else if(!wcscmp(arg,L"--expect-revision") && !revision) revision=value;
        else om_fail("E_ARGUMENT","입력 조회 조건이 중복되거나 잘못되었습니다.");
    }
    open_standalone_checker(NULL,NULL);
    int packed=0;
    (void)load_checked(file,&packed);
    if(!packed) om_fail("E_PACKAGE","고정 ID를 가진 정규 패키지가 필요합니다.");
    if(revision && !equal(revision,loaded_revision)) om_fail("E_REVISION","입력 조회의 기준 판본이 다릅니다.");
    q.declarations=empty_selection();
    for(int i=0;i<function_count;++i) {
        Function *fn=functions+i;
        Node *node=fn->node;
        if(!equal(node->name,function) || (owner && !equal(node->module?node->module:"",owner))) continue;
        for(int j=0;j<fn->params;++j) {
            Node *param=fn->inputs[j];
            if(!name || equal(param->name,name)) input_declarations(&q,param,param->declared,0);
        }
    }
    Buffer out={0}; char data[128];
    append(&out,"{\"revision\":"); json_string(&out,loaded_revision);
    size_t count=q.declarations.count;
    snprintf(data,sizeof(data),",\"status\":\"%s\",\"candidates\":%zu,\"uses\":%d",
             !count?"missing":count==1?"unique":"ambiguous",count,q.uses);
    append(&out,data);
    if(count==1) { append(&out,",\"target\":"); write_type_declaration(&out,q.declarations.nodes[0]); }
    if(q.details) { append(&out,",\"paths\":["); if(q.uses) append(&out,q.paths.data); append(&out,"]"); }
    append(&out,"}");
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","입력 조회 결과를 쓸 수 없습니다.");
    return 0;
}
