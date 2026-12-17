/* Executable examples for a proposed revision. No host permissions and no
   alternate evaluator. Each invocation uses a verified image and the normal
   data-only entry grammar. Only owned strings survive the next image. */
typedef struct {
    const char *entry,*args[MAX_PARAMS],*want;
    int argc,keep,pass,same;
    const char *before,*after,*state,*type;
} Probe;
typedef struct {
    Probe rows[OM_ITEM_LIMIT];
    int count,failed;
    unsigned long initial;
    const char *image;
} Probes;
static void probe_parse(Probes *set,const wchar_t *entry,int argc,wchar_t **argv,int *at) {
    if(set->count==OM_ITEM_LIMIT) om_fail("E_COUNT","한 번에 128개까지 검산할 수 있습니다.");
    Probe *r=&set->rows[set->count++];
    r->entry=utf8(entry);
    while(*at<argc && !wcscmp(argv[*at],L"--arg")) {
        if(r->argc==MAX_PARAMS || ++*at>=argc || !*argv[*at]) om_fail("E_ENTRY","검산 입력값을 확인하세요.");
        r->args[r->argc++]=utf8(argv[(*at)++]);
    }
    if(*at<argc && !wcscmp(argv[*at],L"--keep")) {
        r->keep=1; ++*at;
    } else if(*at<argc && !wcscmp(argv[*at],L"--want")) {
        if(++*at>=argc || !*argv[*at]) om_fail("E_ENTRY","검산할 기대값을 지정하세요.");
        r->want=utf8(argv[(*at)++]);
    }
}
/* Reject potential effects, including an indirect call or an untaken branch.
   Only the requested roots are constrained. Never grant ambient file access. */
static void probes_check(const Probes *set,const EffectGraph *g) {
    for(int k=0;k<set->count;++k) {
        const Probe *r=set->rows+k;
        int f=find_callable(r->entry);
        if(functions[f].params!=r->argc) om_fail("E_ENTRY","%d번째 검산의 인자 수가 맞지 않습니다.",k+1);
        for(int op=0;op<FX_COUNT;++op) for(int ctx=0;ctx<FX_CONTEXTS;++ctx)
            if(g->fn[f].reaches[op][ctx].step)
                om_fail("E_PROBE_EFFECT","%d번째 함수에 실행 효과가 있습니다. %s",k+1,effect_names[op]);
    }
}
/* Local type handles and raw Value pointers cannot be compared across two
   loads. Encode the value tree in declaration order, never by its displayed
   spelling. Preserving an unknown observation preserves its tag and payload,
   and does not claim that the unknown facts are equal. */
static void probe_state(Buffer *key,Value v,int depth) {
    if(depth>128) om_fail("E_RESOURCE","검산 결과의 중첩 한도를 넘었습니다.");
    om_tick();
    Family f=types[v.type].family;
    if(numeric(v.type)||machine_scalar(v.type)) {
        append(key,"n");json_string(key,num_text(v.number));
    } else if(v.type==TY_TEXT) {
        append(key,"t");json_string(key,v.text);
    } else if(truth_type(v.type)) {
        append(key,"b");integer_text(key,v.boolean);
    } else if(sequence_type(v.type)||f==F_RECORD) {
        append(key,f==F_RECORD?"r[":f==F_ARRAY?"a[":"l[");
        for(unsigned i=0;i<v.length;++i) {
            if(i) append(key,",");
            probe_state(key,list_item(v,i),depth+1);
        }
        append(key,"]");
    } else if(f==F_OPTION||f==F_RESULT||f==F_OBSERVATION) {
        append(key,"v");integer_text(key,(int)v.tag);append(key,"(");
        if(v.tag!=V_NONE) probe_state(key,unwrap(v),depth+1);
        append(key,")");
    } else om_fail("E_PROBE_TYPE","검산 결과에 보관하거나 비교할 수 없는 값이 있습니다.");
}
static void probes_run(Probes *set,int after) {
    unsigned long start=steps;
    for(int k=0;k<set->count;++k) {
        Probe *r=set->rows+k;
        steps=start;
        int fn=find_callable(r->entry);
        Function *f=functions+fn;
        if(f->params!=r->argc) om_fail("E_ENTRY","검산 인자 수가 다릅니다.");
        const char *type=type_name(f->result);
        if(after && !equal(r->type,type)) om_fail("E_CONTRACT","검산 함수의 반환 자료형이 달라졌습니다.");
        if(!after) r->type=om_copy(type,strlen(type));
        Expr *literals[MAX_PARAMS]={0};
        int slots[MAX_PARAMS];Value args[MAX_PARAMS]={0};
        for(int i=0;i<r->argc;++i) {
            slots[i]=i;
#ifdef OMNIS_SOURCE_COMPILER
            literals[i]=om_region_cases && om_region_cases[k].input ? om_region_literal(k,i) :
                        entry_data(r->args[i],f->inputs[i]->declared);
#else
            literals[i]=entry_data(r->args[i],f->inputs[i]->declared);
#endif
        }
        Expr *want=after&&r->want?entry_data(r->want,f->result):NULL;
        (void)prepare_entry(fn,1,args,literals);
#if defined(OMNIS_SOURCE_COMPILER) || defined(OMNIS_VISIT_HOST)
        om_visit_begin(k);
#endif
        Value answer=run_prepared_entry(fn,1,r->argc?args:NULL,r->argc?slots:NULL);
#if defined(OMNIS_SOURCE_COMPILER) || defined(OMNIS_VISIT_HOST)
        om_visit_end();
#endif
        Buffer display={0},key={0};
        if(want) {
            GcRoot root;gc_push(&root,&answer,1);
            Frame frame={0};
            Value target=eval(want,&frame,0);
            target.type=f->result;
            r->pass=!compare_values(answer,target,0);
            gc_pop(&root);
        }
        render_value(&display,answer,1);
        probe_state(&key,answer,0);
        Allocation *end=allocations;size_t end_bytes=allocated;
        const char *text=om_copy(display.data,display.length);
        if(after) {
            r->after=text;
            r->same=equal(r->state,key.data);
            if(!want) r->pass=!r->keep||r->same;
            if(!r->pass && !set->failed) set->failed=k+1;
        } else {
            r->before=text;
            r->state=om_copy(key.data,key.length);
        }
        discard_between(gc_base,gc_base_bytes,end,end_bytes);
#ifdef OMNIS_SOURCE_COMPILER
        om_memory_finish_case();
#endif
    }
    steps=start;
}
static void probes_before(Probes *set,const char *source,const EffectGraph *effects) {
    probes_check(set,effects);
    steps=set->initial;
    Buffer original=verified_image(source,"program.omni");
    set->image=revision_hash(original.data,original.length);
    probes_run(set,0);
    /* The linked source will now be reconstituted from the original packages.
       Keep the old compiler arena for dependency evidence but not its indices. */
    loaded_obc=portable_core=packed_constructors=core_function_count=0;
    steps=obc_proof_work=0;
    memset(programs,0,sizeof(programs));
    memset(flow_programs,0,sizeof(flow_programs));
    memset(plans,0,sizeof(plans));
}
static void probes_report(Buffer *b,Probes *set) {
    probes_run(set,1);
    append(b,",\"beforeImageSha256\":");json_string(b,set->image);
    append(b,",\"checksPassed\":");append(b,set->failed?"false":"true");
    append(b,",\"probes\":[");
    for(int i=0;i<set->count;++i) {
        Probe *r=set->rows+i;
        if(i) append(b,",");
        append(b,"{\"entry\":");json_string(b,r->entry);
        append(b,",\"args\":[");
        for(int j=0;j<r->argc;++j) {
            if(j) append(b,",");
            json_string(b,r->args[j]);
        }
        append(b,"],\"type\":");json_string(b,r->type);
        append(b,",\"before\":");json_string(b,r->before);
        append(b,",\"after\":");json_string(b,r->after);
        append(b,",\"sameState\":");append(b,r->same?"true":"false");
        append(b,",\"rule\":");json_string(b,r->want?"want":r->keep?"keep":"observe");
        if(r->want) {append(b,",\"want\":");json_string(b,r->want);}
        append(b,",\"pass\":");append(b,r->pass?"true":"false");
        append(b,"}");
    }
    append(b,"]");
}
