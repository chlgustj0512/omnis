/* Navigation and transactions share the checked declarations and source
   field boundaries used by the normal parser, checker and ONS1 reader. */
typedef struct UserEdge UserEdge;
struct UserEdge { Node *user; UserEdge *next; };

static void tool_document_location(const char *path) {
    source_name=path; current_path="-"; current_line=1; located_id=NULL;
}
static int unpack_view(const char *file,const char *destination,Projection view) {
    tool_document_location(file);
    const char *original=read_limited(file,ONS_LIMIT);
    if(source_has_bom||original[0]!='{') bad_package("복원할 정규 패키지 파일을 지정하세요.");
    Allocation *base=allocations; size_t base_bytes=allocated;
    char *source=load_package(original);
    if(view.language||view.labels) {
        Editor ed={.view=view};
        for(int i=0;i<node_count;++i) project_words(&ed,source,nodes[i]);
        source=render_edits(&ed,source);
        reset_document(); tool_document_location(destination);
        source=retain_text(base,base_bytes,source);
        parse_document(source); check_document();
        if(!equal(serialize_package(),original))
            om_fail("E_VIEW","보기에서 원래 구조와 참조를 복원할 수 없습니다.");
    }
    save_new_file(destination,source,0); puts("복원했습니다."); return 0;
}
static int projection_command(int argc,char **argv) {
    int show=equal(argv[1],"show"),dense=0,deps=0;
    Projection view={0};
    char *selector=NULL;
    for(int i=show?3:4;i<argc;++i) {
        const char *arg=argv[i];
        if(equal(arg,"--lang")&&!view.language&&i+1<argc) {
            const char *lang=argv[++i];
            if(equal(lang,"ko")) view.language=IN_KOREAN;
            else if(equal(lang,"en")) view.language=IN_ENGLISH;
            else if(equal(lang,"both")) view.language=IN_BOTH;
            else om_fail("E_VIEW","표시 언어는 ko, en, both 중 하나입니다.");
        } else if(equal(arg,"--compact")&&!view.labels) view.labels=COMPACT_LABELS;
        else if(equal(arg,"--explicit")&&!view.labels) view.labels=EXPLICIT_LABELS;
        else if(show&&equal(arg,"--dense")&&!dense) dense=1;
        else if(show&&equal(arg,"--deps")&&!deps) deps=1;
        else if(show&&!selector&&strncmp(arg,"--",2)) selector=argv[i];
        else om_fail("E_VIEW","보기 옵션이 겹치거나 올바르지 않습니다: %s",arg);
    }
    if(!show) return unpack_view(argv[2],argv[3],view);
    if(deps&&!selector) om_fail("E_VIEW","--deps에는 시작 문장이 필요합니다.");
    char *args[]={argv[0],argv[1],argv[2],selector,"--deps"};
    return edit_document(selector?4+deps:3,args,dense,view);
}
static void write_location(Buffer *b,Node *n,int linked) {
    append(b,"{");
    if(linked) {
        char unit[32]; snprintf(unit,sizeof(unit),"\"unit\":%d,",n->unit);
        append(b,unit);
#ifdef OMNIS_APP_INPUTS
        if(multiple_app_files&&!n->unit) {
            append(b,"\"appFile\":"); json_string(b,obc_basename(n->filename)); append(b,",");
        }
#endif
    }
    if(n->id) { append(b,"\"id\":"); json_string(b,n->id); append(b,","); }
    append(b,"\"kind\":"); json_string(b,kind_names[n->kind]);
    if(n->name) { append(b,",\"name\":"); json_string(b,n->name); }
    if(n->module) {
        append(b,",\"module\":"); json_string(b,n->module);
        append(b,",\"visibility\":"); json_string(b,visibility_names[n->visibility]);
        if(n->module_construct) append(b,",\"construct\":\"module\"");
    }
    append(b,",\"path\":"); json_string(b,n->path_text); append(b,"}");
}
typedef enum { IMPACT_DOCUMENT, IMPACT_LINKED, IMPACT_CONSUMER } ImpactScope;
static void write_selection(Buffer *b,Selection *s,int roots_only,ImpactScope scope) {
    append(b,"["); int emitted=0;
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i];
        if(!s->seen[n->document_index]||(roots_only&&n->parent)||(scope==IMPACT_CONSUMER&&n->unit)) continue;
        if(emitted++) append(b,",");
        write_location(b,n,scope!=IMPACT_DOCUMENT);
    }
    append(b,"]");
}
/* Query checked declarations, including pattern and loop bindings. A module
   belongs to the root declaration, even when the match is several levels deep. */
static int find_declarations(int argc,char **argv) {
    const char *name=NULL,*module=NULL,*scope_label=NULL;
    int prefix=0,kind=-1,dense=0;
    tool_document_location(argv[2]);
    for(int i=3;i<argc;++i) {
        const char *arg=argv[i];
        if(equal(arg,"--dense")&&!dense) { dense=1; continue; }
        if(i+1>=argc) om_fail("E_VIEW","검색 옵션에 값이 필요합니다: %s",arg);
        const char *value=argv[++i];
        if((equal(arg,"--name")||equal(arg,"--prefix"))&&!name) {
            name=identifier(value); prefix=equal(arg,"--prefix");
        } else if(equal(arg,"--module")&&!module) module=*value?identifier(value):"";
        else if(equal(arg,"--kind")&&kind<0) kind=(int)kind_of(canonical(identifier(value)));
        else if(equal(arg,"--within")&&!scope_label) scope_label=value;
        else om_fail("E_VIEW","검색 옵션이 겹치거나 올바르지 않습니다: %s",arg);
    }
    int packed=0; (void)load_checked(argv[2],&packed);
    tool_document_location(argv[2]);
    if(dense) dense_labels(roots,NULL,NULL);
    Node *scope=scope_label?selected_declaration(scope_label):NULL;
    if(scope_label&&!scope) om_fail("E_ID","검색할 범위의 번호를 확인하세요.");
    size_t length=name?strlen(name):0;
    Buffer out={0}; append(&out,"{");
    if(packed) {
        append(&out,"\"packageId\":"); json_string(&out,package_id);
        append(&out,",\"revision\":"); json_string(&out,loaded_revision); append(&out,",");
    }
    append(&out,"\"matches\":[");
    int emitted=0;
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i];
        if(!n->name||(kind>=0&&(int)n->kind!=kind)) continue;
        if(name&&(prefix?strncmp(n->name,name,length)!=0:!equal(n->name,name))) continue;
        Node *root=n; int inside=!scope||n==scope;
        while(root->parent) { root=root->parent; if(root==scope) inside=1; }
        if(!inside||(module&&!equal(module,root->module?root->module:""))) continue;
        if(emitted++) append(&out,",");
        append(&out,"{\"declaration\":"); write_location(&out,n,0);
        if(root!=n) { append(&out,",\"owner\":"); write_location(&out,root,0); }
        append(&out,"}");
    }
    append(&out,"]}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","검색 결과를 쓸 수 없습니다.");
    return 0;
}
static UserEdge **incoming_references(void) {
    References refs=reference_buffer();
    UserEdge **incoming=om_alloc((size_t)node_count*sizeof(*incoming));
    for(int i=0;i<node_count;++i) {
        Node *user=nodes[i]; statement_references(&refs,user);
        for(int j=0;j<refs.count;++j) {
            int target=refs.targets[j]->document_index;
            UserEdge *edge=om_alloc(sizeof(*edge));
            *edge=(UserEdge){user,incoming[target]}; incoming[target]=edge;
        }
    }
    return incoming;
}
static void write_impact(Buffer *out,Node *focus,ImpactScope scope,const char *revision) {
    UserEdge **incoming=incoming_references();
    Selection direct=empty_selection(),affected=empty_selection();
    for(UserEdge *u=incoming[focus->document_index];u;u=u->next) select_node(&direct,u->user);
    select_node(&affected,focus);
    for(size_t i=0;i<affected.count;++i) {
        Node *n=affected.nodes[i];
        /* Changing a field may change a record's construction or equality,
           even when the caller never names this particular field. */
        if(n->parent) select_node(&affected,n->parent);
        for(UserEdge *u=incoming[n->document_index];u;u=u->next) select_node(&affected,u->user);
    }
    append(out,"\"affectedRoots\":"); write_selection(out,&affected,1,scope);
    append(out,",\"directUses\":"); write_selection(out,&direct,0,scope);
    if(revision) { append(out,",\"revision\":"); json_string(out,revision); }
    append(out,",\"selected\":"); write_location(out,focus,scope!=IMPACT_DOCUMENT); append(out,"}");
}
static int emit_impact(Buffer *out,Node *focus,ImpactScope scope,const char *revision) {
    write_impact(out,focus,scope,revision);
    if(puts(out->data)==EOF||fflush(stdout)) om_fail("E_IO","영향 조회 결과를 쓸 수 없습니다.");
    return 0;
}
static int report_impact(const char *path,const char *selector,int dense) {
    int packed=0; (void)load_checked(path,&packed);
    tool_document_location(path);
    if(dense) dense_labels(roots,NULL,NULL);
    Node *focus=selected_declaration(selector);
    if(!focus) om_fail("E_ID","영향을 조회할 문장의 번호를 확인하세요.");
    Buffer out={0}; append(&out,"{");
    return emit_impact(&out,focus,IMPACT_DOCUMENT,packed?loaded_revision:NULL);
}

typedef struct { const char *id,*key,*value; } FieldChange;
static SourceField editable_field(Node *n,const char *key) {
    if(equal(key,"name")&&n->name)
        return (SourceField){key,n->name_site.start,n->name_site.end,NULL};
    for(SourceField *f=n->source_fields;f;f=f->next) if(equal(f->key,key)) return *f;
    om_fail("E_PATCH","이 문장에는 바꿀 속성 '%s'이 없습니다.",key);
}
static const char *field_text(const char *s) {
    while(space(*s)) ++s;
    size_t length=strlen(s);
    while(length&&space(s[length-1])) --length;
    if(!length) om_fail("E_PATCH","새 속성 값이 비었습니다.");
    return om_copy(s,length);
}
static char *edit_base(const char *path,const char *revision) {
    int packed=0;
    char *source=load_checked(path,&packed);
    tool_document_location(path);
    if(!packed) om_fail("E_PATCH","판본과 고정 번호를 보존한 ONS1 패키지가 필요합니다.");
    if(!equal(revision,loaded_revision)) om_fail("E_REVISION","확인한 기준 판본과 현재 입력 판본이 다릅니다.");
    return source;
}
static char *verified_edit(const char *destination) {
    char *stored=serialize_package();
    Allocation *base=allocations; size_t base_bytes=allocated;
    reset_document(); tool_document_location(destination); (void)load_package(stored);
    const char *revision=loaded_revision;
    reset_document();
    tool_document_location(destination);
    loaded_revision=retain_text(base,base_bytes,revision);
    return stored;
}
static int commit_edit(const char *destination) {
    char *stored=verified_edit(destination);
    publish_file(destination,stored,0,1);
    puts(loaded_revision); return 0;
}
/* Index only value reads in one checked statement, in canonical expression
   order. A callee, argument label, field key or assignment target is not a
   value read. The index is meaningful only at the selected base revision. */
typedef struct { Buffer *out; int count,index; Expr *selected,*needle; } ReadSites;
static void visit_expressions(Expr *e,void (*visit)(Expr *,void *),void *context) {
    if(!e) return;
    visit(e,context);
    visit_expressions(e->left,visit,context); visit_expressions(e->right,visit,context);
    for(int i=0;i<e->argc;++i) visit_expressions(e->arguments[i].value,visit,context);
    for(Expr *v=e->elements;v;v=v->next_element) visit_expressions(v,visit,context);
}
static void value_read(Expr *e,void *context) {
    ReadSites *sites=context;
    if(e->kind==EX_REF) {
        int index=sites->count++;
        if(e==sites->needle) sites->index=index;
        if(index==sites->index) sites->selected=e;
        if(sites->out) {
            Buffer *out=sites->out;
            if(index) append(out,",");
            char range[128];
            snprintf(range,sizeof(range),"{\"index\":%d,\"startByte\":%zu,\"endByte\":%zu,\"target\":",
                     index,e->ref.start,e->ref.end);
            append(out,range); write_location(out,e->ref.declaration,0);
            append(out,",\"type\":"); write_type(out,e->type); append(out,"}");
        }
    }
}
static void value_reads(ReadSites *sites,Expr *e) {
    visit_expressions(e,value_read,sites);
}
static Node *read_site_statement(const char *selector) {
    Node *n=selected_declaration(selector);
    if(!n) om_fail("E_ID","읽는 위치를 찾을 문장의 번호를 확인하세요.");
    location(n); return n;
}
static int list_value_reads(const char *path,const char *selector) {
    int packed=0; (void)load_checked(path,&packed); tool_document_location(path);
    if(!packed) om_fail("E_VIEW","읽는 위치를 편집하려면 고정 번호가 있는 ONS1 패키지를 지정하세요.");
    Node *n=read_site_statement(selector);
    Buffer out={0};
    append(&out,"{\"packageId\":"); json_string(&out,package_id);
    append(&out,",\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"statement\":"); write_location(&out,n,0);
    append(&out,",\"reads\":[");
    ReadSites sites={.out=&out,.index=-1}; value_reads(&sites,n->expr);
    append(&out,"]}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","읽는 위치를 출력할 수 없습니다.");
    return 0;
}
static Expr *value_read_at(Node *n,const char *index) {
    if(!*index||strspn(index,"0123456789")!=strlen(index))
        om_fail("E_PATCH","읽기 순번에는 0부터 시작하는 정수가 필요합니다.");
    unsigned long k=strtoul(index,NULL,10);
    if(k>INT_MAX) om_fail("E_PATCH","읽기 순번이 문장의 범위를 벗어났습니다.");
    ReadSites sites={.index=(int)k}; value_reads(&sites,n->expr);
    Expr *read=sites.selected;
    if(!read) om_fail("E_PATCH","선택한 문장에 해당 순번의 읽기가 없습니다.");
    return read;
}
static Expr *checked_value_read(Node *n,const char *index,Node *old) {
    Expr *read=value_read_at(n,index);
    if(!old) om_fail("E_ID","기존 선언 번호를 확인하세요.");
    if(read->ref.declaration!=old) om_fail("E_PATCH","선택한 위치의 원래 참조가 기대한 선언과 다릅니다.");
    return read;
}
static void put_reference(Expr *read,Node *old,Node *replacement) {
    if(!replacement) om_fail("E_ID","새 선언 번호를 확인하세요.");
    if(replacement==old) om_fail("E_PATCH","기존 참조와 새 참조가 같습니다.");
    if(!replacement->binding_type||replacement->binding_type!=read->type)
        om_fail("E_TYPE","같은 자료형의 값을 제공하는 선언이 필요합니다.");
    read->ref.declaration=replacement;
}
static int replace_reference(char **argv) {
    (void)edit_base(argv[2],argv[3]);
    Node *n=read_site_statement(argv[5]);
    Node *old=selected_declaration(argv[7]),*replacement=selected_declaration(argv[8]);
    Expr *read=checked_value_read(n,argv[6],old);
    put_reference(read,old,replacement);
    /* ONS1 serializes the binding UUID. Reloading below checks visibility,
       definite result handling and the entire candidate before publication. */
    return commit_edit(argv[4]);
}
static Number edit_integer(const char *s) {
    int negative=*s=='-';
    const char *digits=s+negative;
    if(!*digits||strspn(digits,"0123456789")!=strlen(digits))
        om_fail("E_PATCH","교체할 값에는 십진 정수가 필요합니다.");
    Number magnitude=num_literal(digits);
    return negative?num_neg(magnitude):magnitude;
}
/* A sign directly on an integer literal is part of the search. All other
   operators keep their operands and order. Declaration references never enter
   the walk, so selecting a function cannot edit one of its callees. */
static void find_integer(Expr *e,Number old,Expr **match) {
    if(!e) return;
    int signed_atom=e->kind==EX_UNARY&&(equal(e->name,"-")||equal(e->name,"+"));
    Expr *leaf=signed_atom?e->left:e;
    if(leaf->kind==EX_VALUE&&leaf->value.type==TY_INTEGER) {
        Number value=leaf->value.number;
        if(signed_atom&&equal(e->name,"-")) value=num_neg(value);
        if(!num_compare(value,old)) {
            if(*match) om_fail("E_PATCH","같은 정수가 여러 곳에 있습니다. 문장 범위를 좁혀 주세요.");
            *match=e;
        }
        return;
    }
    find_integer(e->left,old,match); find_integer(e->right,old,match);
    for(int i=0;i<e->argc;++i) find_integer(e->arguments[i].value,old,match);
    for(Expr *v=e->elements;v;v=v->next_element) find_integer(v,old,match);
}
static void put_integer(Expr *match,Number value) {
    Expr *atom=new_expr(EX_VALUE,match->line);
    atom->type=atom->value.type=TY_INTEGER;
    atom->value.number=value.sign<0?num_neg(value):value;
    int keep_plus=match->kind==EX_UNARY&&equal(match->name,"+")&&value.sign>=0;
    if(value.sign<0||keep_plus) {
        Expr *sign=new_expr(EX_UNARY,match->line);
        sign->name=keep_plus?"+":"-"; sign->left=atom; sign->type=TY_INTEGER; atom=sign;
    }
    atom->next_element=match->next_element;
    *match=*atom;
}
static void put_read_integer(Expr *read,const char *value) {
    if(read->type!=TY_INTEGER) om_fail("E_TYPE","정수 선언을 읽는 위치가 필요합니다.");
    put_integer(read,edit_integer(value));
}
static int replace_integer_read(char **argv) {
    (void)edit_base(argv[2],argv[3]);
    Node *n=read_site_statement(argv[5]);
    Expr *read=checked_value_read(n,argv[6],selected_declaration(argv[7]));
    put_read_integer(read,argv[8]);
    tool_document_location(argv[2]);
    return commit_edit(argv[4]);
}
static int replace_integer(char **argv) {
    (void)edit_base(argv[2],argv[3]);
    Node *scope=selected_declaration(argv[5]);
    if(!scope) om_fail("E_ID","정수를 찾을 문장이나 선언의 번호를 확인하세요.");
    Number old=edit_integer(argv[6]),value=edit_integer(argv[7]);
    if(!num_compare(old,value)) om_fail("E_PATCH","기존 값과 새 값이 같습니다.");
    Expr *match=NULL;
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i],*p=n;
        while(p&&p!=scope) p=p->parent;
        if(p&&n->expr) { location(n); find_integer(n->expr,old,&match); }
    }
    location(scope);
    if(!match) om_fail("E_PATCH","선택 범위에 해당 정수 리터럴이 없습니다.");
    put_integer(match,value);
    tool_document_location(argv[2]);
    return commit_edit(argv[4]);
}
/* Only declaration metadata changes. Serialized references already use
   UUIDs. Reject implicit merges even if there are no apparent collisions. */
static int rename_module(char **argv) {
    (void)edit_base(argv[2],argv[3]);
    const char *old=identifier(argv[5]),*name=identifier(argv[6]);
    if(strchr(name,':')) om_fail("E_NAME","모듈 이름에는 콜론을 사용할 수 없습니다.");
    int found=0;
    for(Node *n=roots;n;n=n->next) {
        if(same_module(old,n->module)) { n->module=name; found=1; }
        else if(same_module(name,n->module)) om_fail("E_NAME","이미 있는 모듈로 합칠 수 없습니다: %s",name);
    }
    if(!found) om_fail("E_NAME","이 패키지에 해당 모듈이 없습니다: %s",old);
    return commit_edit(argv[4]);
}
static int patch_package(int argc,char **argv) {
    track_edit_fields=1;
    char *source=edit_base(argv[2],argv[3]);
    int count=(argc-5)/3;
    FieldChange *changes=om_alloc((size_t)count*sizeof(*changes));
    Editor editor={0};
    for(int i=0;i<count;++i) {
        char **args=argv+5+3*i;
        tool_document_location(argv[2]);
        const char *id=validate_id(args[0]);
        Node *n=node_with_id(id);
        if(!n) om_fail("E_ID","이 판본에 수정할 문장의 고정 번호가 없습니다.");
        location(n);
        const char *key=canonical(identifier(args[1]));
        SourceField span=editable_field(n,key);
        const char *value=equal(key,"name")?quote_name(checked_new_name(n,args[2]),'"'):field_text(args[2]);
        changes[i]=(FieldChange){id,key,value};
        edit_bytes(&editor,span.start,span.end,value);
    }
    tool_document_location(argv[2]);
    qsort(editor.items,editor.count,sizeof(Edit),compare_edits);
    for(size_t i=1;i<editor.count;++i) if(editor.items[i].start<editor.items[i-1].end)
        om_fail("E_PATCH","여러 변경이 같은 속성 범위를 가리킵니다.");
    char *updated=render_edits(&editor,source);
    reset_document(); parse_document(updated); check_document();
    /* A replacement may contain nested expressions or multiline text. It
       must be consumed as exactly one field by the actual source parser. */
    for(int i=0;i<count;++i) {
        FieldChange change=changes[i]; Node *n=node_with_id(change.id);
        if(!n) om_fail("E_PATCH","속성 변경 뒤 문장 고정 번호가 보존되지 않았습니다.");
        location(n); SourceField span=editable_field(n,change.key);
        size_t length=span.end-span.start;
        if(length!=strlen(change.value)||memcmp(updated+span.start,change.value,length))
            om_fail("E_PATCH","새 값이 선택한 속성의 경계를 벗어납니다.");
    }
    track_edit_fields=0;
    return commit_edit(argv[4]);
}
