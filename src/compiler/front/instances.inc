/* Application instances bind names in type and field-read positions only.
   The original source is parsed once per module without rewriting tokens.
   Concrete descriptors never cross a document check or enter an OBC. */
typedef struct {
    const char *name,*receiver;
    Token *actual;
    int width,used;
    Type type;
} InstanceSlot;
typedef struct {
    const char *arguments,*path,*manifest;
    int line,count;
    InstanceSlot slots[MAX_PARAMS];
} AppInstance;
static AppInstance **app_instances;

static AppInstance *source_instance(int i) {
    return app_instances?app_instances[i]:NULL;
}
static const char *source_arguments(int i) {
    AppInstance *a=source_instance(i);
    return a?a->arguments:NULL;
}
static const char *source_label(int i,const char *path) {
    const char *file=obc_basename(path);
    return source_instance(i)?join_text(source_module(i),"@",file):file;
}
static const char *slot_word(Parser *p) {
    if(peek(p)->kind!=T_NAME) om_fail("E_INPUT_BINDING","자료형 또는 칸 이름이 필요합니다.");
    return p->t[p->pos++].s;
}
static InstanceSlot *instance_slot(AppInstance *a,const char *name) {
    for(int i=0;i<a->count;i++) if(equal(name,a->slots[i].name)) return a->slots+i;
    om_fail("E_INPUT_BINDING","지정하지 않은 빈칸입니다: %s",name);
}
static void add_instance(int i,int capacity,const char *args,int line) {
    Parser p=lex(args,line,0);
    AppInstance *a=om_alloc(sizeof(*a));
    a->arguments=args; a->path=app_sources[i].path;
    a->manifest=task_run->site.file; a->line=line;
    do {
        if(a->count==MAX_PARAMS) om_fail("E_RESOURCE","모듈의 빈칸 수 한도를 넘었습니다.");
        InstanceSlot *s=a->slots+a->count;
        s->name=slot_word(&p);
        if(take(&p,".")) { s->receiver=s->name; s->name=slot_word(&p); }
        for(int j=0;j<a->count;++j)
            if(equal(s->name,a->slots[j].name)) om_fail("E_INPUT_BINDING","빈칸을 두 번 지정했습니다: %s",s->name);
        expect(&p,"=");
        s->actual=peek(&p);
        slot_word(&p);
        if(!s->receiver && take(&p,"::")) slot_word(&p);
        s->width=(int)(peek(&p)-s->actual);
        ++a->count;
    } while(take(&p,","));
    if(p.pos!=p.n) om_fail("E_INPUT_BINDING","빈칸에는 단일 자료형 이름, 모듈::묶음 또는 칸 이름을 지정하세요.");
    for(int j=0;j<a->count;++j) {
        const char *owner=a->slots[j].receiver;
        if(owner && instance_slot(a,owner)->receiver)
            om_fail("E_INPUT_BINDING","칸을 읽을 묶음의 자료형 빈칸이 필요합니다.");
    }
    if(!app_instances) app_instances=om_alloc((size_t)capacity*sizeof(*app_instances));
    app_instances[i]=a;
}
static AppInstance *owner_instance(const Node *owner) {
    if(!app_instances||!owner||owner->unit||!multiple_app_files) return NULL;
    int i=app_document(owner->document_index);
    return owner->filename==app_sources[i].path?source_instance(i):NULL;
}
static Type instance_type(Parser *p) {
    Token *token=peek(p);
    if(token->kind!=T_QUOTED||token->s[0]!='?'||stored_type_only) return TY_NONE;
    AppInstance *a=owner_instance(reading_owner);
    if(!a) return TY_NONE;
    /* A following @id: belongs to the statement, not this type. */
    if(qualified(p)||(p->pos+2<p->n&&punctuation(token+1,"@")&&token[2].kind==T_STRING))
        om_fail("E_INPUT_BINDING","자료형 빈칸에는 모듈이나 고정 번호를 덧붙이지 마세요.");
    InstanceSlot *s=instance_slot(a,token->s+1);
    if(s->receiver) om_fail("E_INPUT_BINDING","칸을 자료형으로 사용할 수 없습니다: %s",token->s);
    /* Run the normal type reader with the use site's visibility and
       position. An argument is a plain name or qualified record only,
       never another parameter, an expression, a pin or a type fragment. */
    Token words[4]={0};
    for(int i=0;i<s->width;i++) {
        words[i]=s->actual[i];
        words[i].line=token->line;
        words[i].start=token->start; words[i].end=token->end;
    }
    Parser concrete={.t=words,.n=s->width};
    Type t=read_type(&concrete,0);
    if(concrete.pos!=concrete.n||(s->used&&t!=s->type))
        om_fail("E_INPUT_BINDING","자료형 빈칸이 한 종류로 정해지지 않았습니다: %s",token->s);
    ++p->pos;
    s->used=1; s->type=t;
    return t;
}
static const char *instance_field(Node *owner,Type subject,const char *name,const char *id) {
    if(!name||name[0]!='?') return name;
    AppInstance *a=owner_instance(owner);
    if(!a) return name;
    InstanceSlot *s=instance_slot(a,name+1);
    if(id||!s->receiver||instance_slot(a,s->receiver)->type!=subject)
        om_fail("E_INPUT_BINDING","읽을 칸의 고정 번호 또는 묶음 종류가 빈칸과 맞지 않습니다: %s",name);
    s->used=1;
    return s->actual->s;
}
static void check_instances(int finish) {
    if(!app_instances||!multiple_app_files) return;
    for(int i=1;i<app_source_count;++i) {
        AppInstance *a=source_instance(i);
        if(!a) continue;
        for(int j=0;j<a->count;++j) {
            InstanceSlot *s=a->slots+j;
            if(!finish) { s->type=TY_NONE; s->used=0; }
            else if(!s->used) {
                tool_document_location(a->manifest); task_run->site.line=a->line;
                om_fail("E_INPUT_BINDING","사용하지 않은 빈칸입니다: %s",s->name);
            }
        }
    }
}
