/* A pair of pinned ONS snapshots is enough. No edit log or model is trusted.
   Only whole, primitive call arguments cross the document reset. Their nodes
   live until cleanup, but compound type tables and global bindings do not. */
typedef struct RestoreItem RestoreItem;
struct RestoreItem {
    Argument *arg;
    Expr *current;
    int number;
    RestoreItem *next;
};
typedef struct {
    RestoreItem *first,*last;
    int count;
    Buffer menu;
} RestoreList;
enum RestoreMode { RESTORE_LIST,RESTORE_PLAN,RESTORE_EDIT,RESTORE_VERIFY };

static _Noreturn void unsupported_restore(void) {
    om_fail("E_PATCH","같은 패키지에서 정수·글자·판정 입력만 달라진 두 판본이 필요합니다.");
}
static void restore_compare(RestoreList *list,Node *site,ArgCall *row,int position,int total,
                            Argument *old,Argument *now) {
    if(!equal(old->site.declaration->id,now->site.declaration->id)) unsupported_restore();
    Number a={0},b={0};
    const char *kind=argument_kind(now->value,&a),*previous=argument_kind(old->value,&b);
    if(!equal(kind,previous)) unsupported_restore();
    if(equal(kind,"expression")) return; /* Nested calls are visited separately. */
    Buffer left={0},right={0};
    write_expression(&left,old->value); write_expression(&right,now->value);
    if(equal(left.data,right.data)) return;
    if(om_argument_check(kind,previous,1,0,0)!=OM_ARG_ALLOWED)
        om_fail("E_BIND_PROFILE","입력 복구 검사기의 상수 판정이 일치하지 않습니다.");
    RestoreItem *item=om_alloc(sizeof(*item));
    *item=(RestoreItem){now,now->value,++list->count,NULL};
    if(list->last) list->last->next=item; else list->first=item;
    list->last=item;
    Buffer *out=&list->menu;
    if(item->number>1) append(out,",");
    write_arg_site(out,row,position,total);
    write_flow_index(out,"number",item->number);
    append(out,",\"statement\":"); write_location(out,site,0);
    append(out,",\"input\":"); write_argument(out,now);
    append(out,",\"restore\":"); append(out,left.data);
    append(out,"}");
    now->value=old->value;
}
static const char *restore_menu(RestoreList *list,const char *before,const char *old_revision,
                                const char *current,const char *revision) {
    (void)edit_base(before,old_revision);
    const char *original=serialize_package(),*identity=package_id;
    int count=node_count;
    Node **prior=om_alloc((size_t)count*sizeof(*prior));
    memcpy(prior,nodes,(size_t)count*sizeof(*prior));
    reset_document(); tool_document_location(current);
    (void)edit_base(current,revision);
    if(node_count!=count||!equal(package_id,identity)) unsupported_restore();
    Buffer *out=&list->menu;
    append(out,"{\"format\":\"omnis-argument-diff/1\",\"packageId\":"); json_string(out,package_id);
    append(out,",\"before\":"); json_string(out,old_revision);
    append(out,",\"current\":"); json_string(out,revision);
    append(out,",\"scope\":\"all-executions\",\"changes\":[");
    for(int n=0;n<count;++n) {
        Node *site=nodes[n];
        if(!equal(prior[n]->id,site->id)) unsupported_restore();
        if(!prior[n]->expr&&!site->expr) continue;
        ArgList from={0},to={0};
        visit_expressions(prior[n]->expr,index_arg_call,&from);
        visit_expressions(site->expr,index_arg_call,&to);
        if(from.total!=to.total) unsupported_restore();
        ArgCall *old=from.first;
        int pos=0;
        for(ArgCall *row=to.first;row;row=row->next,old=old->next,++pos) {
            Expr *a=old->call,*b=row->call;
            if(!equal(old->op,row->op)||a->argc!=b->argc||
               !equal(a->ref.declaration->id,b->ref.declaration->id)) unsupported_restore();
            for(int i=0;i<b->argc;++i)
                restore_compare(list,site,row,pos,to.total,a->arguments+i,b->arguments+i);
        }
    }
    /* Substitution of all listed values must reproduce the entire prior
       canonical document. This catches unrelated edits even outside calls. */
    if(!equal(serialize_package(),original)) unsupported_restore();
    append(out,"]}");
    return revision_hash(out->data,out->length);
}
static int restore_number(const char *s,int count,int last) {
    if(!*s||*s=='0'||strspn(s,"0123456789")!=strlen(s))
        om_fail("E_ARGUMENT","번호를 1부터 시작하는 정수로 하나씩 지정하세요.");
    unsigned long number=strtoul(s,NULL,10);
    if(number>(unsigned long)count||number<=(unsigned long)last)
        om_fail("E_PATCH","목록 안의 번호를 중복 없이 작은 순서대로 지정하세요.");
    if(om_argument_position(count,"left",(int)number)!=(int)number-1)
        om_fail("E_BIND_PROFILE","입력 복구 검사기의 순번이 일치하지 않습니다.");
    return (int)number;
}
static int standalone_restore(int argc,wchar_t **argv,enum RestoreMode mode) {
    atexit(cleanup);
    int first=mode==RESTORE_PLAN?7:9;
    if(mode==RESTORE_LIST?argc!=6:argc<=first)
        om_fail("E_ARGUMENT","두 패키지와 판본, 복구 단계에 맞는 확인값과 번호를 지정하세요.");
    const char *before=utf8(argv[2]),*current=utf8(argv[4]);
    tool_document_location(before); open_standalone_checker(NULL,NULL);
    WordEntry *shared[MAX_NODES]={0}; edit_words=shared;
    RestoreList list={0};
    const char *key=restore_menu(&list,before,utf8(argv[3]),current,utf8(argv[5]));
    if(mode==RESTORE_LIST) {
        Buffer out={0};
        append(&out,"{\"key\":"); json_string(&out,key);
        append(&out,",\"menu\":"); append(&out,list.menu.data); append(&out,"}");
        arg_print(&out); return 0;
    }
    if(!equal(key,utf8(argv[6]))) om_fail("E_REVISION","고른 변경 목록과 두 판본이 일치하지 않습니다.");
    Buffer plan={0};
    append(&plan,"{\"format\":\"omnis-argument-undo/1\",\"key\":"); json_string(&plan,key);
    append(&plan,",\"selected\":[");
    int at=first,number=restore_number(utf8(argv[first]),list.count,0);
    for(RestoreItem *item=list.first;item;item=item->next) {
        if(at<argc&&number==item->number) {
            char digits[32]; snprintf(digits,sizeof(digits),"%s%d",at==first?"":",",number);
            append(&plan,digits);
            if(++at<argc) number=restore_number(utf8(argv[at]),list.count,number);
        } else item->arg->value=item->current;
    }
    if(at!=argc) om_fail("E_PATCH","복구할 변경 번호가 없습니다.");
    /* Reload before returning any preview. A subset can violate a contract
       even when the two complete input programs are both valid. */
    tool_document_location(current);
    const char *expected=verified_edit(current);
    append(&plan,"],\"revision\":"); json_string(&plan,loaded_revision); append(&plan,"}");
    const char *ticket=revision_hash(plan.data,plan.length);
    if(mode==RESTORE_PLAN) {
        Buffer out={0};
        append(&out,"{\"ticket\":"); json_string(&out,ticket);
        append(&out,",\"plan\":"); append(&out,plan.data); append(&out,"}");
        arg_print(&out); return 0;
    }
    if(!equal(ticket,utf8(argv[8]))) om_fail("E_PATCH","검토한 복구 항목과 선택이 다릅니다.");
    const char *dest=utf8(argv[7]);
    tool_document_location(dest);
    if(mode==RESTORE_EDIT) {
        if(!_wcsicmp(argv[7],argv[2])||!_wcsicmp(argv[7],argv[4]))
            om_fail("E_CONFLICT","입력 파일 이외의 새 경로를 지정하세요.");
        publish_file(dest,expected,0,1); puts(loaded_revision); return 0;
    }
    size_t length=0;
    const char *actual=read_file_bytes(dest,ONS_LIMIT,&length);
    if(length!=strlen(expected)||memcmp(actual,expected,length))
        om_fail("E_EDIT_MISMATCH","후보 전체가 선택한 항목을 복원한 결과와 일치하지 않습니다.");
    Buffer out={0}; append(&out,"{\"verified\":true");
    write_flow_index(&out,"count",argc-first);
    append(&out,",\"revision\":"); json_string(&out,loaded_revision); append(&out,"}");
    arg_print(&out); return 0;
}
