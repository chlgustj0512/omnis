/* Intern spelling and declaration identity in separate per-function spaces.
   Keep expired branches until a later binding of the same spelling has
   actually been selected. Explicit UUIDs always enter the candidate set. */
static unsigned name_reads,name_writes,name_candidates,name_overlaps;
static void remember_local(Environment *env,Node *n) {
    int at=env->known;
#ifdef OM_WIDE_LOCALS
    env->first_possible[at]=0;
#else
    if(at>=MAX_LOCALS) om_fail("E_BIND_PROFILE","지역 선언 수가 한도를 넘었습니다.");
#endif
    env->declared[at]=n;
    env->words[at]=at+1;
    for(int i=0;i<at;++i) if(equal(n->name,env->declared[i]->name)) {
        env->words[at]=env->words[i]; break;
    }
    ++env->known;
}
static int resolved_local(Environment *env,const char *name,const char *id,int writing) {
    Node *site=env->site;
    OmLocalName use={.path=site->path,.depth=site->depth,.kind=writing?"write":"read",
                     .identity=id?env->known+1:0};
#ifdef OM_WIDE_LOCALS
    OmLocalName *candidates=env->candidates;
#else
    OmLocalName candidates[MAX_LOCALS];
#endif
    int count=0;
    ++local_queries; local_writes+=(unsigned)writing;
    for(int i=0;i<env->known;++i) {
        Node *n=env->declared[i];
        int word=name && equal(name,n->name),pin=id && n->id && equal(id,n->id);
        if(!pin && (!word || i<env->first_possible[env->words[i]-1])) continue;
        if(word) use.word=env->words[i];
        if(pin) use.identity=i+1;
        candidates[count++]=(OmLocalName){.node=i+1,.word=env->words[i],.identity=n->id?i+1:0,
                                          .path=n->path,.depth=n->depth,.kind=kind_names[n->kind]};
    }
    name_reads+=!writing; name_writes+=!!writing;
    name_candidates+=(unsigned)count; name_overlaps+=count>1;
    int index=om_resolve_name(&use,candidates,count);
    if(index==OM_LOCAL_IMMUTABLE) om_fail("E_IMMUTABLE","상수나 입력은 바꿀 수 없습니다: %s",name);
    if(index==OM_LOCAL_MISSING) return -1;
    /* The VM chooses the declaration. Only an exact live slot can be used
       to generate code. A bad answer must never select a neighbouring slot. */
    if(index>=0 && index<env->known) {
        Node *decl=env->declared[index];
        for(int i=0;i<env->count;++i) {
            Binding *b=&env->bindings[i];
            if(b->node==decl && matches_reference(decl,name,id) && (!writing || b->mutable)) {
                /* check_body visits ordered subtrees once. bind forbids
                   shadowing: once this declaration is live no earlier one
                   with that spelling can become visible again. This cache
                   lives only for one check of one function. */
                env->first_possible[env->words[index]-1]=index;
                return i;
            }
        }
    }
    om_fail("E_BIND_PROFILE","옴니스가 선택한 선언과 사용 가능한 저장 위치가 다릅니다.");
}
