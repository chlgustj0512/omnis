/* Compare one immutable candidate to the actual lock and unmodified source of
   each consumer. No package lookup, edit, lock publication or execution. */
typedef struct {
    ReviewFailure error;
    const char *status,*source_hash,*base_lock,*next_lock,*base_revision;
    char *before,*after;
    Buffer changes,effects;
#ifdef OMNIS_APP_INPUTS
    Buffer files;
#endif
#ifdef OMNIS_UPGRADE_CONTRACTS
    UpgradeSurface baseline;
    Editor baseline_sites;
    int candidate_unit;
    Buffer contracts,implementations;
#endif
} UpgradeRow;

static Node *review_focus(const char *id) {
#ifdef OMNIS_UPGRADE_CONTRACTS
    if(!id) return NULL;
#endif
    return node_with_id(id);
}

static Library read_candidate(const char *path,const char *id,int *present) {
    Allocation *base=allocations; size_t bytes=allocated;
    char *body=library_body(open_library(path));
    *present=review_focus(id)!=NULL;
    Allocation *end=allocations; size_t used=allocated;
    Library candidate={.id=om_copy(package_id,36),.revision=om_copy(loaded_revision,64),
                       .source=om_copy(body,strlen(body))};
    reset_document(); tool_document_location(path);
    discard_between(base,bytes,end,used);
    return candidate;
}

static ImportLock *candidate_lock(ImportLock *old,int unit,const Library *candidate) {
    ImportLock *next=new_lock(old->count);
    for(int i=0;i<old->count;++i) {
        next->imports[i]=old->imports[i];
        if(old->imports[i].unit==unit) next->imports[i].revision=candidate->revision;
    }
    /* Only the revision changes. Module/alias and package-ID sort order keep
       the same units, including when two imports share a physical package. */
    finalize_lock(next);
    for(int u=1;u<=old->units;++u)
        next->libs[u].source=u==unit?candidate->source:old->libs[u].source;
    return next;
}

static char *review_impact_snapshot(const char *id,int unit) {
    Node *focus=review_focus(id);
    if(!focus||focus->unit!=unit) return NULL;
    Allocation *base=allocations; size_t bytes=allocated;
    Buffer out={0}; append(&out,"{");
    write_impact(&out,focus,IMPACT_CONSUMER,NULL);
    return retain_text(base,bytes,out.data);
}

static int site_order(const void *a,const void *b) {
    int by_position=compare_edits(a,b);
    if(by_position) return by_position;
    return strcmp(((const Edit *)a)->replacement,((const Edit *)b)->replacement);
}
#ifdef OMNIS_APP_INPUTS
static Editor *site_document(Editor *sites,Node *node) {
    if(sites->documents) return sites->documents+app_document(node->document_index);
    return sites;
}
#endif
static Editor external_sites(void) {
    Editor sites={.view_only=1,.external_sites=1};
#ifdef OMNIS_APP_INPUTS
    Editor *documents=&sites;
    int count=1;
    /* Offsets are file-local. Partition both snapshots before sorting
       so equal spans in unrelated documents cannot cancel each other. */
    if(multiple_app_files) {
        count=app_document_count();
        documents=om_alloc((size_t)count*sizeof(*documents));
        for(int i=0;i<count;i++) documents[i]=sites;
        sites.documents=documents;
    }
    for(int i=0;i<node_count&&!nodes[i]->unit;++i)
        edit_expression(site_document(&sites,nodes[i]),nodes[i]->expr);
    for(TypeUse *t=type_uses;t;t=t->next)
        if(!t->from->unit) emit_reference(site_document(&sites,t->from),&t->ref,t->name);
    for(int i=0;i<count;i++) if(documents[i].count)
        qsort(documents[i].items,documents[i].count,sizeof(Edit),site_order);
#else
    for(int i=0;i<node_count&&!nodes[i]->unit;++i) edit_expression(&sites,nodes[i]->expr);
    for(TypeUse *t=type_uses;t;t=t->next)
        if(!t->from->unit) emit_reference(&sites,&t->ref,t->name);
    if(sites.count) qsort(sites.items,sites.count,sizeof(Edit),site_order);
#endif
    return sites;
}

#ifdef OMNIS_APP_INPUTS
static void write_document_changes(Buffer *out,Editor old,Editor next,const char *file) {
#else
static void write_site_changes(Buffer *out,Editor old,Editor next) {
#endif
    size_t i=0,j=0;
    while(i<old.count||j<next.count) {
        Edit *a=i<old.count?&old.items[i]:NULL,*b=j<next.count?&next.items[j]:NULL;
        int order=!a?1:!b?-1:compare_edits(a,b);
        if(order<=0) ++i; else a=NULL;
        if(order>=0) ++j; else b=NULL;
        if(a&&b&&equal(a->replacement,b->replacement)) continue;
        if(out->length) append(out,",");
        Edit *at=a?a:b;
        char pos[96]; snprintf(pos,sizeof(pos),"{\"startByte\":%zu,\"endByte\":%zu",at->start,at->end);
        append(out,pos);
#ifdef OMNIS_APP_INPUTS
        if(file) { append(out,",\"appFile\":"); json_string(out,file); }
#endif
        if(a) { append(out,",\"beforeId\":"); json_string(out,a->replacement); }
        if(b) { append(out,",\"afterId\":"); json_string(out,b->replacement); }
        append(out,"}");
    }
}

#ifdef OMNIS_APP_INPUTS
static void write_site_changes(Buffer *out,Editor old,Editor next) {
    if(multiple_app_files) {
        for(int i=0;i<app_document_count();i++)
            write_document_changes(out,old.documents[i],next.documents[i],app_label(i));
        return;
    }
    write_document_changes(out,old,next,NULL);
}
#endif
static void check_upgrade_row(UpgradeRow *row,const Library *candidate,const char *id,int count,char **args) {
    row->status="baseline-error";
    ImportLock *old=read_lock(args[1]);
    row->base_lock=revision_hash(old->text,strlen(old->text));
    int unit=0;
    for(int u=1;u<=old->units;++u)
        if(equal(old->libs[u].id,candidate->id)) { unit=u; row->base_revision=old->libs[u].revision; break; }
    tool_document_location(args[2]);
#ifdef OMNIS_APP_INPUTS
    int start;
    char *source=read_review_inputs(&start,count,args,&row->source_hash,&row->files);
    read_libraries(old,count-start,args+start);
#else
    char *source=read_source(args[2]);
    row->source_hash=revision_hash(source,strlen(source));
    read_libraries(old,count-3,args+3);
#endif
    Allocation *base=allocations; size_t bytes=allocated;
    check_link(old,source,args[2]);
    if(!unit) { row->status="not-imported"; return; }
    Allocation *end=allocations; size_t used=allocated;
    row->before=review_impact_snapshot(id,unit);
    Editor sites=external_sites();
    EffectGraph old_effects=effect_graph();
#ifdef OMNIS_UPGRADE_CONTRACTS
    row->baseline=used_contracts(unit);
    row->baseline_sites=sites;
    row->candidate_unit=unit;
#endif
    reset_document(); active_lock=NULL; tool_document_location(args[2]);
    discard_between(base,bytes,end,used);

    row->status="candidate-error";
    ImportLock *next=candidate_lock(old,unit,candidate);
    row->next_lock=revision_hash(next->text,strlen(next->text));
    check_link(next,source,args[2]);
    row->after=review_impact_snapshot(id,unit);
    write_site_changes(&row->changes,sites,external_sites());
    EffectGraph new_effects=effect_graph();
    write_effect_changes(&row->effects,&old_effects,&new_effects);
    row->status=row->changes.length?"reference-changed":row->effects.length?"effects-changed":"checked";
#ifdef OMNIS_UPGRADE_CONTRACTS
    write_contract_changes(&row->contracts,&row->implementations,row->baseline,used_contracts(unit));
    if(!row->changes.length && !row->effects.length) {
        if(row->contracts.length) row->status="contract-changed";
        else if(row->implementations.length) row->status="implementation-changed";
    }
#endif
}

static void optional_property(Buffer *out,const char *key,const char *value) {
    if(!value) return;
    append(out,","); json_string(out,key); append(out,":"); json_string(out,value);
}
typedef struct { int observed,baseline_error,needs_review; } ReviewSummary;
static char *review_one(const Library *candidate,const char *id,int count,char **args,ReviewSummary *summary) {
    UpgradeRow *row=om_alloc(sizeof(*row));
#ifdef OMNIS_UPGRADE_CONTRACTS
    row->error.keep_contract=1;
#endif
    /* A malformed lock can unwind before any library or source is
       loaded. Its parse work must never be charged to the next consumer. */
    steps=0;
    task_run->failure=&row->error;
    if(!setjmp(row->error.jump)) check_upgrade_row(row,candidate,id,count,args);
    task_run->failure=NULL;
#ifdef OMNIS_UPGRADE_CONTRACTS
    /* Reader refusals are sticky across the files of a single check.
       Their pointers must not outlive the consumer owning those files. */
#ifdef OMNIS_BOOTSTRAP_NATIVE
    rejected_source=NULL;
    rejected_word=NULL;
#endif
    if(row->contracts.length||row->implementations.length) summary->needs_review=1;
#endif
    if(row->before||row->after) summary->observed=1;
    if(equal(row->status,"baseline-error")) summary->baseline_error=1;
    if(row->error.code||row->changes.length||row->effects.length) summary->needs_review=1;
    if(row->error.code&&(equal(row->error.code,"E_RESOURCE")||equal(row->error.code,"E_IO")))
        row->status=equal(row->status,"baseline-error")?"baseline-unverified":"candidate-unverified";
    Buffer out={0}; append(&out,"{\"label\":"); json_string(&out,args[0]);
    optional_property(&out,"status",row->status);
#ifdef OMNIS_APP_INPUTS
    if(multiple_app_files) {
        optional_property(&out,"sourceSetSha256",row->source_hash);
        append(&out,",\"sources\":["); append(&out,row->files.data); append(&out,"]");
    } else
#endif
    optional_property(&out,"sourceTextSha256",row->source_hash);
    optional_property(&out,"baseLockSha256",row->base_lock);
    optional_property(&out,"baseRevision",row->base_revision);
    optional_property(&out,"candidateLockSha256",row->next_lock);
#ifdef OMNIS_UPGRADE_CONTRACTS
    /* next_lock is assigned before checking the new program. A failed
       candidate has a lock hash for diagnosis but cannot supply a key. */
    if(row->next_lock&&!row->error.code) write_input_key(&out,row->source_hash,row->next_lock);
#endif
    if(row->before) { append(&out,",\"before\":"); append(&out,row->before); }
    if(row->after) { append(&out,",\"after\":"); append(&out,row->after); }
    if(row->changes.length&&!row->error.code) { append(&out,",\"changedReferences\":["); append(&out,row->changes.data); append(&out,"]"); }
    if(row->effects.length&&!row->error.code) { append(&out,",\"changedEffects\":["); append(&out,row->effects.data); append(&out,"]"); }
#ifdef OMNIS_UPGRADE_CONTRACTS
    if(row->implementations.length&&!row->error.code) {
        append(&out,",\"changedImplementations\":["); append(&out,row->implementations.data); append(&out,"]");
    }
    if(row->contracts.length&&!row->error.code) {
        append(&out,",\"changedContracts\":["); append(&out,row->contracts.data); append(&out,"]");
    }
#endif
    if(row->error.code) {
        append(&out,",\"diagnostic\":{\"code\":"); json_string(&out,row->error.code);
        optional_property(&out,"message",row->error.message);
        optional_property(&out,"file",row->error.file); optional_property(&out,"path",row->error.path);
        char line[32]; snprintf(line,sizeof(line),",\"line\":%d",row->error.line); append(&out,line);
        optional_property(&out,"id",row->error.id);
#ifdef OMNIS_UPGRADE_CONTRACTS
        if(row->error.type_problem) { append(&out,",\"typeProblem\":"); append(&out,row->error.type_problem); }
        if(row->error.contract) write_review_contract(&out,row->baseline,row->error.contract);
        if(row->error.type_problem && equal(row->status,"candidate-error"))
            write_changed_outputs(&out,row->error.outputs,row->candidate_unit,row->baseline,row->baseline_sites,id);
#endif
        append(&out,"}");
    }
    append(&out,"}");
    reset_document(); active_lock=NULL; tool_document_location(args[2]);
#ifdef OMNIS_APP_INPUTS
    clear_review_inputs();
#endif
    return out.data;
}

static int review_upgrade(int argc,char **argv) {
    tool_document_location(argv[2]);
    int all_uses=0;
#ifdef OMNIS_UPGRADE_CONTRACTS
    all_uses=equal(argv[3],"--consumer");
#endif
    const char *focus=all_uses?NULL:validate_id(argv[3]); int present=0;
    Library candidate=read_candidate(argv[2],focus,&present);
    ReviewSummary summary={.observed=present};
    if(argc==4) om_fail("E_IMPORT","검사할 소비자를 하나 이상 지정하세요.");
    char **labels=om_alloc((size_t)argc*sizeof(*labels)); int count=0;
    Buffer out={0}; append(&out,"{\"packageId\":"); json_string(&out,candidate.id);
    optional_property(&out,"candidateRevision",candidate.revision);
    optional_property(&out,"declarationId",focus);
#ifdef OMNIS_UPGRADE_CONTRACTS
    append(&out,",\"executed\":false,\"published\":false");
#endif
    if(!all_uses) append(&out,present?",\"declarationInCandidate\":true":",\"declarationInCandidate\":false");
    append(&out,",\"consumers\":[");
    for(int i=all_uses?3:4;i<argc;) {
        if(!equal(argv[i],"--consumer")) om_fail("E_IMPORT","소비자 구분자 --consumer가 필요합니다.");
        int start=++i;
        while(i<argc&&!equal(argv[i],"--consumer")) ++i;
        if(i-start<4||!*argv[start]) om_fail("E_IMPORT","소비자 이름, 잠금 파일, 소스와 라이브러리를 지정하세요.");
        for(int k=0;k<count;++k) if(equal(labels[k],argv[start])) om_fail("E_IMPORT","소비자 이름이 중복됩니다.");
        if(count) append(&out,",");
        labels[count++]=argv[start];
        Allocation *base=allocations; size_t bytes=allocated;
        char *row=review_one(&candidate,focus,i-start,argv+start,&summary);
        Allocation *end=allocations; size_t used=allocated;
        append(&out,row);
        discard_between(base,bytes,end,used);
    }
    if(!all_uses&&!summary.observed&&!summary.baseline_error) {
        tool_document_location(argv[2]); om_fail("E_ID","후보와 검사한 기준 패키지에 선택한 고정 번호가 없습니다.");
    }
    append(&out,"]");
    optional_property(&out,"selectionStatus",all_uses?"all-uses":summary.observed?"observed":"unresolved");
    append(&out,summary.needs_review?",\"needsReview\":true}":",\"needsReview\":false}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","판본 검사 결과를 쓸 수 없습니다.");
    return summary.needs_review?1:0;
}
