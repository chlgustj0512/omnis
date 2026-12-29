/* In-process compilation cache. Only trusted compiler output is retained.
   Version-local AST pointers are rebound before a cached body can run. */
#define CORE_CACHE_LIMIT (16u*1024u*1024u)
typedef struct { int ordinal,line_delta; } CoreOrigin;
typedef struct {
    size_t bytes,key_length;
    const char *key;
    CoreFunction fn;
    CoreOrigin *origins;
    int in_use;
} CoreMemo;
typedef struct {
    CoreMemo **items;
    int count;
    char *layout; size_t layout_length;
    const char *source;
#ifdef OM_GROW_DOCUMENT
    int *sorted,hits,save;
#else
    int sorted[MAX_NODES],hits,save;
#endif
} CoreRevisionCache;
static CoreRevisionCache *revision_cache;

static void discard_core_memo(CoreRevisionCache *cache,int j) {
    CoreMemo *m=cache->items[j];
    if(m) { retained_code_bytes-=m->bytes; free(m); cache->items[j]=NULL; }
}
static void clear_core_memos(CoreRevisionCache *cache) {
    for(int j=0;j<cache->count;++j) discard_core_memo(cache,j);
    free(cache->items); cache->items=NULL; cache->count=0;
    free(cache->layout); cache->layout=NULL; cache->layout_length=retained_code_bytes=0;
}
static void discard_idle_code(void) {
    CoreRevisionCache *cache=revision_cache;
    if(!cache) return;
    for(int j=0;j<cache->count;++j)
        if(cache->items[j] && !cache->items[j]->in_use) discard_core_memo(cache,j);
    if(retained_code_bytes==cache->layout_length+(size_t)cache->count*sizeof(*cache->items)) clear_core_memos(cache);
}
static void release_core_memos(void) {
    if(revision_cache) clear_core_memos(revision_cache);
}
/* The signature includes every global index used by our instructions.
   Names and stable IDs cover both textual and explicit-ID resolution. */
static void key_int(Buffer *b,int v) { append_bytes(b,(const char *)&v,sizeof(v)); }
static void key_string(Buffer *b,const char *v) {
    if(!v) v="";
    append_bytes(b,v,strlen(v)+1);
}
static void key_decl(Buffer *b,Node *n) {
    key_string(b,n->name); key_string(b,n->id); key_int(b,n->declared);
    key_string(b,n->module); key_int(b,declaration_scope(n));
}
static void start_core_revision(CoreRevisionCache *cache,const char *source,int save) {
    Buffer b={0};
    key_string(&b,package_id); key_int(&b,type_count);
    for(Type t=0;t<type_count;++t) {
        key_int(&b,types[t].family); key_int(&b,types[t].first); key_int(&b,types[t].second);
        if(types[t].family==F_ARRAY) key_int(&b,(int)types[t].array_length);
        if(machine_scalar(t)) key_int(&b,64+scalar_key(t));
        if(types[t].family==F_RECORD) {
            Node *r=record_decls[t]; key_decl(&b,r); key_int(&b,r->slot);
            for(Node *c=r->child;c;c=c->next) { key_decl(&b,c); key_int(&b,c->slot); }
        }
    }
    key_int(&b,function_count);
    for(int j=0;j<function_count;++j) {
        Function *f=&functions[j]; key_decl(&b,f->node); key_int(&b,f->result); key_int(&b,f->params);
        for(int p=0;p<f->params;++p) key_decl(&b,f->inputs[p]);
    }
    if(cache->layout_length!=b.length || !cache->layout || memcmp(cache->layout,b.data,b.length)) {
        clear_core_memos(cache);
        /* Both blocks survive arena resets. Failure to retain them only
           disables reuse, never compilation or validation. */
        size_t table=(size_t)function_count*sizeof(*cache->items);
        if(b.length<=CORE_CACHE_LIMIT && table<=CORE_CACHE_LIMIT-b.length &&
           b.length+table<=available_bytes()) {
            cache->layout=malloc(b.length);
            cache->items=calloc((size_t)function_count,sizeof(*cache->items));
            if(cache->layout && cache->items) {
                memcpy(cache->layout,b.data,b.length);
                cache->layout_length=b.length;
                cache->count=function_count;
                retained_code_bytes=b.length+table;
            } else clear_core_memos(cache);
        }
    }
#ifdef OM_GROW_DOCUMENT
    cache->sorted=om_alloc((size_t)node_count*sizeof(*cache->sorted));
#endif
    for(int n=0;n<node_count;++n) cache->sorted[nodes[n]->document_index]=n;
    cache->source=source; cache->hits=0; cache->save=save;
}
/* Two passes build a single owned, aligned allocation. No pointers into
   the previous parse, its literals, or its frame storage survive. */
typedef struct { unsigned char *base; size_t used; } CoreSnapshot;
static void *snapshot_bytes(CoreSnapshot *s,const void *from,size_t size) {
    if(!size) return NULL;
    size_t align=_Alignof(max_align_t),offset=(s->used+align-1)/align*align;
    s->used=offset+size;
    if(!s->base) return NULL;
    void *dest=s->base+offset;
    if(from) memcpy(dest,from,size);
    return dest;
}
static size_t snapshot_function(CoreRevisionCache *cache,int first,CoreFunction *f,Buffer key,unsigned char *block) {
    CoreSnapshot s={block,0};
    CoreMemo *m=snapshot_bytes(&s,NULL,sizeof(*m));
    CoreInst *ops=snapshot_bytes(&s,f->code,(size_t)f->count*sizeof(*ops));
    CoreOrigin *origins=snapshot_bytes(&s,NULL,(size_t)f->count*sizeof(*origins));
    Type *locals=snapshot_bytes(&s,f->locals,(size_t)f->slots*sizeof(*locals));
#ifdef OM_WIDE_LOCALS
    FramePlan *plan=f->plan?snapshot_bytes(&s,f->plan,frame_plan_bytes(f)):NULL;
#endif
    char *key_data=snapshot_bytes(&s,key.data,key.length);
    for(int pc=0;pc<f->count;++pc) {
        CoreInst *i=&f->code[pc];
        const char *op=i->primitive?snapshot_bytes(&s,i->primitive,strlen(i->primitive)+1):NULL;
        int *args=i->arg_slots?snapshot_bytes(&s,i->arg_slots,(size_t)i->b*sizeof(*args)):NULL;
        const Value *v=i->literal;
        Value *literal=v?snapshot_bytes(&s,v,sizeof(*v)):NULL;
        if(v && numeric(v->type) && !v->number.word) {
            uint32_t *num=snapshot_bytes(&s,v->number.num.d,v->number.num.n*sizeof(uint32_t));
            uint32_t *den=snapshot_bytes(&s,v->number.den.d,v->number.den.n*sizeof(uint32_t));
            if(literal) { literal->number.num.d=num; literal->number.den.d=den; }
        } else if(v && v->type==TY_TEXT) {
            char *text=snapshot_bytes(&s,v->text,strlen(v->text)+1);
            if(literal) literal->text=text;
        }
        if(m) {
            origins[pc]=(CoreOrigin){cache->sorted[i->source->document_index]-first,i->line-i->source->line};
            ops[pc].source=NULL; ops[pc].primitive=op; ops[pc].arg_slots=args; ops[pc].literal=literal;
        }
    }
    if(m) {
        *m=(CoreMemo){.bytes=s.used,.key_length=key.length,.key=key_data,.origins=origins,.fn=*f};
        m->fn.code=ops; m->fn.locals=locals; m->fn.source=NULL;
#ifdef OM_WIDE_LOCALS
        m->fn.plan=plan;
#endif
        m->fn.labels=NULL; m->fn.label_count=m->fn.label_capacity=0; m->fn.capacity=f->count;
    }
    return s.used;
}
static void revision_function(CoreRevisionCache *cache,int j) {
    CoreFunction *f=&core_functions[j]; Node *root=f->source;
    int first=cache->sorted[root->document_index];
    Buffer key={0};
    for(int k=first;k<node_count && (k==first||nodes[k]->depth>1);++k) {
        Node *n=nodes[k]; append_bytes(&key,cache->source+n->source_start,n->source_end-n->source_start);
        append_bytes(&key,"",1);
    }
    if(j>=cache->count) { lower_function(j); verify_core(f); return; }
    CoreMemo *m=cache->items[j];
    if(m && m->key_length==key.length && !memcmp(m->key,key.data,key.length)) {
        m->in_use=1; *f=m->fn; f->source=root;
        for(int pc=0;pc<f->count;++pc) {
            CoreOrigin origin=m->origins[pc]; Node *n=nodes[first+origin.ordinal];
            f->code[pc].source=n; f->code[pc].line=n->line+origin.line_delta;
        }
        ++cache->hits; return;
    }
    discard_core_memo(cache,j);
    lower_function(j);
    verify_core(f);
    if(cache->save && cache->layout) {
        size_t bytes=snapshot_function(cache,first,f,key,NULL);
        if(bytes<=CORE_CACHE_LIMIT-retained_code_bytes && bytes<=available_bytes() && (m=malloc(bytes))!=NULL) {
            snapshot_function(cache,first,f,key,(unsigned char *)m);
            cache->items[j]=m; retained_code_bytes+=bytes;
        }
    }
}
