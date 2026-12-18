/* One check_document traversal owns both indices. Store only integer slots:
   the spelling and UUID live on the node. A zero link is the end marker. */
/* Three possible index keys per declaration: module, import alias, UUID.
   A collision puts more rows in the VM query, never a second copy of a row. */
enum { ROOT_KEYS=3 };
typedef struct {
    int first[MAX_NODES],last[MAX_NODES];
    int next[MAX_NODES*ROOT_KEYS];
#ifdef OM_GROW_DOCUMENT
    int *member_links;
#endif
} RootIndex;
static RootIndex function_roots,record_roots;
static int indexed_roots;
static unsigned root_functions,root_records,root_candidates,root_overlaps,root_pins;
static void begin_root_check(void) {
    indexed_roots=om_roots_available();
    if(indexed_roots) {
        memset(&function_roots,0,sizeof(function_roots));
        memset(&record_roots,0,sizeof(record_roots));
    }
}
static unsigned root_bucket(const char *key,const char *scope) {
    unsigned hash=plan_hash(2166136261u,key,strlen(key)+1);
    return (scope?plan_hash(hash,scope,strlen(scope)):hash)%MAX_NODES;
}
static void index_key(RootIndex *slots,unsigned bucket,int index) {
    int *links=slots->next;
#ifdef OM_GROW_DOCUMENT
    if(slots->member_links) links=slots->member_links;
#endif
    if(slots->last[bucket]) links[slots->last[bucket]-1]=index+1;
    else slots->first[bucket]=index+1;
    slots->last[bucket]=index+1;
}
static void index_root(RootIndex *map,Node *n,int index) {
    int offset=index*ROOT_KEYS;
    unsigned primary=root_bucket(n->name,n->module);
    unsigned alias=n->alias?root_bucket(n->name,n->alias):primary;
    index_key(map,primary,offset);
    if(alias!=primary) index_key(map,alias,offset+1);
    if(n->id) {
        unsigned pinned=root_bucket(n->id,NULL);
        if(pinned!=primary && pinned!=alias) index_key(map,pinned,offset+2);
    }
}
static Node *root_node(const RootIndex *map,int index) {
    return map==&function_roots?functions[index].node:record_decls[index];
}
static int resolve_root(const RootIndex *map,const char *name,const char *id,const char *scope,
                        int unit,int local_only) {
    int head=map->first[id?root_bucket(id,NULL):root_bucket(name,scope)];
    if(!head) return -1;
    /* These scratch values cannot escape the synchronous pure VM call.
       Keeping them off the stack also bounds nested expression checking. */
    static OmRootName rows[MAX_NODES];
    static int positions[MAX_NODES];
    const int *links=map->next;
#ifdef OM_GROW_DOCUMENT
    if(map->member_links) links=map->member_links;
#endif
    if(map==&function_roots) ++root_functions; else ++root_records;
    root_pins+=id!=NULL;
    root_overlaps+=links[head-1]!=0;
    /* Keep candidate order even when a hash bucket spans several VM calls. */
    while(head) {
        int count=0;
        do {
            positions[count]=(head-1)/ROOT_KEYS;
            Node *n=root_node(map,positions[count]);
            rows[count++]=(OmRootName){n->name,n->id,n->module,n->alias,n->unit};
            head=links[head-1];
        } while(head && count<MAX_NODES);
        root_candidates+=(unsigned)count;
        OmRootName query={name,id,scope,NULL,unit};
        int hit=om_pick_root(&query,local_only,rows,count);
        /* A faulty checker must not turn a collision, missing answer, stale
           label or different module into a usable slot, including when probing
           for a builtin or a duplicate declaration. Never repair its result. */
        for(int i=hit>=0?hit:0;i<count;++i) {
            Node *n=root_node(map,positions[i]);
            int matches=matches_reference(n,name,id) && (!local_only || n->unit==unit) &&
                        (id || matches_scope(unit,scope,n));
            if(matches!=(hit==i)) om_fail("E_BIND_PROFILE","옴니스가 고른 선언이 이름 또는 모듈과 일치하지 않습니다.");
            if(matches) return positions[i];
        }
    }
    return -1;
}
