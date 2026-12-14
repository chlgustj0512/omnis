/* Test build only. Check reachable host pointers against the detached list,
   without dereferencing the object under test until membership is proved. */
static void own_require(int ok) {
    if(!ok) om_fail("E_OWNERSHIP","문장 보관 범위를 벗어난 참조입니다.");
}
static size_t own_block(const ReadbackSpan *r,const void *p) {
    for(Allocation *a=r->head;a;a=a->next)
        if(p==(const void *)(a+1)) return a->bytes-sizeof(*a);
    own_require(0);
    return 0;
}
static void own_array(const ReadbackSpan *r,const void *p,int count,size_t width) {
    own_require(count>=0);
    if(!p) own_require(count==0);
    else own_require((size_t)count<=own_block(r,p)/width);
}
static void own_fields(const ReadbackSpan *r,OmField *items,int count) {
    own_array(r,items,count,sizeof(*items));
    for(int i=0;i<count;i++)
        own_array(r,items[i].parts,items[i].part_count,sizeof(OmTypePart));
}
static void own_word(const ReadbackSpan *r,const OmWord *w) {
    own_array(r,w->points,w->count,sizeof(unsigned));
}
static void own_items(const ReadbackSpan *r,const Json *node,int depth,size_t *remaining) {
    own_require(depth<=4 && *remaining>0);
    --*remaining;
    own_array(r,node,1,sizeof(*node));
    own_require(!node->end && !node->key && node->string==node->start);
    if(node->start) {
        size_t bytes=own_block(r,node->start);
        own_require(memchr(node->start,0,bytes)!=NULL);
    }
    int seen=0;
    for(Json *child=node->child;child;child=child->next) {
        own_items(r,child,depth+1,remaining);
        seen++;
    }
    own_require(seen==node->count);
}
static void own_span(const ReadbackSpan *r,unsigned phase) {
    size_t sum=0,blocks=0;
    Allocation *last=NULL;
    for(Allocation *a=r->head;a;a=a->next) {
        own_require(a->bytes>=sizeof(*a) && a->bytes<=r->bytes-sum);
        sum+=a->bytes; blocks++; last=a;
    }
    own_require(last && last==r->tail && sum==r->bytes);
    WordEntry *entry=(WordEntry *)(last+1);
    own_array(r,entry,1,sizeof(*entry));
    own_require(!entry->next && entry->source);
    OmScan *s=&entry->scan;
    const char *fault=getenv("OMNIS_OWNERSHIP_TEST");
    if(!phase && fault) {
        /* A valid pointer into another object, a length error and an
           inconsistent expression link must all fail before hand-off. */
        if(!strcmp(fault,"foreign")) s->words=(OmWord *)(void *)entry->source;
        if(!strcmp(fault,"extent")) s->count=INT_MAX;
    }
    own_array(r,s->words,s->count,sizeof(OmWord));
    for(int i=0;i<s->count;i++) own_word(r,&s->words[i]);
    own_word(r,&s->declared);
    own_fields(r,s->fields,s->field_count);
    own_fields(r,s->annotations,s->annotation_count);
    if(s->prepared) {
        GeneratedSite *site=s->prepared;
        own_array(r,site,1,sizeof(*site));
        own_require(!site->node && !site->flow && !site->next_flow);
        own_items(r,site->expr,1,&blocks);
        own_require(!site->expr->next);
        Json **end=&site->expr->child;
        while(*end) end=&(*end)->next;
        if(!phase && fault && !strcmp(fault,"tail")) site->next_expr=&site->flow;
        own_require(end==site->next_expr);
        if(!phase) own_prepared++;
    }
    own_visits[phase]++;
}
