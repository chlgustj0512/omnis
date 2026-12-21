/* Expansion is bounded independently of the diagnostics. Count every
   occurrence, but store each distinct sequence of call sites only once.
   A truncated report must never serve as evidence of matching coverage. */
enum { READER_DEPTH=12, READER_LIMIT_ROWS=512 };
typedef struct { Node *site; Expr *call; } ReaderEdge;
typedef struct ReaderLimit ReaderLimit;
struct ReaderLimit {
    ReaderLimit *bucket_next,*next;
    const char *reason;
    size_t count;
    int depth;
    ReaderEdge path[];
};
typedef struct ReaderCall ReaderCall;
struct ReaderWork {
    ReaderCall *spare; /* detached delegation frames, shared across paths */
    int calls;
    unsigned loops,prefixes;
    size_t skipped,summarized,omitted,unordered;
    int rows;
    ReaderLimit **buckets,*first,*last;
};

static int reader_limit(ReaderReview *r,Node *site,Expr *call,const char *reason) {
    ReaderWork *w=r->work;
    if(equal(reason,"cleanup-order")) ++w->unordered;
    else if(call) ++w->skipped; else ++w->summarized;
    if(!w->buckets) w->buckets=om_alloc(READER_LIMIT_ROWS*sizeof(*w->buckets));
    ReaderEdge path[MAX_DEPTH+1];
    path[r->depth]=(ReaderEdge){site,call};
    for(ReaderReview *p=r;p->parent;p=p->parent)
        path[p->depth-1]=(ReaderEdge){p->via,p->via_call};
    unsigned hash=0;
    for(int i=0;i<=r->depth;++i) {
        hash=hash*31u+(unsigned)path[i].site->document_index;
        if(path[i].call) hash=hash*31u+(unsigned)path[i].call->ref.start;
    }
    ReaderLimit **bucket=&w->buckets[hash%READER_LIMIT_ROWS];
    for(ReaderLimit *v=*bucket;v;v=v->bucket_next) {
        if(v->depth!=r->depth||!equal(v->reason,reason)) continue;
        int i=0;
        while(i<=v->depth&&v->path[i].site==path[i].site&&v->path[i].call==path[i].call) ++i;
        if(i>v->depth) { ++v->count; return 0; }
    }
    if(w->rows>=READER_LIMIT_ROWS) { ++w->omitted; return 0; }
    size_t bytes=(size_t)(r->depth+1)*sizeof(*path);
    ReaderLimit *v=om_alloc(sizeof(*v)+bytes);
    v->reason=reason; v->depth=r->depth; v->count=1;
    memcpy(v->path,path,bytes);
    v->bucket_next=*bucket; *bucket=v;
    if(w->last) w->last->next=v; else w->first=v;
    w->last=v; ++w->rows;
    return 0;
}

/* File offsets move during a structural edit. Identify even two calls
   to the same function in one statement by their checked tree order. */
typedef struct { Expr *needle; int index; } ReaderCallIndex;
static void reader_count_call(Expr *e,void *context) {
    ReaderCallIndex *c=context;
    if(e==c->needle) c->needle=NULL;
    if(c->needle&&e->kind==EX_CALL) ++c->index;
}
static void reader_write_limits(Buffer *out,ReaderWork *w) {
    if(!w->first) return;
    char s[128];
    if(w->unordered) {
        snprintf(s,sizeof(s),",\"unresolvedOrders\":%zu",w->unordered); append(out,s);
    }
    if(w->summarized) {
        snprintf(s,sizeof(s),",\"unexpandedLoops\":%zu",w->summarized); append(out,s);
    }
    if(w->skipped) {
        snprintf(s,sizeof(s),",\"unexpandedCalls\":%zu",w->skipped); append(out,s);
    }
    if(w->omitted) {
        snprintf(s,sizeof(s),",\"omittedLimits\":%zu",w->omitted); append(out,s);
    }
    append(out,",\"limits\":[");
    for(ReaderLimit *v=w->first;v;v=v->next) {
        if(v!=w->first) append(out,",");
        append(out,"{\"reason\":"); json_string(out,v->reason);
        snprintf(s,sizeof(s),",\"count\":%zu,\"path\":[",v->count); append(out,s);
        for(int i=0;i<=v->depth;++i) {
            ReaderEdge edge=v->path[i];
            if(i) append(out,",");
            append(out,"{\"site\":"); write_location(out,edge.site,1);
            if(edge.call) {
                ReaderCallIndex c={edge.call,0};
                visit_expressions(edge.site->expr,reader_count_call,&c);
                if(c.needle) om_fail("E_READER","읽기표 검사에서 호출 위치를 찾지 못했습니다.");
                snprintf(s,sizeof(s),",\"index\":%d,\"target\":",c.index); append(out,s);
                write_location(out,functions[edge.call->fn].node,1);
            }
            append(out,"}");
        }
        append(out,"]}");
    }
    append(out,"]");
}
