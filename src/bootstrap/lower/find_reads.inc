/* Search supplied arguments, not every read underneath an argument. A
   literal or computed argument counts for ambiguity but has no edit address.
   Use the same checked statement and expression order as read-refs. */
#include "write_history.inc"
#include "write_uses.inc"
typedef struct {
    WriteHistory *history;
    int show_history,show_uses;
    const char *owner,*member,*scope;
    int input,choice,count,details;
    const char *form,*into,*write_kind;
    Node *current,*site,*formal,*pinned_site;
    int show_writes,branches,control_count;
    int *control_index;
    Node **controls;
    Expr *value;
    Buffer list;
} MemberQuery;
/* Control numbers are local to one response, never edit addresses. The
   expression is the existing ONS encoding, including declaration UUIDs.
   These are lexical ancestors, not a proof of reachability or frequency. */
static void write_trail(Buffer *b,MemberQuery *q,Node *statement) {
    Node *trail[OM_PATH_DEPTH];
    int depth=0;
    for(Node *p=statement->parent;p;p=p->parent)
        if(p->kind==K_CASE || p->kind==K_THEN || p->kind==K_ELSE || p->kind==K_UNKNOWN || p->kind==K_LOOP)
            trail[depth++]=p;
    append(b,",\"trail\":[");
    for(int i=depth-1;i>=0;--i) {
        Node *arm=trail[i],*control=arm->kind==K_LOOP?arm:arm->parent;
        int *index=&q->control_index[control->document_index];
        if(!*index) {
            q->controls[q->control_count++]=control;
            *index=q->control_count;
        }
        if(i!=depth-1) append(b,",");
        char entry[48];
        snprintf(entry,sizeof(entry),"{\"control\":%d",*index-1);
        append(b,entry);
        if(arm->kind==K_CASE) {
            append(b,",\"pattern\":"); write_pattern(b,arm->pattern);
            if(arm->name) { append(b,",\"binding\":"); json_string(b,arm->name); }
        } else if(arm->kind!=K_LOOP) {
            append(b,",\"arm\":");
            json_string(b,arm->kind==K_THEN?"then":arm->kind==K_ELSE?"else":"unknown");
        }
        append(b,"}");
    }
    append(b,"]");
}
typedef struct { Buffer *out; unsigned char *seen; int count; } ControlRefs;
static void control_ref(Expr *e,void *ctx) {
    if(e->kind!=EX_REF) return;
    ControlRefs *refs=ctx;
    Node *n=e->ref.declaration;
    if(refs->seen[n->document_index]) return;
    refs->seen[n->document_index]=1;
    if(refs->count++) append(refs->out,",");
    json_string(refs->out,n->id); append(refs->out,":"); json_string(refs->out,n->name);
}
static void write_controls(Buffer *out,MemberQuery *q) {
    append(out,",\"controls\":[");
    for(int i=0;i<q->control_count;++i) {
        Node *n=q->controls[i];
        if(i) append(out,",");
        append(out,"{\"kind\":"); json_string(out,n->kind==K_IF?"if":n->kind==K_MATCH?"match":"loop");
        append(out,",\"path\":"); json_string(out,n->path_text);
        if(n->kind==K_LOOP) { append(out,",\"mode\":"); json_string(out,loop_modes[n->mode]); }
        if(n->expr) { append(out,",\"expression\":"); write_expression(out,n->expr); }
        append(out,"}");
    }
    append(out,"]");
    if(q->history) history_origins(out,q->history);
    append(out,",\"names\":{");
    ControlRefs refs={out,om_alloc((size_t)node_count),0};
    for(int i=0;i<q->control_count;++i) visit_expressions(q->controls[i]->expr,control_ref,&refs);
    if(q->history) for(int i=0;i<q->history->count;++i)
        visit_expressions(q->history->origins[i]->expr,control_ref,&refs);
    append(out,"}");
}
static void collect_supplied(Expr *e,void *context) {
    MemberQuery *q=context;
    if(q->input?e->kind!=EX_CALL:(e->kind!=EX_RECORD && e->kind!=EX_COPY)) return;
    const char *form=e->kind==EX_CALL?"call":e->kind==EX_RECORD?"record":"copy";
    if(q->form && !equal(q->form,form)) return;
    /* The destination receives the whole expression. Do not attribute a
       nested constructor or a nested call to the outer variable. */
    Node *statement=q->current;
    const char *into=NULL;
    if(statement->expr==e) {
        if(statement->kind==K_CONST || statement->kind==K_VAR) into=statement->name;
        if(statement->kind==K_SET) into=statement->target_site.declaration->name;
    }
    if(q->into && (!into || !equal(q->into,into))) return;
    const char *write_kind=into?(statement->kind==K_SET?"set":"init"):NULL;
    if(q->write_kind && (!write_kind || !equal(q->write_kind,write_kind))) return;
    for(int i=0;i<e->argc;++i) {
        Argument *arg=e->arguments+i;
        Node *formal=arg->site.declaration;
        require_type_plan(formal && formal->parent && formal->kind==(q->input?K_INPUT:K_FIELD));
        Node *owner=formal->parent;
        const char *scope=owner->module?owner->module:"";
        if(!equal(formal->name,q->member) || !equal(owner->name,q->owner) ||
           (q->scope && !equal(q->scope,scope))) continue;
        Expr *v=arg->value;
        if(q->count==q->choice) {
            q->site=q->current; q->formal=formal; q->value=v;
        }
        if(q->details) {
            Buffer *b=&q->list;
            if(q->count) append(b,",");
            append(b,"{\"path\":"); json_string(b,q->current->path_text);
            append(b,",\"module\":"); json_string(b,scope);
            append(b,",\"form\":"); json_string(b,form);
            if(into) { append(b,",\"into\":"); json_string(b,into); }
            if(q->show_writes && into) {
                require_type_plan(statement->id!=NULL);
                append(b,",\"write\":"); json_string(b,write_kind);
                append(b,",\"statement\":"); json_string(b,statement->id);
                append(b,enclosing_loop(statement)?",\"inLoop\":true":",\"inLoop\":false");
                if(q->branches) write_trail(b,q,statement);
                if(q->show_history) history_before(b,q->history,statement);
                if(q->show_uses) history_after(b,q->history,statement);
            }
            write_flow_index(b,"choice",q->count);
            if(v->kind==EX_REF) {
                append(b,",\"from\":"); json_string(b,v->ref.declaration->name);
            } else append(b,",\"direct\":false");
            append(b,"}");
        }
        ++q->count;
    }
}
/* For an edit, bind in this snapshot. Do not accept a choice number, use
   the old name as a filter, or silently skip a literal/compound candidate. */
static void find_supplied(Buffer *result,int argc,wchar_t **argv,int batch,ReadChange *edit,int request) {
    if(argc<4) om_fail("E_ARGUMENT","호출자, field 또는 input, 소유자, 칸 또는 입력 이름이 필요합니다.");
    const char *caller=identifier(utf8(argv[0])),*module=NULL;
    MemberQuery q={.owner=identifier(utf8(argv[2])),.member=identifier(utf8(argv[3]))};
    const char *from=NULL,*from_id=NULL;
    int chosen=0;
    if(!wcscmp(argv[1],L"input")) q.input=1;
    else if(wcscmp(argv[1],L"field")) om_fail("E_ARGUMENT","조회 대상은 field 또는 input입니다.");
    if(edit) {
        if(argc<7) om_fail("E_ARGUMENT","%d번 요청에 기존 값 이름, 변경 방식, 새 값이 필요합니다.",request);
        from=identifier(utf8(argv[4]));
        edit->mode=utf8(argv[5]); edit->value=utf8(argv[6]);
        if(!equal(edit->mode,"ref") && !equal(edit->mode,"int"))
            om_fail("E_ARGUMENT","%d번 요청의 변경 방식은 ref 또는 int여야 합니다.",request);
    }
    for(int i=edit?7:4;i<argc;++i) {
        const wchar_t *option=argv[i];
        if(!edit && !wcscmp(option,L"--list") && !q.details) { q.details=1; continue; }
        if(!edit && !wcscmp(option,L"--writes") && !q.details) { q.details=q.show_writes=1; continue; }
        if(!edit && !wcscmp(option,L"--branches") && !q.details) { q.details=q.show_writes=q.branches=1; continue; }
        if(!edit && !wcscmp(option,L"--uses") && !q.details) { q.details=q.show_writes=q.show_uses=1; continue; }
        if(!edit && !wcscmp(option,L"--history") && !q.details) { q.details=q.show_writes=q.branches=q.show_history=1; continue; }
        if(i+1>=argc) om_fail("E_ARGUMENT","조회 조건의 값이 필요합니다.");
        const char *v=utf8(argv[++i]);
        if(!edit && !wcscmp(option,L"--choice") && !chosen) {
            if(!*v || (*v=='0' && v[1]) || strspn(v,"0123456789")!=strlen(v) || strtoul(v,NULL,10)>INT_MAX)
                om_fail("E_ARGUMENT","후보 순번은 0부터 시작하는 정수입니다.");
            q.choice=(int)strtoul(v,NULL,10); chosen=1;
        } else if(!wcscmp(option,L"--module") && !module && *v!='-') module=*v?identifier(v):"";
        else if(!wcscmp(option,L"--owner-module") && !q.scope && *v!='-') q.scope=*v?identifier(v):"";
        else if(!wcscmp(option,L"--into") && !q.into && *v!='-') q.into=identifier(v);
        else if(!wcscmp(option,L"--write") && !q.write_kind && (equal(v,"init") || equal(v,"set"))) q.write_kind=v;
        else if(!wcscmp(option,L"--site-id") && !q.pinned_site) q.pinned_site=impact_target(v);
        else if(!wcscmp(option,L"--form") && !q.form) {
            if(q.input || (!equal(v,"copy") && !equal(v,"record")))
                om_fail("E_ARGUMENT","field 조회에서만 --form record 또는 --form copy로 지정하세요.");
            q.form=v;
        }
        else if(edit && !wcscmp(option,L"--from-id") && !from_id) from_id=v;
        else om_fail("E_ARGUMENT","조회 조건이 중복되거나 올바르지 않습니다.");
    }
    if((q.write_kind || q.pinned_site || q.show_writes) && !q.into)
        om_fail("E_ARGUMENT","대입 위치를 구별할 때는 --into 이름을 함께 지정하세요.");
    Buffer scopes={0};
    Node *fn=NULL;
    int callers=0;
    for(int i=0;i<function_count;++i) {
        Node *n=functions[i].node;
        const char *scope=n->module?n->module:"";
        if(!equal(n->name,caller) || (module && !equal(module,scope))) continue;
        if(!edit) {
            if(callers) append(&scopes,",");
            json_string(&scopes,scope);
        }
        ++callers;
        fn=n;
    }
    if(callers==1) {
        if(q.show_history || q.show_uses) q.history=history_graph(fn);
        if(q.branches) {
            q.control_index=om_alloc(sizeof(*q.control_index)*node_count);
            q.controls=om_alloc(sizeof(*q.controls)*node_count);
        }
        for(int i=0;i<node_count;++i) {
            Node *n=nodes[i],*root=n;
            if(!n->expr || (q.pinned_site && q.pinned_site!=n)) continue;
            while(root->parent) root=root->parent;
            if(root!=fn) continue;
            q.current=n;
            visit_expressions(n->expr,collect_supplied,&q);
        }
    }
    int resolved=callers==1 && q.value && (chosen || q.count==1);
    int direct=resolved && q.value->kind==EX_REF;
    const char *status=!callers?"missing-caller":callers>1?"ambiguous-caller":
        !q.count?"missing":!q.value?"missing-choice":!resolved?"ambiguous":
        !direct?"not-direct":chosen?"selected":"unique";
    if(edit) {
        if(!direct) {
            if(callers!=1) om_fail("E_MEMBER","%d번 요청의 호출자 '%s' 후보가 %d개입니다. (%s)",request,caller,callers,status);
            if(q.count!=1) om_fail("E_MEMBER","%d번 요청의 '%s.%s' 후보가 %d곳입니다. (%s)",request,q.owner,q.member,q.count,status);
            location(q.site);
            om_fail("E_MEMBER","%d번 요청에서 넘긴 식 전체가 선언 하나를 직접 읽어야 합니다. (%s)",request,status);
        }
        location(q.site);
        Node *old=q.value->ref.declaration;
        require_type_plan(old && old->id && q.formal->id && q.site->id);
        if(!equal(old->name,from)) om_fail("E_PATCH","%d번 요청의 기존 선언 이름이 다릅니다.",request);
        if(from_id && !equal(old->id,from_id)) om_fail("E_ID","%d번 요청의 기존 선언 번호가 다릅니다.",request);
        edit->read=q.value; edit->site=q.site; edit->old=old;
        return;
    }
    Buffer out=*result;
    append(&out,"{\"status\":"); json_string(&out,status);
    if(!batch) { append(&out,",\"revision\":"); json_string(&out,loaded_revision); }
    if(callers!=1) {
        append(&out,",\"modules\":["); if(callers) append(&out,scopes.data); append(&out,"]");
    } else {
        write_flow_index(&out,"count",q.count);
        if(q.details) {
            append(&out,",\"matches\":["); if(q.count) append(&out,q.list.data); append(&out,"]");
            if(q.branches) write_controls(&out,&q);
            if(q.show_uses) append(&out,",\"analysis\":\"possible\"");
        }
    }
    if(direct) {
        ReadSites sites={.needle=q.value,.index=-1};
        value_reads(&sites,q.site->expr);
        require_type_plan(sites.index>=0 && sites.selected==q.value && q.site->id &&
                          q.value->ref.declaration->id && q.formal->id);
        append(&out,",\"statement\":"); json_string(&out,q.site->id);
        write_flow_index(&out,"index",sites.index);
        append(&out,",\"old\":"); json_string(&out,q.value->ref.declaration->id);
        append(&out,",\"from\":"); json_string(&out,q.value->ref.declaration->name);
        append(&out,",\"type\":"); write_type(&out,q.value->type);
        if(q.details) { append(&out,",\"formal\":"); json_string(&out,q.formal->id); }
    }
    append(&out,"}");
    *result=out;
}
static int standalone_find_reads(int argc,wchar_t **argv) {
    atexit(cleanup);
    if(argc<8) om_fail("E_ARGUMENT","패키지, 판본, 호출자, field 또는 input, 소유자, 칸 또는 입력 이름이 필요합니다.");
    const char *file=utf8(argv[2]);
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    (void)edit_base(file,utf8(argv[3]));
    Buffer out={0};
    int batch=0,start=4;
    /* A group owns all its flags. A later malformed group must suppress
       even a successful first response. Never reopen a path mid-batch. */
    for(int i=4;i<=argc;++i) {
        if(i<argc && wcscmp(argv[i],L"--and")) continue;
        if(i<argc && !batch) {
            batch=1;
            append(&out,"{\"revision\":"); json_string(&out,loaded_revision);
            append(&out,",\"queries\":[");
        }
        if(start!=4) append(&out,",");
        find_supplied(&out,i-start,argv+start,batch,NULL,0);
        start=i+1;
    }
    if(batch) append(&out,"]}");
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","조회 결과를 출력할 수 없습니다.");
    return 0;
}
