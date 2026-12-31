/* A project can describe HOW a result should change before anyone chooses
   an edit. Execute the rule only in the unmodified, verified image. Never
   serialize a runtime value back to source or carry a type handle across
   loads. The existing probe_state encoder preserves unknown/none/failure. */
typedef struct {
    const char *entry,*rule,*args[MAX_PARAMS],*extra[MAX_PARAMS];
    int argc,extras,protect,affected;
    const char *type,*before,*target,*prior_state,*goal_state;
} GoalCase;

typedef struct {
    GoalCase rows[OM_ITEM_LIMIT];
    int count,changed,failed;
    Buffer spec;
    const char *basis;
} Goals;

static _Noreturn void goal_syntax(void) {
    om_fail("E_GOAL_ARGUMENT","마지막에 --case 함수 [--arg 값 ...] --by 목표함수 [--with 값 ...] 또는 --case 함수 [--arg 값 ...] --keep 또는 --protect 를 지정하세요.");
}

static const char *goal_token(int argc,wchar_t **argv,int *at) {
    if(*at>=argc||!*argv[*at]) goal_syntax();
    return utf8(argv[(*at)++]);
}

static void goal_parse(Goals *g,int argc,wchar_t **argv,int at) {
    while(at<argc) {
        if(wcscmp(argv[at++],L"--case")) goal_syntax();
        if(g->count==OM_ITEM_LIMIT) om_fail("E_COUNT","목표 검사는 128개까지 지정할 수 있습니다.");
        GoalCase *c=g->rows+g->count++;
        c->entry=goal_token(argc,argv,&at);
        while(at<argc&&!wcscmp(argv[at],L"--arg")) {
            if(c->argc==MAX_PARAMS) goal_syntax();
            ++at;c->args[c->argc++]=goal_token(argc,argv,&at);
        }
        if(at<argc&&!wcscmp(argv[at],L"--keep")) {++at;continue;}
        if(at<argc&&!wcscmp(argv[at],L"--protect")) {c->protect=1;++at;continue;}
        if(at>=argc||wcscmp(argv[at++],L"--by")) goal_syntax();
        c->rule=goal_token(argc,argv,&at);
        while(at<argc&&!wcscmp(argv[at],L"--with")) {
            if(c->extras==MAX_PARAMS) goal_syntax();
            ++at;c->extra[c->extras++]=goal_token(argc,argv,&at);
        }
        if(c->argc+1+c->extras>MAX_PARAMS) goal_syntax();
    }
    if(!g->count) goal_syntax();
}

static void goal_signature(const GoalCase *c,int index,const EffectGraph *effects) {
    int f=find_callable(c->entry);
    Function *subject=functions+f;
    if(subject->params!=c->argc) om_fail("E_GOAL_TYPE","%d번째 검사 입력 수를 확인하세요.",index);
    for(int j=0;j<=(c->rule!=NULL);++j) {
        int fn=j?find_callable(c->rule):f;
        for(int op=0;op<FX_COUNT;++op) for(int ctx=0;ctx<FX_CONTEXTS;++ctx)
            if(effects->fn[fn].reaches[op][ctx].step)
                om_fail("E_PROBE_EFFECT","%d번째 %s에 실행 효과가 있습니다. %s",index,j?"목표함수":"검사함수",effect_names[op]);
        if(!j) continue;
        Function *rule=functions+fn;
        if(rule->params!=c->argc+1+c->extras||rule->result!=subject->result||
           rule->inputs[c->argc]->declared!=subject->result)
            om_fail("E_GOAL_TYPE","%d번째 목표함수에 원래 입력, 원래 결과, 추가값 순서로 전달하고 같은 종류의 결과를 반환하세요.",index);
        for(int k=0;k<c->argc;++k)
            if(rule->inputs[k]->declared!=subject->inputs[k]->declared)
                om_fail("E_GOAL_TYPE","%d번째 목표함수와 검사함수의 입력 종류가 다릅니다.",index);
    }
}

/* Evaluate positional data once. Pin the original arguments through the
   subject call. At the second entry gc_begin puts the complete old graph
   outside its collection range. Only owned state encodings escape. */
static void goal_eval(GoalCase *c,int original,Buffer *results,int index,Goals *g) {
    Allocation *base=allocations;size_t bytes=allocated;
    int f=find_callable(c->entry);
    Function *subject=functions+f;
    const char *type=type_name(subject->result);
    if(subject->params!=c->argc||(!original&&!equal(c->type,type)))
        om_fail("E_CONTRACT","검사 함수의 입출력이 달라졌습니다.");
    Expr *data[MAX_PARAMS]={0};
    Value args[MAX_PARAMS]={0};
    int slots[MAX_PARAMS];
    for(int i=0;i<MAX_PARAMS;++i) slots[i]=i;
    for(int i=0;i<c->argc;++i) data[i]=entry_data(c->args[i],subject->inputs[i]->declared);
    (void)prepare_entry(f,1,args,data);
    GcRoot roots;
    gc_push(&roots,args,c->argc);
    Value answer=run_core_args(f,c->argc?args:NULL,c->argc?slots:NULL);
    gc_pop(&roots);
    if(task_run->temps) om_fail("E_INTERNAL","검사 후 임시 참조가 남았습니다.");
    Buffer text={0},state={0};
    render_value(&text,answer,1);
    probe_state(&state,answer,0);
    if(original) {
        Buffer wanted=text,key=state;
        if(c->rule) {
            int r=find_callable(c->rule);
            Function *rule=functions+r;
            if(rule->params!=c->argc+1+c->extras||rule->result!=subject->result||
               rule->inputs[c->argc]->declared!=subject->result)
                om_fail("E_GOAL_TYPE","실행 파일의 목표함수 종류가 다릅니다.");
            for(int i=0;i<c->argc;++i)
                if(rule->inputs[i]->declared!=subject->inputs[i]->declared)
                    om_fail("E_GOAL_TYPE","실행 파일의 검사 입력 종류가 다릅니다.");
            args[c->argc]=answer;
            Expr *values[MAX_PARAMS]={0};
            for(int i=0;i<c->extras;++i) {
                int j=c->argc+1+i;
                values[j]=entry_data(c->extra[i],rule->inputs[j]->declared);
            }
            (void)prepare_entry(r,1,args,values);
            Value target=run_prepared_entry(r,1,args,slots);
            wanted=(Buffer){0};key=(Buffer){0};
            render_value(&wanted,target,1);
            probe_state(&key,target,0);
        }
        Allocation *end=allocations;size_t used=allocated;
        c->type=om_copy(type,strlen(type));
        c->before=om_copy(text.data,text.length);
        c->prior_state=om_copy(state.data,state.length);
        c->target=c->rule?om_copy(wanted.data,wanted.length):c->before;
        c->goal_state=c->rule?om_copy(key.data,key.length):c->prior_state;
        if(!equal(c->prior_state,c->goal_state)) ++g->changed;
        discard_between(base,bytes,end,used);
    } else {
        int pass=!c->affected&&equal(c->goal_state,state.data);
        if(!pass&&!g->failed) g->failed=index;
        Allocation *end=allocations;size_t used=allocated;
        if(index>1) append(results,",");
        append(results,"{\"actual\":");json_string(results,text.data);
        append(results,",\"sameState\":");append(results,equal(c->prior_state,state.data)?"true":"false");
        if(c->protect) {append(results,",\"affected\":");append(results,c->affected?"true":"false");}
        append(results,",\"pass\":");append(results,pass?"true}":"false}");
        discard_between(base,bytes,end,used);
    }
    gc_begin();
}

static void goal_fields(Buffer *b,int n,const char **items) {
    append(b,"[");
    for(int j=0;j<n;++j) {
        if(j) append(b,",");
        json_string(b,items[j]);
    }
    append(b,"]");
}

static void goal_baseline(Goals *g,const Project *p) {
    unsigned long start=steps;
    EffectGraph fx=effect_graph();
    for(int i=0;i<g->count;++i) goal_signature(&g->rows[i],i+1,&fx);
    steps=start;
    Buffer image=verified_image(p->source,"program.omni");
    Buffer *b=&g->spec;
    append(b,"{\"format\":\"omnis-goals/1\",\"sourceSha256\":");json_string(b,p->source_hash);
    if(p->session) {
        append(b,",\"lockSha256\":");json_string(b,p->lock_hash);
        append(b,",\"session\":");json_string(b,p->session);
    }
    append(b,",\"imageSha256\":");json_string(b,revision_hash(image.data,image.length));
    append(b,",\"cases\":[");
    start=steps;
    for(int i=0;i<g->count;++i) {
        GoalCase *c=g->rows+i;
        steps=start;
        goal_eval(c,1,NULL,i+1,g);
        if(i) append(b,",");
        append(b,"{\"entry\":");json_string(b,c->entry);
        append(b,",\"args\":");goal_fields(b,c->argc,c->args);
        append(b,",\"type\":");json_string(b,c->type);
        if(c->rule) {
            append(b,",\"by\":");json_string(b,c->rule);
            append(b,",\"with\":");goal_fields(b,c->extras,c->extra);
        } else append(b,c->protect?",\"protect\":true":",\"keep\":true");
        append(b,",\"before\":");json_string(b,c->before);
        append(b,",\"goal\":");json_string(b,c->target);
        append(b,",\"beforeState\":");json_string(b,project_hash(c->prior_state));
        append(b,",\"goalState\":");json_string(b,project_hash(c->goal_state));
        append(b,"}");
    }
    append(b,"],\"changed\":");integer_text(b,g->changed);
    g->basis=revision_hash(b->data,b->length);
    append(b,",\"basis\":");json_string(b,g->basis);append(b,"}");
}

/* A protected consumer must have no static dependency on the changed
   statement, even when the selected inputs make its output coincide. */
static void goal_scope(Goals *g,Project *p,const ProjectRequest *q) {
    g->failed=0;
    int need=0;
    for(int i=0;i<g->count;++i) {
        g->rows[i].affected=0;
        need|=g->rows[i].protect;
    }
    if(!need) return;
    ImpactGraph graph=impact_graph();
    for(int k=0;k<q->count;++k) {
        Allocation *mark=allocations;size_t used=allocated;
        Node *old=project_site(p,q->changes[k].site).node;
        int index=old->document_index;
        if(index<0||index>=node_count||nodes[index]->unit!=old->unit||!equal(nodes[index]->id,old->id))
            om_fail("E_SNAPSHOT","변경 문장의 원래 위치와 식별자를 확인할 수 없습니다.");
        ImpactTrace trace=impact_trace(&graph,nodes[index]);
        for(int i=0;i<g->count;++i) if(g->rows[i].protect) {
            Node *root=functions[find_callable(g->rows[i].entry)].node;
            if(trace.affected.seen[root->document_index]) g->rows[i].affected=1;
        }
        release_since(mark,used);
    }
}

static void goal_relink(Project *p,const ProjectRequest *q) {
    loaded_obc=portable_core=packed_constructors=core_function_count=0;
    steps=obc_proof_work=0;
    memset(programs,0,sizeof(programs));
    memset(flow_programs,0,sizeof(flow_programs));
    memset(plans,0,sizeof(plans));
    prepare_commands=keep_expression;
    check_link(p->base,p->source,q->consumer);
}

static Buffer goal_candidate(Goals *g,Project *p,ProjectRequest *q) {
    goal_relink(p,q);
    project_plan(p,q);
    goal_scope(g,p,q);
    project_check(p,q);
    Buffer results={0};
    unsigned long start=steps;
    for(int i=0;i<g->count;++i) {
        steps=start;
        goal_eval(g->rows+i,0,&results,i+1,g);
    }
    return results;
}

/* Exhaustive within the bounded, declared operation. Failing to evaluate
   ANY candidate aborts the whole search. Never turn a partial search into
   a unique match. Candidate hashes cannot authorize a save without review. */
static Buffer goal_find(Goals *g,Project *p,ProjectRequest *q,const char *old,const char *value) {
    Number before=item_integer(old),after=item_integer(value);
    if(!num_compare(before,after)) om_fail("E_GOAL_INERT","바꿀 정수가 기존 값과 같습니다.");
    enum { MAX_GOAL_CHOICES=32 };
    unsigned site[MAX_GOAL_CHOICES],at[MAX_GOAL_CHOICES];
    int count=0,hits=0;
    for(unsigned i=1;i<=p->total;++i) {
        LiteralTable *t=p->sites[i].table;
        for(unsigned j=0;j<t->count;++j) if(!num_compare(item_literal(t->entry[j].atom),before)) {
            if(count==MAX_GOAL_CHOICES) om_fail("E_COUNT","같은 정수가 32곳을 넘습니다. 사용처를 확인한 뒤 직접 검토하세요.");
            site[count]=i;at[count++]=j+1;
        }
    }
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-find-goals/1\",\"basis\":");json_string(&out,g->basis);
    append(&out,",\"session\":");json_string(&out,p->session);
    append(&out,",\"old\":");json_string(&out,old);
    append(&out,",\"new\":");json_string(&out,value);
    append(&out,",\"candidates\":[");
    q->count=1;
    for(int k=0;k<count;++k) {
        Allocation *base=allocations;size_t bytes=allocated;
        Project candidate=*p;
        size_t size=sizeof(char *)*(size_t)(p->base->units+1);
        candidate.packages=om_alloc(size);memcpy(candidate.packages,p->packages,size);
        q->changes[0]=(ProjectEdit){.site=site[k],.want=at[k],.old=old,.value=value,.before=before,.after=after};
        Buffer checks=goal_candidate(g,&candidate,q);
        Buffer row={0};
        if(k) append(&row,",");
        project_row(&row,p,site[k]);
        ProjectSite s=p->sites[site[k]];
        append(&row,",\"packageId\":");json_string(&row,p->base->libs[s.node->unit].id);
        append(&row,",\"position\":");integer_text(&row,(int)at[k]);
        append(&row,",\"literalPath\":");json_string(&row,s.table->entry[at[k]-1].path);
        append(&row,",\"results\":[");append(&row,checks.data);append(&row,"]");
        append(&row,",\"pass\":");append(&row,g->failed?"false}":"true}");
        hits+=!g->failed;
        Allocation *end=allocations;size_t used=allocated;
        append(&out,row.data);
        discard_between(base,bytes,end,used);
        gc_begin();
    }
    append(&out,"],\"matches\":");integer_text(&out,hits);
    append(&out,",\"status\":");json_string(&out,hits==1?"review":hits?"ambiguous":"none");
    append(&out,"}");
    return out;
}

static int portable_goals(int argc,wchar_t **argv,ProjectMode mode,int search) {
    if(argc<6) goal_syntax();
    Goals *g=om_alloc(sizeof(*g));
    int split=3;
    while(split<argc&&wcscmp(argv[split],L"--case")) ++split;
    goal_parse(g,argc,argv,split);
    const char *basis=NULL,*old=NULL,*value=NULL;
    if(mode!=PROJECT_LIST||search) {
        if(split<5||wcscmp(argv[3],L"--basis")||!*argv[4]) goal_syntax();
        basis=utf8(argv[4]);
        int skip=2;
        if(search) {
            if(split<8||wcscmp(argv[5],L"--replace")) goal_syntax();
            old=utf8(argv[6]);value=utf8(argv[7]);skip=5;
        }
        wchar_t **clean=om_alloc((size_t)split*sizeof(*clean));
        for(int i=0;i<split-skip;++i) clean[i]=argv[i<3?i:i+skip];
        argv=clean;split-=skip;
    }
    Project p={.literals=1};
    ProjectRequest *q=NULL;
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    if(mode==PROJECT_LIST&&!search&&split==3) {
        const char *path=utf8(argv[2]);
        tool_document_location(path);
        p.bytes=read_file_bytes(path,1024*1024,&p.length);
        p.source_hash=revision_hash(p.bytes,p.length);
        int packed=0;
        p.source=check_text_document(source_text(p.bytes,p.length),&packed);
    } else {
        q=project_args(split,argv,mode);
        if(q->probes||q->read||q->context||q->match||q->alias)
            om_fail("E_GOAL_ARGUMENT","목표 검사는 --case 만 사용하세요.");
        project_open(&p,q);
    }
    goal_baseline(g,&p);
    Buffer report=g->spec;
    if(basis&&!equal(basis,g->basis)) om_fail("E_GOAL_STALE","요청한 목표, 원본 또는 판본이 바뀌었습니다.");
    if(basis&&!g->changed) om_fail("E_GOAL_INERT","동작이 바뀌는 입력을 하나 이상 추가하세요.");
    if(search) report=goal_find(g,&p,q,old,value);
    else if(mode!=PROJECT_LIST) {
        const char *expected=q->expect;
        q->expect=NULL; /* bind approval to the complete outer report below */
        Buffer results=goal_candidate(g,&p,q);
        report=(Buffer){0};
        append(&report,"{\"format\":\"omnis-goal-plan/1\",\"contract\":");
        append(&report,g->spec.data);
        append(&report,",\"plan\":");append(&report,p.report.data);
        append(&report,",\"results\":[");append(&report,results.data);
        append(&report,"],\"checksPassed\":");append(&report,g->failed?"false":"true");
        const char *ticket=revision_hash(report.data,report.length);
        append(&report,",\"ticket\":");json_string(&report,ticket);append(&report,"}");
        if(mode==PROJECT_WRITE) {
            if(!expected||!equal(expected,ticket)) om_fail("E_EXPECT","검토한 전체 목표와 변경 내용이 다릅니다.");
            if(g->failed) om_fail("E_PROBE","%d번째 목표를 지키지 못해 저장하지 않았습니다.",g->failed);
            project_save(&p,q);
        }
    }
    if(puts(report.data)==EOF||fflush(stdout)) om_fail("E_IO","목표 검토 결과를 출력할 수 없습니다.");
    return 0;
}
