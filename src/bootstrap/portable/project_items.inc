/* A session is a particular consumer + canonical lock + ordered address table.
   Paths and display filters never select a declaration. The only mutable objects
   are in-memory copies of checked ONS1 packages, never the linked AST itself. */
#include "probes.inc"
typedef enum { PROJECT_LIST,PROJECT_PLAN,PROJECT_WRITE } ProjectMode;
typedef struct {
    unsigned site,want;
    const char *old,*value,*delta;
    Number before,after;
} ProjectEdit;
typedef struct {
    const char *consumer,*lock,*session,*alias,*match,*expect,*dest;
    char **libraries;
    int units,count;
    unsigned read,start,size,context;
    int relative;
    Probes *probes;
    ProjectEdit changes[OM_ITEM_LIMIT];
} ProjectRequest;
#include "literals.inc"
typedef struct { Node *node,*owner; LiteralTable *table; } ProjectSite;
static unsigned project_length(ProjectSite s) {
    return s.table?s.table->count:s.node->expr->length;
}
static OmItemFact project_facts(ProjectSite s,unsigned site,Number old,Number value,unsigned want) {
    if(s.table) return literal_facts(s.table,site,old,value,want);
    return item_facts(s.node,site,old,value,want);
}
typedef struct {
    ImportLock *base,*next;
    char **packages,*source,*bytes;
    size_t length;
    const char *session,*source_hash,*lock_hash;
    ProjectSite *sites;
    int literals;
    unsigned total;
    unsigned positions[OM_ITEM_LIMIT];
    Buffer report,image;
} Project;

static _Noreturn void project_usage(void) {
    om_fail("E_ARGUMENT","omnis items 사용처 --lock 잠금 --library 패키지 ... [--alias 별명] [--match 기존정수] 또는 --context 첫번호 개수 또는 --session 지문 --read 번호 시작 개수\n"
            "preview-items와 save-items에는 --session 지문 (--set 번호 이전정수 새정수 | --add 번호 이전정수 증감량) [--at 순번] ... 을 지정하고, save-items에만 --expect 검토지문 --out 새폴더를 추가하세요.");
}
static ProjectRequest *project_args(int argc,wchar_t **argv,ProjectMode mode) {
    if(argc<7) project_usage();
    ProjectRequest *p=om_alloc(sizeof(*p));p->consumer=utf8(argv[2]);
    p->libraries=om_alloc(sizeof(char *)*(size_t)argc);
    for(int i=3;i<argc;) {
        const wchar_t *flag=argv[i++];
        if(i>=argc) project_usage();
        const wchar_t *v=argv[i++];
        if(!*v) project_usage();
        if(!wcscmp(flag,L"--lock") && !p->lock) p->lock=utf8(v);
        else if(!wcscmp(flag,L"--library")) p->libraries[p->units++]=utf8(v);
        else if(!wcscmp(flag,L"--session") && !p->session) p->session=utf8(v);
        else if(mode==PROJECT_LIST && !wcscmp(flag,L"--alias") && !p->alias) p->alias=module_label(utf8(v));
        else if(mode==PROJECT_LIST && !wcscmp(flag,L"--match") && !p->match) p->match=utf8(v);
        else if(mode==PROJECT_LIST && !wcscmp(flag,L"--context") && !p->context && i<argc) {
            p->context=item_position(utf8(v));
            p->size=item_position(utf8(argv[i++]));
            if(p->size>OM_ITEM_LIMIT) project_usage();
        } else if(mode==PROJECT_LIST && !wcscmp(flag,L"--read") && !p->read && i+1<argc) {
            p->read=item_position(utf8(v));
            p->start=item_position(utf8(argv[i++]));p->size=item_position(utf8(argv[i++]));
            if(p->size>OM_ITEM_LIMIT) project_usage();
        } else if(mode!=PROJECT_LIST && (!wcscmp(flag,L"--set") || !wcscmp(flag,L"--add")) && i+1<argc) {
            if(p->count==OM_ITEM_LIMIT) om_fail("E_COUNT","한 번에 128곳까지 선택할 수 있습니다.");
            ProjectEdit *e=&p->changes[p->count++];
            e->site=item_position(utf8(v));
            e->old=utf8(argv[i++]);e->value=utf8(argv[i++]);
            e->before=item_integer(e->old);e->after=item_integer(e->value);
            if(!wcscmp(flag,L"--add")) {
                p->relative=1;
                e->delta=e->value;
                e->after=num_binary("+",e->before,e->after);
                e->value=num_text(e->after);
            }
            if(i+1<argc && !wcscmp(argv[i],L"--at")) {e->want=item_position(utf8(argv[i+1]));i+=2;}
        } else if(mode!=PROJECT_LIST && !wcscmp(flag,L"--probe")) {
            if(!p->probes) p->probes=om_alloc(sizeof(*p->probes));
            probe_parse(p->probes,v,argc,argv,&i);
        } else if(mode==PROJECT_WRITE && !wcscmp(flag,L"--expect") && !p->expect) p->expect=utf8(v);
        else if(mode==PROJECT_WRITE && !wcscmp(flag,L"--out") && !p->dest) p->dest=renew_absolute(v);
        else project_usage();
    }
    if(!p->lock || !p->units || (mode!=PROJECT_LIST && (!p->session || !p->count)) ||
       (p->read && (!p->session || p->match || p->alias)) ||
       (p->context && (p->read || p->match || p->alias || (p->context>1 && !p->session))) ||
       (mode==PROJECT_WRITE && (!p->expect || !p->dest))) project_usage();
    return p;
}
static const char *project_hash(const char *s) { return revision_hash(s,strlen(s)); }
static void project_open(Project *p,const ProjectRequest *q) {
    p->base=read_lock(q->lock);
    p->packages=om_alloc(sizeof(char *)*(size_t)(p->base->units+1));
    read_library_inputs(p->base,q->units,q->libraries,p->packages);
    tool_document_location(q->consumer);
    p->bytes=read_file_bytes(q->consumer,1024*1024,&p->length);
    p->source=source_text(p->bytes,p->length);
    p->source_hash=revision_hash(p->bytes,p->length);
    p->lock_hash=project_hash(p->base->text);
    if(q->probes) prepare_commands=keep_expression;
    check_link(p->base,p->source,q->consumer);
    if(q->probes) q->probes->initial=steps;
    Buffer identity={0};
    append(&identity,p->literals?"omnis-literals/1":"omnis-items/1");append(&identity,p->source_hash);append(&identity,p->lock_hash);
    p->sites=om_alloc((size_t)(node_count+1)*sizeof(ProjectSite));
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i];
        if(!n->unit || !n->expr || (!p->literals && !integer_list(n->expr))) continue;
        Node *root=n;while(root->parent) root=root->parent;
        if(!root->alias) continue;
        LiteralTable *table=NULL;
        if(p->literals) {
            table=literal_index(n);
            if(!table) continue;
        } else {
            Expr *v=n->expr->elements;
            while(v && integer_atom(v)) v=v->next_element;
            if(v) continue;
        }
        if(!n->id || !root->id) om_fail("E_ID","연결한 문장의 고정 번호가 없습니다.");
        p->sites[++p->total]=(ProjectSite){n,root,table};
        append(&identity,p->base->libs[n->unit].id);append(&identity,n->id);
    }
    p->session=revision_hash(identity.data,identity.length);
    tool_document_location(q->consumer);
    if(q->session && !equal(q->session,p->session))
        om_fail("E_SNAPSHOT","사용처, 잠금 또는 선택 목록이 달라졌습니다. 목록을 다시 확인하세요.");
}
static ProjectSite project_site(Project *p,unsigned i) {
    if(i<1 || i>p->total) om_fail("E_SITE","이 판본에 해당 목록 번호가 없습니다.");
    return p->sites[i];
}
static void project_row(Buffer *b,Project *p,unsigned i) {
    ProjectSite site=project_site(p,i);Node *n=site.node,*f=site.owner;
    append(b,"{\"site\":");integer_text(b,(int)i);
    append(b,",\"alias\":");json_string(b,f->alias);
    append(b,",\"module\":");json_string(b,f->module);
    append(b,",\"function\":");json_string(b,f->name);
    append(b,",\"statement\":");write_location(b,n,1);
    append(b,",\"length\":");integer_text(b,(int)project_length(site));
    if(site.table) {
        append(b,",\"functionId\":");json_string(b,f->id);
        append(b,",\"ancestors\":[");
        for(Node *a=n->parent;a && a!=f;a=a->parent) {
            if(a!=n->parent) append(b,",");
            write_location(b,a,1);
        }
        append(b,"]");
    }
}
static void project_values(Buffer *b,ProjectSite site,unsigned start,unsigned count) {
    if(site.table) {literal_page(b,site.table,start,count);return;}
    Node *n=site.node;
    append(b,",\"values\":[");
    unsigned at=0,used=0;
    for(Expr *v=n->expr->elements;v && used<count;v=v->next_element) if(++at>=start) {
        if(used++) append(b,",");
        json_string(b,num_text(item_literal(v)));
    }
    append(b,"]");
}
/* Fetch only the requested page. The exact same checked dependency traversal
   serves both discovery and the final receipt. No user code runs here. */
static void project_context(Project *p,const ProjectRequest *q) {
    if(q->context>p->total && (p->total || q->context!=1))
        om_fail("E_SITE","첫 번호가 현재 목록 범위를 벗어납니다.");
    Buffer *b=&p->report;
    append(b,p->literals?"{\"format\":\"omnis-literal-context/1\",\"session\":" :
                         "{\"format\":\"omnis-item-context/1\",\"session\":");json_string(b,p->session);
    append(b,",\"total\":");integer_text(b,(int)p->total);
    append(b,",\"first\":");integer_text(b,(int)q->context);
    append(b,",\"rows\":[");
    ImpactGraph graph=impact_graph();
    Selection users=empty_selection();
    unsigned i=q->context;
    for(;i<=p->total && i-q->context<q->size;++i) {
        Node *n=p->sites[i].node;
        Allocation *mark=allocations;size_t used=allocated;
        ImpactTrace trace=impact_trace(&graph,n);
        memcpy(users.seen,trace.affected.seen,(size_t)node_count);
        release_since(mark,used);
        if(i!=q->context) append(b,",");
        project_row(b,p,i);
        project_values(b,p->sites[i],1,OM_ITEM_LIMIT);
        append(b,",\"moreValues\":");append(b,project_length(p->sites[i])>OM_ITEM_LIMIT?"true":"false");
        append(b,",\"consumers\":");write_selection(b,&users,1,IMPACT_CONSUMER);
        append(b,"}");
    }
    append(b,"],\"moreSites\":");append(b,i<=p->total?"true":"false");append(b,"}");
}
static void project_list(Project *p,const ProjectRequest *q) {
    if(q->context) {project_context(p,q);return;}
    Buffer *b=&p->report;
    append(b,p->literals?"{\"format\":\"omnis-literals/1\",\"session\":" :
                         "{\"format\":\"omnis-items/1\",\"session\":");json_string(b,p->session);
    append(b,",\"total\":");integer_text(b,(int)p->total);
    if(q->read) {
        ProjectSite site=project_site(p,q->read);
        if(q->start>project_length(site)) om_fail("E_INDEX","첫 칸이 목록을 벗어납니다.");
        append(b,",\"row\":");project_row(b,p,q->read);
        append(b,",\"start\":");integer_text(b,(int)q->start);
        project_values(b,site,q->start,q->size);
        if(site.table) {
            append(b,",\"expression\":");write_expression(b,site.node->expr);
        }
        append(b,"}}"); return;
    }
    Number old={0}; if(q->match) old=item_integer(q->match);
    append(b,",\"rows\":[");int found=0;
    for(unsigned i=1;i<=p->total;++i) {
        ProjectSite s=p->sites[i];
        if(q->alias && !equal(s.owner->alias,q->alias)) continue;
        OmItemFact fact={0};
        if(q->match) {
            fact=project_facts(s,i,old,old,0);
            if(!fact.hits) continue;
        }
        if(found++) append(b,",");
        project_row(b,p,i);
        if(q->match) {
            append(b,",\"matches\":");integer_text(b,(int)fact.hits);
            if(fact.hits==1) {append(b,",\"position\":");integer_text(b,(int)fact.chosen);}
        }
        append(b,"}");
    }
    append(b,"]}");
}

/* Resolve every position in the original graph, never in the result of an
   earlier operation. Save a union of the static declaration dependencies. */
static void project_plan(Project *p,const ProjectRequest *q) {
    Node *selected[OM_ITEM_LIMIT];OmItemFact facts[OM_ITEM_LIMIT];
    for(int i=0;i<q->count;++i) {
        const ProjectEdit *e=q->changes+i;
        selected[i]=project_site(p,e->site).node;
        facts[i]=project_facts(p->sites[e->site],e->site,e->before,e->after,e->want);
    }
    item_positions(selected,facts,q->count,p->positions);
    Buffer *b=&p->report;
    append(b,q->probes?(p->literals?"{\"format\":\"omnis-literal-plan/2\",\"session\":" :
                                   "{\"format\":\"omnis-item-plan/3\",\"session\":"):
             p->literals?"{\"format\":\"omnis-literal-plan/1\",\"session\":" :
             q->relative?"{\"format\":\"omnis-item-plan/2\",\"session\":" :
                         "{\"format\":\"omnis-item-plan/1\",\"session\":");
    json_string(b,p->session);
    append(b,",\"sourceSha256\":");json_string(b,p->source_hash);
    append(b,",\"lockSha256\":");json_string(b,p->lock_hash);
    append(b,",\"changes\":[");
    ImpactGraph graph=impact_graph();
    Selection roots_seen=empty_selection(),visited=empty_selection();
    for(int i=0;i<q->count;++i) {
        const ProjectEdit *e=q->changes+i;
        Node *n=selected[i];
        if(!visited.seen[n->document_index]) {
            select_node(&visited,n);
            Allocation *mark=allocations;size_t used=allocated;
            ImpactTrace trace=impact_trace(&graph,n);
            for(size_t j=0;j<trace.affected.count;++j) {
                Node *user=trace.affected.nodes[j];
                if(!user->parent) select_node(&roots_seen,user);
            }
            release_since(mark,used);
        }
        if(i) append(b,",");
        project_row(b,p,e->site);
        if(p->literals) {
            append(b,",\"literalPath\":");
            json_string(b,p->sites[e->site].table->entry[p->positions[i]-1].path);
        }
        append(b,",\"packageId\":");json_string(b,p->base->libs[n->unit].id);
        append(b,",\"position\":");integer_text(b,(int)p->positions[i]);
        append(b,",\"explicit\":");append(b,e->want?"true":"false");
        append(b,",\"old\":");json_string(b,e->old);
        append(b,",\"new\":");json_string(b,e->value);
        if(e->delta) {append(b,",\"delta\":");json_string(b,e->delta);}
        append(b,"}");
    }
    append(b,"],\"affectedRoots\":");write_selection(b,&roots_seen,1,IMPACT_LINKED);
}
/* Rehydrate the exact original package, including package and node extensions.
   Recompute a single canonical lock only after all affected units round trip. */
static void project_revise(Project *p,const ProjectRequest *q) {
    ImportLock *old=p->base,*next=new_lock(old->count);
    p->next=next;
    for(int i=0;i<old->count;++i) next->imports[i]=old->imports[i];
    active_lock=NULL;reset_document();
    for(int u=1;u<=old->units;++u) {
        Library *lib=old->libs+u;
        next->libs[u].source=lib->source;
        int changed=0;
        for(int i=0;i<q->count;++i)
            if(p->sites[q->changes[i].site].node->unit==u) changed=1;
        if(!changed) continue;
        Allocation *mark=allocations;size_t used=allocated;
        tool_document_location(lib->label);steps=0;
        (void)load_package(p->packages[u]);
        if(!equal(package_id,lib->id)||!equal(loaded_revision,lib->revision))
            om_fail("E_REVISION","원래 패키지와 판본을 복원할 수 없습니다.");
        LiteralTable **fresh=p->literals?om_alloc((p->total+1)*sizeof(*fresh)):NULL;
        Expr *pending[OM_ITEM_LIMIT]={0};
        for(int i=0;i<q->count;++i) {
            const ProjectEdit *e=q->changes+i;
            Node *address=p->sites[e->site].node;
            if(address->unit!=u) continue;
            Node *target=node_with_id(address->id);
            if(!target) om_fail("E_ID","선택한 문장을 원래 패키지에서 찾을 수 없습니다.");
            if(p->literals)
                pending[i]=literal_target(target,p->sites[e->site].table,&fresh[e->site],
                                          p->positions[i],e->before);
            else write_item(target,p->positions[i],e->before,e->after);
        }
        /* Resolve every literal before changing the shape of a signed atom. */
        for(int i=0;i<q->count;++i)
            if(pending[i]) put_integer(pending[i],q->changes[i].after);
        char *stored=serialize_package();
        reset_document();tool_document_location(lib->label);steps=0;
        char *body=library_body(load_package(stored));
        if(!equal(package_id,lib->id)||equal(loaded_revision,lib->revision))
            om_fail("E_REVISION","수정 후 패키지 번호와 판본을 확인할 수 없습니다.");
        Allocation *end=allocations;size_t prior=allocated;
        p->packages[u]=om_copy(stored,strlen(stored));
        next->libs[u].source=om_copy(body,strlen(body));
        const char *rev=om_copy(loaded_revision,64);
        for(int i=0;i<next->count;++i) if(next->imports[i].unit==u) next->imports[i].revision=rev;
        reset_document();tool_document_location(q->consumer);
        discard_between(mark,used,end,prior);
    }
    finalize_lock(next);
}
static void project_check(Project *p,const ProjectRequest *q) {
    Editor sites=external_sites();
    EffectGraph effects=effect_graph();
    if(q->probes) probes_before(q->probes,p->source,&effects);
    project_revise(p,q);
    prepare_commands=keep_expression;
    check_link(p->next,p->source,"program.omni");
    Buffer refs={0},delta={0};
    write_site_changes(&refs,sites,external_sites());
    EffectGraph updated=effect_graph();
    write_effect_changes(&delta,&effects,&updated);
    if(refs.length||delta.length) om_fail("E_CONTRACT","수정 전후의 외부 참조나 작업 효과가 다릅니다.");
    Buffer *b=&p->report;
    append(b,",\"nextLockSha256\":");json_string(b,project_hash(p->next->text));
    append(b,",\"packages\":[");
    for(int u=1;u<=p->next->units;++u) {
        Library *before=p->base->libs+u,*after=p->next->libs+u;
        if(u>1) append(b,",");
        append(b,"{\"unit\":");integer_text(b,u);
        append(b,",\"packageId\":");json_string(b,before->id);
        append(b,",\"before\":");json_string(b,before->revision);
        append(b,",\"after\":");json_string(b,after->revision);
        append(b,"}");
    }
    if(q->probes) probes_check(q->probes,&updated);
    p->image=verified_image(p->source,"program.omni");
    append(b,"],\"imageSha256\":");json_string(b,revision_hash(p->image.data,p->image.length));
    if(q->probes) probes_report(b,q->probes);
    const char *ticket=revision_hash(b->data,b->length);
    if(q->expect && !equal(q->expect,ticket))
        om_fail("E_EXPECT","검토한 묶음과 다릅니다. 수정 목록과 연결 상태를 다시 확인하세요.");
    append(b,",\"ticket\":");json_string(b,ticket);append(b,"}");
}

/* Only our process-generated temporary directory and completed files are
   eligible for rollback. Never move over an existing project. */
typedef struct { const wchar_t *folder,**paths;int count,owned; } ProjectStage;
static ProjectStage item_stage;
static void project_cleanup(void) {
    if(!item_stage.owned) return;
    while(item_stage.count) DeleteFileW(item_stage.paths[--item_stage.count]);
    if(!RemoveDirectoryW(item_stage.folder))
        fputs("E_PROJECT_CLEANUP: 임시 결과 폴더를 정리하지 못했습니다.\n",stderr);
}
static void project_file(const char *dir,const char *name,const char *data,size_t bytes) {
    const char *path=renew_join(dir,name);
    const wchar_t *path_w=wide(path);
    publish_bytes(path,data,(DWORD)bytes,0,0);
    item_stage.paths[item_stage.count++]=path_w;
}
static void project_save(Project *p,const ProjectRequest *q) {
    const wchar_t *destination=wide(q->dest);
    if(GetFileAttributesW(destination)!=INVALID_FILE_ATTRIBUTES || GetLastError()!=ERROR_FILE_NOT_FOUND)
        om_fail("E_IO","기존 폴더 안에 새 결과 폴더 이름을 지정하세요.");
    const char *dir=join_text(q->dest,".omnis-",fresh_uuid());
    item_stage.folder=wide(dir);
    item_stage.paths=om_alloc((size_t)(p->next->units+3)*sizeof(wchar_t *));
    if(atexit(project_cleanup) || !CreateDirectoryW(item_stage.folder,NULL))
        om_fail("E_IO","결과를 준비할 임시 폴더를 만들 수 없습니다.");
    item_stage.owned=1;
    project_file(dir,"program.omni",p->bytes,p->length);
    project_file(dir,"omnis.lock",p->next->text,strlen(p->next->text));
    for(int u=1;u<=p->next->units;++u)
        project_file(dir,p->next->libs[u].label,p->packages[u],strlen(p->packages[u]));
    project_file(dir,"program.obc",p->image.data,p->image.length);
    if(!MoveFileExW(item_stage.folder,destination,MOVEFILE_WRITE_THROUGH))
        om_fail("E_IO","새 프로젝트 폴더를 저장할 수 없습니다. 기존 경로는 유지합니다.");
    item_stage.owned=0;
}
static int portable_items(int argc,wchar_t **argv,ProjectMode mode,int literals) {
    atexit(cleanup);
    ProjectRequest *q=project_args(argc,argv,mode);
    open_standalone_checker(NULL,NULL);
    Project p={.literals=literals};project_open(&p,q);
    if(mode==PROJECT_LIST) project_list(&p,q);
    else {
        project_plan(&p,q);
        project_check(&p,q);
        if(mode==PROJECT_WRITE) {
            if(q->probes && q->probes->failed)
                om_fail("E_PROBE","%d번째 검산을 통과하지 못해 저장하지 않았습니다.",q->probes->failed);
            project_save(&p,q);
        }
    }
    if(puts(p.report.data)==EOF||fflush(stdout)) om_fail("E_IO","목록 검토 결과를 출력할 수 없습니다.");
    return 0;
}
