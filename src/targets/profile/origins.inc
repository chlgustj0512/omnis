int om_origin_plan(int start,const int *pairs,int count,int *out);
enum { RV_STARTUP, RV_FRAME, RV_STATEMENT, RV_ARITHMETIC };
typedef struct {
    int first,end,kind,fn;
    const CoreInst *instruction;
} RvRange;
typedef struct {
    const CoreFunction *code;
    int multiple;
    RvRange *rows;
    int length,bytes;
    unsigned *visits;
    const char *hash;
#ifdef OMNIS_RV_ROM
    const char *text_hash;
    unsigned text_bytes;
#endif
} RvTrace;

#ifndef OMNIS_SOURCE_COMPILER
static int rv_profile;
#endif

static void rv_origin_require(int ok) {
    if(!ok) om_fail("E_RV_ORIGIN","원문 구간이 기계어 경계와 일치하지 않습니다.");
}
static int rv_same_source(const CoreInst *a,const CoreInst *b) {
    return a->source==b->source && a->line==b->line;
}
static void rv_range(RvTrace *t,int first,int end,int kind,int fn,const CoreInst *i) {
    RvRange *prev=t->length ? &t->rows[t->length-1] : NULL;
    rv_origin_require(first==(prev?prev->end:0) && end>=first && end<=t->bytes && !(end&3));
    if(first==end) return;
    /* A single source site can straddle a transport batch. */
    if(prev && i && prev->fn==fn && prev->instruction && rv_same_source(i,prev->instruction)) {
        prev->end=end;
        return;
    }
    rv_origin_require(t->length<t->bytes/4);
    t->rows[t->length++]=(RvRange){first,end,kind,fn,i};
}
static void rv_site_batch(RvTrace *t,int fn,const CoreInst *inst,const int *offset,int n) {
    int pairs[2*RV_BATCH],plan[3*RV_BATCH];
    for(int j=0;j<n;j++) {
        int ref=0;
        while(ref<j && !rv_same_source(inst+j,inst+ref)) ref++;
        pairs[2*j]=offset[j+1];
        pairs[2*j+1]=ref+1;
    }
    int records=om_origin_plan(offset[0],pairs,n,plan);
    int consumed=0;
    for(int j=0;j<records;j++) {
        int start=plan[j*3],end=plan[j*3+1],key=plan[j*3+2];
        rv_origin_require(key>0 && key<=n && start==offset[consumed] && start<end && end<=offset[n]);
        rv_origin_require(!j || plan[j*3-1]!=key);
        /* Every non-empty input interval must be completely covered by
           exactly one verified range with the original source identity. */
        while(consumed<n && offset[consumed]<end) {
            rv_origin_require(offset[consumed+1]<=end);
            if(offset[consumed+1]>offset[consumed])
                rv_origin_require(pairs[2*consumed+1]==key);
            consumed++;
        }
        rv_origin_require(offset[consumed]==end);
        rv_range(t,start,end,RV_STATEMENT,fn,inst+key-1);
    }
    rv_origin_require(offset[consumed]==offset[n]);
}
static RvTrace rv_trace_plan(const RvEmit *e) {
#if defined(OMNIS_SOURCE_COMPILER) || defined(OMNIS_ASSEMBLY_HOST)
    int count=e->program.functions;
    RvTrace t={.code=e->program.code,.multiple=e->program.multiple,.bytes=e->pc};
#else
    /* The historical 0.23 assembly script predates per-image layouts. */
    int count=function_count;
    RvTrace t={.code=core_functions,.bytes=e->pc};
#endif
    rv_origin_require(t.bytes>0 && !(t.bytes&3) && (unsigned)t.bytes<=RV_MAX_CODE);
    t.rows=om_alloc((size_t)(t.bytes/4)*sizeof(RvRange));
    int end=0;
    for(int k=0;k<count;k++) {
        const CoreFunction *f=t.code+k;
        if(!f->source) continue;
        const RvLayout *l=e->functions+k;
        if(!end) rv_range(&t,0,l->start,RV_STARTUP,-1,NULL);
        rv_range(&t,l->start,l->offset[0],RV_FRAME,k,NULL);
        for(int j=0;j<f->count;j+=RV_BATCH) {
            int n=f->count-j;
            rv_site_batch(&t,k,f->code+j,l->offset+j,n>RV_BATCH?RV_BATCH:n);
        }
        end=l->offset[f->count];
    }
    rv_origin_require(end>0 && end==(e->rx?e->rx[RX_copy]:t.bytes));
    rv_range(&t,end,t.bytes,RV_ARITHMETIC,-1,NULL);
    rv_origin_require(t.length && t.rows[t.length-1].end==t.bytes);
    return t;
}

static RvTrace rv_profile_begin(const RvEmit *e) {
    RvTrace trace=rv_trace_plan(e);
    trace.hash=revision_hash((const char *)e->code,(size_t)e->pc);
#ifdef OMNIS_RV_ROM
    if(e->data_size) {
        trace.text_hash=revision_hash((const char *)e->data,e->data_size);
        trace.text_bytes=e->data_size;
    }
#endif
    trace.visits=om_alloc((size_t)(e->pc/4)*sizeof(unsigned));
    memset(trace.visits,0,(size_t)(e->pc/4)*sizeof(unsigned));
    return trace;
}
static void rv_profile_end(const RvTrace *t,const char *result,unsigned count,unsigned stack,unsigned switches) {
    static const char *const kinds[]={"startup","frame","statement","arithmetic"};
    unsigned total=0;
    for(int j=0;j<t->bytes/4;j++) total+=t->visits[j];
    rv_origin_require(total==count);
    printf("{\"format\":\"omnis-rv-profile/1\",\"base\":%u,\"bytes\":%d,"
           "\"sha256\":\"%s\",\"addressRules\":\"%s\",\"instructions\":%u,"
           "\"stack_peak\":%u,\"bank_switches\":%u,\"value\":",
           RV_ROM,t->bytes,t->hash,RV_ADDRESS_ID,count,stack,switches);
    print_core_string(result);
#ifdef OMNIS_RV_ROM
    if(t->text_hash) printf(",\"textSha256\":\"%s\",\"textBytes\":%u",t->text_hash,t->text_bytes);
#endif
    fputs(",\"ranges\":[",stdout);
    for(int j=0;j<t->length;j++) {
        const RvRange *r=t->rows+j;
        unsigned steps_here=0;
        for(int pos=r->first;pos<r->end;pos+=4) steps_here+=t->visits[pos/4];
        printf("%s{\"kind\":\"%s\",\"start\":%u,\"end\":%u,\"instructions\":%u",
               j?",":"",kinds[r->kind],RV_ROM+r->first,RV_ROM+r->end,steps_here);
        if(r->fn>=0) {
            const CoreFunction *f=t->code+r->fn;
            fputs(",\"function\":",stdout);
            print_core_string(f->source->name);
            if(f->source->module) { fputs(",\"module\":",stdout); print_core_string(f->source->module); }
            printf(",\"unit\":%d",f->source->unit);
        }
        if(r->instruction) {
            fputs(",\"origin\":{",stdout);
            print_origin_for(r->instruction->source,r->instruction->line,t->multiple);
            putchar('}');
        }
        putchar('}');
    }
    puts("]}");
}
