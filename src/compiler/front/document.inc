#ifdef OMNIS_SOURCE_COMPILER
static int multiple_app_files;
static const char *obc_basename(const char *path);
static void print_core_string(const char *value);
#ifdef OMNIS_BOOTSTRAP_NATIVE
#define OMNIS_APP_INPUTS 1
static void parse_additional_sources(char *source,const char *path);
static int app_document(int index);
static void bind_app_module(Node *n,int explicit_scope);
static Type instance_type(Parser *p);
static const char *instance_field(Node *owner,Type subject,const char *name,const char *id);
typedef struct { const char *module,*name; } InstanceTarget;
static int instance_function(const Node *owner,const char *name,InstanceTarget *target);
static void check_instances(int finish);
static const char *app_label(int document);
static int app_document_count(void);
static void clear_review_inputs(void);
#endif
#endif
/* One position per nonempty physical line is an upper bound even with
   multiline expressions. Grow the pointer table, never the nodes it indexes.
   A reset may free the entire previous arena, so start fresh at index zero. */
static int document_reserve(const char *start) {
    int count=0,empty=1;
    for(const char *p=start;*p;++p) {
        if(*p=='\n') empty=1;
        else if(empty&&!space(*p)) {
            if(count>=OM_ORIGIN_LIMIT-node_count)
                om_fail("E_RESOURCE","연결한 문서의 원문 위치 한도를 넘었습니다.");
            ++count;
            empty=0;
        }
    }
    if(!node_count) node_capacity=0;
    if(!node_capacity||node_capacity-node_count<count) {
        int capacity=node_capacity?node_capacity:16;
        while(capacity<node_count+count) capacity*=2;
        Node **next=om_alloc((size_t)capacity*sizeof(*next));
        if(node_count) memcpy(next,nodes,(size_t)node_count*sizeof(*next));
        nodes=next;
        node_capacity=capacity;
    }
    return count;
}
static void require_statement_slot(void) {
    if(node_count>=node_capacity||node_count>=OM_ORIGIN_LIMIT)
        om_fail("E_RESOURCE","연결한 문서의 원문 위치 한도를 넘었습니다.");
}

/* Keep the first duplicate diagnostic in document order. A hash collision
   never decides identity. Allocate only for documents that actually use IDs. */
typedef struct { const char **slots; unsigned mask; } DocumentIds;
static int document_unique(DocumentIds *set,int count,const char *id) {
    if(!set->slots) {
        unsigned capacity=16;
        while(capacity<2u*(unsigned)count) capacity*=2;
        set->slots=om_alloc((size_t)capacity*sizeof(*set->slots));
        set->mask=capacity-1;
    }
    unsigned h=2166136261u;
    for(const unsigned char *s=(const unsigned char *)id;*s;++s)
        h=(h^*s)*16777619u;
    for(unsigned i=h&set->mask;;i=(i+1)&set->mask) {
        if(!set->slots[i]) { set->slots[i]=id; return 1; }
        if(equal(set->slots[i],id)) return 0;
    }
}
