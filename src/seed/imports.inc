/* Direct, offline dependencies. Library documents are verified independently
   before being re-checked together. No path from a lock is ever opened. */
typedef struct {
    const char *alias,*module,*id,*revision;
    int unit,found;
} Import;
typedef struct {
    const char *id,*revision,*label;
    char *source;
} Library;
typedef struct {
    const char *text;
    Import *imports;
    Library *libs;
    int count,units;
} ImportLock;
static ImportLock *active_lock;
static Buffer encode_obc(const char *input);
static int import_order(const void *x,const void *y) {
    const Import *a=x,*b=y;
    int c=strcmp(a->id,b->id);
    return c?c:strcmp(a->module,b->module);
}
static ImportLock *new_lock(int count) {
    if(count<1||count>MAX_NODES) om_fail("E_IMPORT","가져올 모듈 개수를 확인하세요.");
    ImportLock *l=om_alloc(sizeof(*l)); l->count=count;
    l->imports=om_alloc((size_t)count*sizeof(Import));
    l->libs=om_alloc(((size_t)count+1)*sizeof(Library));
    return l;
}
static const char *module_label(const char *s) {
    if(strchr(s,':')) om_fail("E_IMPORT","소속과 별명에는 콜론을 쓸 수 없습니다.");
    return identifier(s);
}
static void finalize_lock(ImportLock *l) {
    qsort(l->imports,(size_t)l->count,sizeof(Import),import_order);
    Buffer b={0}; append(&b,"{\"formatVersion\":1,\"imports\":[");
    for(int k=0;k<l->count;++k) {
        Import *r=l->imports+k;
        if(strlen(r->revision)!=64||strspn(r->revision,"0123456789abcdef")!=64)
            om_fail("E_IMPORT","잘못된 판본 지문입니다.");
        if(!k||!equal(l->libs[l->units].id,r->id)) {
            Library *lib=&l->libs[++l->units];
            lib->id=r->id; lib->revision=r->revision; lib->label=join_text(r->id,".ons","");
        } else if(!equal(l->libs[l->units].revision,r->revision) || !import_order(r-1,r))
            om_fail("E_IMPORT","동일 패키지의 판본이 충돌하거나 모듈을 두 번 지정했습니다.");
        for(int j=0;j<k;++j) if(equal(l->imports[j].alias,r->alias))
            om_fail("E_IMPORT","별명이 중복됩니다: %s",r->alias);
        r->unit=l->units;
        if(k) append(&b,",");
        append(&b,"{\"alias\":"); json_string(&b,r->alias);
        append(&b,",\"module\":"); json_string(&b,r->module);
        append(&b,",\"packageId\":"); json_string(&b,r->id);
        append(&b,",\"revision\":"); json_string(&b,r->revision); append(&b,"}");
    }
    append(&b,"]}");
    if(b.length>1024*1024) om_fail("E_RESOURCE","잠금 파일의 크기 한도를 넘었습니다.");
    l->text=b.data;
}
static ImportLock *parse_lock(const char *text) {
    const char *at=text;
    Json *obj=read_json(&at,1);
    require_count(obj,'{',2);
    Json *items=property(obj,"imports",'[');
    ImportLock *l=new_lock(items->count);
    int k=0;
    for(Json *item=items->child;item;item=item->next) {
        require_count(item,'{',4);
        Import *r=l->imports+k++;
        r->alias=module_label(string_value(property(item,"alias",'"')));
        r->module=module_label(string_value(property(item,"module",'"')));
        r->id=validate_id(string_value(property(item,"packageId",'"')));
        r->revision=string_value(property(item,"revision",'"'));
    }
    finalize_lock(l);
    if(*at||!equal(l->text,text)) om_fail("E_IMPORT","잠금 파일의 판본 또는 정규 형식을 확인하세요.");
    return l;
}
static ImportLock *read_lock(const char *path) {
    tool_document_location(path);
    const char *text=read_source(path);
    if(source_has_bom) om_fail("E_IMPORT","잠금 파일 앞의 UTF-8 표식을 제거하세요.");
    return parse_lock(text);
}
static void attach_import(Node *n) {
    if(!active_lock||!n->module) return;
    for(int k=0;k<active_lock->count;++k) {
        Import *r=active_lock->imports+k;
        if(!n->unit&&equal(n->module,r->alias))
            om_fail("E_IMPORT","이 패키지의 모듈과 외부 별명이 겹칩니다: %s",r->alias);
        if(n->unit==r->unit&&equal(n->module,r->module)) {
            n->alias=r->alias;
            if(n->visibility==S_PUBLIC) r->found=1;
            break;
        }
    }
}
static void verify_imports(void) {
    if(!active_lock) return;
    for(int k=0;k<active_lock->count;++k) {
        Import *r=active_lock->imports+k;
        if(!r->found) om_fail("E_IMPORT","공개 선언이 없는 모듈입니다: %s",r->module);
    }
}
static char *open_library_bytes(const char *path,char **snapshot) {
    reset_document(); tool_document_location(path); steps=0;
    char *stored=read_limited(path,ONS_LIMIT);
    if(source_has_bom||stored[0]!='{') om_fail("E_IMPORT","의존 파일은 정규 패키지여야 합니다.");
    if(snapshot) *snapshot=stored;
    return load_package(stored);
}
static char *open_library(const char *path) { return open_library_bytes(path,NULL); }
static void export_label(Buffer *b,Node *n,int ids) {
    append(b,"\"name\":"); json_string(b,n->name);
    if(ids) { append(b,",\"id\":"); json_string(b,n->id); }
}
static void export_type(Buffer *b,Type t,int ids) {
    if(ids) write_type(b,t); else json_string(b,types[t].spelling);
}
/* Expose only the contract. Bodies are deliberately absent, and optional
   IDs let editing tools distinguish same-spelled nominal types. */
static int show_exports(int argc,char **argv) {
    int ids=argc>3&&equal(argv[argc-1],"--ids");
    if(argc-ids>4) om_fail("E_VIEW","모듈 하나를 고르거나 이름을 생략하세요.");
    const char *focus=argc-ids==4?module_label(argv[3]):NULL;
    (void)open_library(argv[2]);
    Buffer b={0}; append(&b,"["); int count=0;
    for(Node *n=roots;n;n=n->next) {
        if(n->visibility!=S_PUBLIC||(focus&&!same_module(focus,n->module))) continue;
        if(count++) append(&b,",");
        append(&b,"{\"module\":"); json_string(&b,n->module);
        append(&b,",\"kind\":"); json_string(&b,kind_names[n->kind]);
        append(&b,","); export_label(&b,n,ids);
        if(n->module_construct) append(&b,",\"construct\":\"module\"");
        append(&b,n->kind==K_RECORD?",\"fields\":[":",\"inputs\":[");
        Node *c=n->child;
        for(;c&&(c->kind==K_INPUT||c->kind==K_FIELD);c=c->next) {
            if(c!=n->child) append(&b,",");
            append(&b,"{"); export_label(&b,c,ids); append(&b,",\"type\":");
            export_type(&b,c->declared,ids); append(&b,"}");
        }
        append(&b,"]");
        if(n->kind==K_FUNCTION) {
            append(&b,",\"result\":"); export_type(&b,c->declared,ids);
        }
        append(&b,"}");
    }
    if(focus&&!count) om_fail("E_IMPORT","공개 선언이 없는 모듈입니다: %s",focus);
    append(&b,"]"); puts(b.data); return 0;
}
static int create_lock(int argc,char **argv) {
    ImportLock *l=new_lock((argc-3)/3);
    for(int k=0;k<l->count;++k) {
        char **args=argv+3+k*3;
        Import *r=l->imports+k;
        r->module=module_label(args[1]); r->alias=module_label(args[2]);
        Allocation *base=allocations; size_t bytes=allocated;
        (void)open_library(args[0]);
        int found=0;
        for(Node *n=roots;n;n=n->next)
            if(same_module(n->module,r->module)&&n->visibility==S_PUBLIC) found=1;
        if(!found) om_fail("E_IMPORT","공개 선언이 없는 모듈입니다: %s",r->module);
        Allocation *end=allocations; size_t last=allocated;
        r->id=om_copy(package_id,36); r->revision=om_copy(loaded_revision,64);
        reset_document(); tool_document_location(argv[2]);
        discard_between(base,bytes,end,last);
    }
    finalize_lock(l); publish_file(argv[2],l->text,0,1);
    puts(l->text); return 0;
}
static char *library_body(char *source) {
    char *body=strchr(source,'\n');
    if(!body) om_fail("E_IMPORT","패키지 본문이 없습니다.");
    return body;
}
static void read_library_inputs(ImportLock *l,int count,char **paths,char **snapshots) {
    if(count!=l->units) om_fail("E_IMPORT","잠금 파일에 지정한 각 패키지 파일을 한 번씩 제공하세요.");
    for(int k=0;k<count;++k) {
        Allocation *base=allocations; size_t bytes=allocated;
        char *stored=NULL,*source=open_library_bytes(paths[k],snapshots?&stored:NULL);
        int u=1;
        while(u<=l->units&&!equal(l->libs[u].id,package_id)) ++u;
        if(u>l->units) om_fail("E_IMPORT","잠금 파일에 없는 패키지입니다: %s",package_id);
        Library *lib=&l->libs[u];
        if(!equal(loaded_revision,lib->revision))
            om_fail("E_REVISION","의존 패키지의 판본이 다릅니다: %s",lib->id);
        if(lib->source) om_fail("E_IMPORT","같은 패키지 파일을 두 번 제공했습니다.");
        /* Keep the newline for accurate source positions. Package headers
           cannot contribute metadata or identifiers to the consumer. */
        char *body=library_body(source);
        reset_document(); tool_document_location(paths[k]);
#ifdef OMNIS_READBACK
        if(!snapshots) lib->source=readback_body(base,bytes,body);
#else
        if(!snapshots) lib->source=retain_text(base,bytes,body);
#endif
        else {
            /* Keep exactly the bytes which passed validation, even if another
               process edits a path after this read. Never reopen the file. */
            Allocation *end=allocations;size_t used=allocated;
            snapshots[u]=om_copy(stored,strlen(stored));
            lib->source=om_copy(body,strlen(body));
            discard_between(base,bytes,end,used);
        }
    }
}
static void read_libraries(ImportLock *l,int count,char **paths) {
    read_library_inputs(l,count,paths,NULL);
}
static void check_link(ImportLock *l,char *source,const char *path) {
    reset_document(); steps=0;
    active_lock=l;
    for(int k=0;k<l->count;++k) l->imports[k].found=0;
    tool_document_location(path); parse_document(source);
#if defined(OMNIS_SOURCE_COMPILER) && defined(OMNIS_BOOTSTRAP_NATIVE)
    parse_additional_sources(source,path);
#endif
    if(!node_count) om_fail("E_STRUCTURE","가져온 모듈을 사용할 프로그램이 비었습니다.");
    for(int u=1;u<=l->units;++u) {
        Library *lib=&l->libs[u];
        if(package_id&&equal(lib->id,package_id))
            om_fail("E_IMPORT","자기 패키지를 외부 패키지로 지정할 수 없습니다.");
        int first=node_count;
        tool_document_location(lib->label);
        parse_document(lib->source);
        for(int k=first;k<node_count;++k) nodes[k]->unit=u;
    }
    check_document(); verify_imports();
}
#include "effects.inc"
#include "reader_review.inc"
static void write_link_units(Buffer *out,ImportLock *l,const char *source) {
    append(out,",\"units\":[{\"kind\":\"consumer\",\"sourceTextSha256\":");
    json_string(out,revision_hash(source,strlen(source)));
    if(package_id) { append(out,",\"packageId\":"); json_string(out,package_id); }
    append(out,"}");
    for(int u=1;u<=l->units;++u) {
        Library *lib=&l->libs[u];
        append(out,",{\"kind\":\"package\",\"packageId\":"); json_string(out,lib->id);
        append(out,",\"revision\":"); json_string(out,lib->revision); append(out,"}");
    }
    append(out,"]");
}
static int linked_query(ImportLock *l,const char *source,const char *selector,ImpactScope scope,const char *query,EffectView detail) {
    /* Numeric paths belong to one document. Only the consumer may be
       selected by path; package nodes have globally checked stable IDs. */
    Node *focus=NULL;
    for(int i=0;i<node_count&&!nodes[i]->unit;++i)
        if(equal(nodes[i]->path_text,selector)) { focus=nodes[i]; break; }
    if(!focus&&strlen(selector)==36) focus=node_with_id(validate_id(selector));
    if(!focus) om_fail("E_ID","소비자 문장의 구조번호 또는 연결된 문장의 고정 번호를 확인하세요.");
    Buffer out={0}; append(&out,"{\"lockSha256\":");
    json_string(&out,revision_hash(l->text,strlen(l->text)));
    if(equal(query,"impact-linked")) { append(&out,",\"scope\":"); json_string(&out,scope==IMPACT_CONSUMER?"consumer":"linked"); }
    write_link_units(&out,l,source); append(&out,",");
    if(equal(query,"effects-linked")) return write_effect_query(&out,focus,detail);
    if(equal(query,"review-readers-linked")) return write_reader_review(&out,focus);
    return emit_impact(&out,focus,scope,NULL);
}
static int link_local(int argc,char **argv) {
    int view=equal(argv[1],"show-linked"),bind=equal(argv[1],"bind");
    int first=view?4:5;
    const char *lock=argv[first-2],*path=argv[first-1];
    ImportLock *l=read_lock(lock);
    Editor ed={.view_only=view};
    int end=first+l->units;
    ImpactScope scope=IMPACT_LINKED;
    EffectView detail={0};
    if(equal(argv[1],"effects-linked")&&argc>end) {
        detail=effect_view(argc-end,argv+end); argc=end;
    }
    if(equal(argv[1],"impact-linked")&&argc==end+1&&equal(argv[end],"--consumer-only")) {
        scope=IMPACT_CONSUMER; argc=end;
    }
    if(view&&argc>end) {
        for(int i=end;i<argc;++i) {
            if(equal(argv[i],"--lang")&&!ed.view.language&&i+1<argc) {
                const char *s=argv[++i];
                if(equal(s,"ko")) ed.view.language=IN_KOREAN;
                else if(equal(s,"en")) ed.view.language=IN_ENGLISH;
                else if(equal(s,"both")) ed.view.language=IN_BOTH;
                else om_fail("E_VIEW","표시 언어는 ko, en, both 중 하나입니다.");
            } else if(equal(argv[i],"--compact")&&!ed.view.labels) ed.view.labels=COMPACT_LABELS;
            else if(equal(argv[i],"--explicit")&&!ed.view.labels) ed.view.labels=EXPLICIT_LABELS;
            else om_fail("E_VIEW","보기 옵션을 확인하세요.");
        }
        argc=end;
    }
    read_libraries(l,argc-first,argv+first);
    tool_document_location(path);
    char *source=read_source(path);
    int bom=source_has_bom;
    Allocation *base=allocations; size_t bytes=allocated;
    check_link(l,source,path);
    if(equal(argv[1],"impact-linked")||equal(argv[1],"effects-linked")||equal(argv[1],"review-readers-linked")) {
        tool_document_location(path);
        return linked_query(l,source,argv[2],scope,argv[1],detail);
    }
    if(view||bind) {
        if(view&&package_id) edit_bytes(&ed,0,(size_t)(strchr(source,'\n')+1-source),"");
        char *result=render_document(&ed,source,0);
        if(strlen(result)+(bom?3u:0u)>1024*1024) om_fail("E_RESOURCE","고정 번호가 포함된 소스 크기 한도를 넘습니다.");
        reset_document(); tool_document_location(argv[2]);
        result=retain_text(base,bytes,result);
        check_link(l,result,view?path:argv[2]);
        if(view) {
            if(_setmode(_fileno(stdout),_O_BINARY)==-1||fputs(result,stdout)==EOF||fflush(stdout))
                om_fail("E_IO","보기 출력을 쓸 수 없습니다.");
            return 0;
        }
        publish_file(argv[2],result,bom,1);
    } else {
        Buffer image=encode_obc(path);
        if(equal(argv[1],"verify-link")) {
            tool_document_location(argv[2]);
            if(!same_stored_bytes(wide(argv[2]),image.data,image.length,0))
                om_fail("E_VERIFY","실행 파일을 읽을 수 없거나 지정한 원본으로 만든 결과와 다릅니다.");
            puts("실행 파일이 지정한 자료로 다시 만든 결과와 일치합니다."); return 0;
        }
        publish_bytes(argv[2],image.data,(DWORD)image.length,0,0);
    }
    puts("저장했습니다."); return 0;
}
