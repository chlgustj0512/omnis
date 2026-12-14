/* Checked numeric changes across a linked project. The native artifact is
   closed under a subsequent edit: source, canonical lock, packages, image
   and every dimension declaration are published by one directory rename. */
typedef struct {
    const char *file,*id,*revision,*text,*hash,*next,*after;
    size_t offset;
} LinkedTable;
static _Noreturn void linked_usage(void) {
    om_fail("E_ARGUMENT","앱 --app 앱단위표 --check 단위표 ... --edit [--basis 목표지문] --lock 잠금 --library 꾸러미 ... --session 목록지문 --set 번호 이전 새값 --at 순번 [--probe ... | --case ...]");
}
static void linked_load(Project *p,int count,const char **files,LinkedTable *t) {
    if(count!=p->base->units) linked_usage();
    for(int i=0;i<=count;i++) {
        const char *file=files[i];
        tool_document_location(file);
        const char *text=read_source(file);
        if(source_has_bom) om_fail("E_UNIT_SYNTAX","단위표 앞의 UTF-8 표식을 제거하세요.");
        char *copy=om_copy(text,strlen(text)),*cursor=copy,*id=NULL,*rev=NULL;
        while(*cursor&&!id) {
            char *line=cursor;
            while(*cursor&&*cursor!='\n') cursor++;
            if(*cursor) *cursor++=0;
            char *head=unit_field(&line);
            if(!head) continue;
            if(!equal(head,"omnis-units/1")||!(id=unit_field(&line))||!(rev=unit_field(&line))||unit_field(&line))
                unit_syntax();
        }
        if(!id||!rev) unit_syntax();
        int u=0;
        if(i) {
            for(u=1;u<=count&&!equal(p->base->libs[u].id,id);u++) {}
            if(u>count) om_fail("E_UNIT_STALE","잠금에 없는 꾸러미의 단위표입니다.");
        } else if(!equal(id,"app")) unit_syntax();
        if(t[u].text) om_fail("E_UNIT_DUPLICATE","한 꾸러미의 단위표가 두 번 지정됐습니다.");
        if(!equal(rev,u?p->base->libs[u].revision:project_hash(p->source)))
            om_fail("E_UNIT_STALE","단위표가 현재 판본과 다릅니다.");
        t[u]=(LinkedTable){.file=file,.id=id,.revision=rev,.text=text,.hash=project_hash(text),.offset=(size_t)(rev-copy)};
    }
}
static UnitCheck *linked_solve(Project *p,ProjectRequest *q,LinkedTable *tables,int after) {
    Project graph=*p;
    if(after) graph.base=p->next;
    goal_relink(&graph,q);
    for(int i=0;i<node_count;i++) if(!nodes[i]->unit&&!nodes[i]->id)
        nodes[i]->id=join_text("app-",nodes[i]->path_text,"");
    UnitCheck *all=om_alloc(sizeof(*all)),*part=om_alloc(sizeof(*part));
    all->one=num_literal("1");all->zero=num_literal("0");
    unit_walk(all,1);
    for(int u=0;u<=graph.base->units;u++) {
        LinkedTable *t=tables+u;
        tool_document_location(t->file);
        package_id=u?graph.base->libs[u].id:"app";
        loaded_revision=u?graph.base->libs[u].revision:project_hash(p->source);
        const char *text=after?t->next:t->text;
        project_unit_scope(part,all,u);
        unit_read(part,om_copy(text,strlen(text)));
        memcpy(all->base,part->base,sizeof(all->base));
        all->bases=part->bases;
        int j=0;
        for(int i=0;i<all->count;i++) {
            UnitSite *s=all->sites+i;
            if(s->node->unit!=u) continue;
            *s=part->sites[j++];
            if(s->variable>=0) {
                if(all->vars==U_VARS) unit_limit();
                s->variable=all->vars;
                all->unknown[all->vars++]=s;
            }
        }
    }
    all->width=all->bases+all->vars;
    tool_document_location(q->consumer);
    unit_walk(all,0);unit_solve(all);
    return all;
}
static int linked_match(Project *p,ProjectRequest *q,const UnitSite *s) {
    for(int i=0;i<q->count;i++) {
        ProjectSite slot=p->sites[q->changes[i].site];
        if(slot.node->unit==s->node->unit && equal(slot.node->id,s->node->id) &&
           equal(slot.table->entry[p->positions[i]-1].path,s->path)) return i;
    }
    return -1;
}
/* Preserve whitespace and user comments byte for byte. Replace generated
   value hints only when the whole comment matches the original template. */
static void linked_refresh(Project *p,ProjectRequest *q,UnitCheck *old,LinkedTable *tables) {
    for(int u=0;u<=p->base->units;u++) {
        LinkedTable *t=tables+u;
        t->next=t->text;t->after=t->hash;
        if(!u||equal(t->revision,p->next->libs[u].revision)) continue;
        char *fresh=om_copy(t->text,strlen(t->text));
        memcpy(fresh+t->offset,p->next->libs[u].revision,64);
        Buffer out={0};
        const char *start=fresh;
        while(*start) {
            const char *end=strchr(start,'\n');
            if(!end) end=start+strlen(start);
            const char *stop=end;
            if(stop>start&&stop[-1]=='\r') stop--;
            const char *hash=memchr(start,'#',(size_t)(stop-start));
            int edit=-1;size_t prior_length=0;
            if(hash) {
                char *line=om_copy(start,(size_t)(hash-start));
                char *id=unit_field(&line),*path=unit_field(&line);
                if(id&&path) for(int k=0;k<old->count;k++) {
                    UnitSite *s=old->sites+k;
                    Node *n=s->node;
                    if(n->unit!=u||!s->atom||!equal(n->id,id)||!equal(s->path,path)) continue;
                    int index=linked_match(p,q,s);
                    if(index<0) break;
                    Buffer note={0};
                    append(&note,"# ");json_string(&note,unit_owner(n)->name);
                    append(&note," ");append(&note,n->path_text);
                    append(&note," ");append(&note,kind_names[n->kind]);
                    append(&note," = ");append(&note,unit_value(s->atom));
                    prior_length=strlen(unit_value(s->atom));
                    if(note.length==(size_t)(stop-hash)&&!memcmp(note.data,hash,note.length)) edit=index;
                    break;
                }
            }
            if(edit>=0) {
                append(&out,om_copy(start,(size_t)(stop-start)-prior_length));
                append(&out,q->changes[edit].value);
            } else append(&out,om_copy(start,(size_t)(stop-start)));
            if(stop!=end) append(&out,"\r");
            if(*end) append(&out,"\n");
            start=end+(*end?1:0);
        }
        if(out.length>1024*1024) unit_limit();
        t->next=out.data;t->after=project_hash(t->next);
    }
}
static _Noreturn void linked_mismatch(void) {
    om_fail("E_UNIT_DRIFT","수정 전후의 입력·출력·식 경로·단위 또는 선택 범위가 달라졌습니다.");
}
static void linked_compare(Project *p,ProjectRequest *q,UnitCheck *old,UnitCheck *next) {
    if(old->count!=next->count||old->vars!=next->vars||old->bases!=next->bases) linked_mismatch();
    for(int i=0;i<old->bases;i++) if(!equal(old->base[i],next->base[i])) linked_mismatch();
    int seen[OM_ITEM_LIMIT]={0};
    for(int k=0;k<old->count;k++) {
        UnitSite *s=old->sites+k,*r=next->sites+k;
        Node *a=s->node,*b=r->node;
        if(a->unit!=b->unit||!equal(a->id,b->id)||a->kind!=b->kind||!equal(s->path,r->path)
           ||s->variable!=r->variable||!!s->atom!=!!r->atom||memcmp(s->powers,r->powers,sizeof(s->powers))) linked_mismatch();
        if(!s->atom) continue;
        int i=linked_match(p,q,s);
        if(i<0) {
            if(!equal(unit_value(s->atom),unit_value(r->atom))) linked_mismatch();
        } else if(seen[i]++||!equal(unit_value(s->atom),q->changes[i].old)
                  ||!equal(unit_value(r->atom),q->changes[i].value)) linked_mismatch();
    }
    for(int i=0;i<q->count;i++) if(!seen[i]) linked_mismatch();
}
static void linked_publish(Project *p,ProjectRequest *q,LinkedTable *t) {
    const wchar_t *dest=wide(q->dest);
    if(GetFileAttributesW(dest)!=INVALID_FILE_ATTRIBUTES||GetLastError()!=ERROR_FILE_NOT_FOUND)
        om_fail("E_IO","기존 경로는 덮어쓰지 않습니다. 새 폴더 이름을 지정하세요.");
    const char *dir=join_text(q->dest,".omnis-",fresh_uuid());
    item_stage.folder=wide(dir);
    item_stage.paths=om_alloc((size_t)(2*p->next->units+4)*sizeof(wchar_t *));
    if(atexit(project_cleanup)||!CreateDirectoryW(item_stage.folder,NULL)) om_fail("E_IO","준비 폴더를 만들지 못했습니다.");
    item_stage.owned=1;
    project_file(dir,"program.omni",p->bytes,p->length);
    project_file(dir,"omnis.lock",p->next->text,strlen(p->next->text));
    project_file(dir,"program.obc",p->image.data,p->image.length);
    project_file(dir,"app.units",t->text,strlen(t->text));
    for(int u=1;u<=p->next->units;u++) {
        Library *lib=p->next->libs+u;
        project_file(dir,lib->label,p->packages[u],strlen(p->packages[u]));
        project_file(dir,join_text(lib->id,".units",""),t[u].next,strlen(t[u].next));
    }
    if(!MoveFileExW(item_stage.folder,dest,MOVEFILE_WRITE_THROUGH)) om_fail("E_IO","사본을 새 폴더에 저장하지 못했습니다.");
    item_stage.owned=0;
}
static int portable_successor(int argc,wchar_t **argv,int save) {
    if(argc<9||wcscmp(argv[3],L"--app")) linked_usage();
    const char **files=om_alloc(sizeof(*files)*(size_t)argc);
    files[0]=utf8(argv[4]);
    int at=5,count=0;
    while(at+1<argc&&!wcscmp(argv[at],L"--check")) {files[++count]=utf8(argv[at+1]);at+=2;}
    if(at>=argc||wcscmp(argv[at++],L"--edit")||!count) linked_usage();
    Goals *g=NULL;
    const char *basis=NULL;
    int split=argc;
    if(at+1<argc&&!wcscmp(argv[at],L"--basis")) {
        g=om_alloc(sizeof(*g));
        basis=utf8(argv[at+1]);at+=2;
        split=at;
        while(split<argc&&wcscmp(argv[split],L"--case")) split++;
        goal_parse(g,argc,argv,split);
    }
    wchar_t **clean=om_alloc((size_t)argc*sizeof(*clean));
    for(int i=0;i<3;i++) clean[i]=argv[i];
    for(int i=at;i<split;i++) clean[3+i-at]=argv[i];
    ProjectRequest *q=project_args(3+split-at,clean,save?PROJECT_WRITE:PROJECT_PLAN);
    const char *expected=q->expect;q->expect=NULL;
    if(g&&q->probes) linked_usage();
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    Project p={.literals=1};project_open(&p,q);
    LinkedTable *tables=om_alloc(((size_t)p.base->units+1)*sizeof(*tables));
    linked_load(&p,count,files,tables);
    Buffer report={0};
    append(&report,"{\"format\":\"omnis-linked-plan/1\",\"plan\":");
    if(g) {
        goal_baseline(g,&p);
        if(!equal(basis,g->basis)) om_fail("E_GOAL_STALE","판본과 검사 기준을 다시 확인하세요.");
        if(!g->changed) om_fail("E_GOAL_INERT","달라지는 입력이 없습니다.");
        Buffer results=goal_candidate(g,&p,q);
        append(&report,p.report.data);append(&report,",\"contract\":");append(&report,g->spec.data);
        append(&report,",\"results\":[");append(&report,results.data);append(&report,"]");
    } else {
        project_plan(&p,q);project_check(&p,q);append(&report,p.report.data);
    }
    int passed=g?!g->failed:(!q->probes||!q->probes->failed);
    UnitCheck *old=linked_solve(&p,q,tables,0);
    linked_refresh(&p,q,old,tables);
    UnitCheck *next=linked_solve(&p,q,tables,1);
    linked_compare(&p,q,old,next);
    append(&report,",\"checkedSites\":");integer_text(&report,old->count);
    append(&report,",\"inferred\":");integer_text(&report,old->vars);
    append(&report,",\"tables\":[");
    for(int i=0;i<=count;i++) {
        if(i) append(&report,",");
        append(&report,"{\"package\":");json_string(&report,tables[i].id);
        append(&report,",\"before\":");json_string(&report,tables[i].hash);
        append(&report,",\"after\":");json_string(&report,tables[i].after);append(&report,"}");
    }
    append(&report,"],\"behavior\":");json_string(&report,g?"goals":q->probes?"probes":"unchecked");
    append(&report,",\"checksPassed\":");append(&report,passed?"true":"false");
    const char *ticket=revision_hash(report.data,report.length);
    append(&report,",\"ticket\":");json_string(&report,ticket);append(&report,"}");
    if(save) {
        if(!expected||!equal(expected,ticket)) om_fail("E_EXPECT","검토한 사본과 다릅니다. 단위표와 수정 내용을 다시 확인하세요.");
        if(!passed) om_fail("E_PROBE","행동 검사를 통과하지 못해 저장하지 않았습니다.");
        linked_publish(&p,q,tables);
    }
    if(puts(report.data)==EOF||fflush(stdout)) om_fail("E_IO","검토 결과를 표시할 수 없습니다.");
    return 0;
}
