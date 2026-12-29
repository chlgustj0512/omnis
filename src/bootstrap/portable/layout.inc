/* The Omnis planner owns entry selection, index assignment and declaration
   layout. The old wire grammar checks the bytes before instructions follow. */
static struct {
    int roots,functions,omitted,sites,dropped,moved,references,changed;
    int rows,batches,bytes,cells;
    int plans,scanned,edge_batches,edges,found,body_bytes,body_rows;
} layout_stats;
static void layout_require(int ok) {
    if(!ok) om_fail("E_LAYOUT","실행 선언, 참조 번호 또는 원본 위치가 검사 결과와 다릅니다.");
}
typedef struct {
    Node *node;
    int from,slot;
    CoreInst *edge;
} LayoutTrace;
static LayoutTrace *layout_trace;
static int trace_count;
static void layout_discovered(int from,CoreInst *instruction) {
    if(!layout_trace) return;
    layout_require(instruction->a>=0 && instruction->a<trace_count);
    LayoutTrace *item=layout_trace+instruction->a;
    layout_require(!item->edge);
    item->from=from;item->edge=instruction;
}
static void layout_roots(int *queue) {
    OmEntry *inputs=om_alloc((size_t)function_count*sizeof(*inputs));
    int *order=om_alloc((size_t)function_count*sizeof(*order));
    for(int j=0;j<function_count;j++) {
        Node *n=functions[j].node;
        inputs[j]=(OmEntry){n->unit,n->alias!=NULL,n->visibility==S_PUBLIC};
    }
    int size=0;
    for(int first=0;first<function_count;first+=MAX_NODES) {
        int n=function_count-first;
        if(n>MAX_NODES) n=MAX_NODES;
        int chosen=om_layout_starts(inputs+first,n,order+size);
        for(int k=0;k<chosen;++k) order[size+k]+=first;
        size+=chosen;
    }
    int k=0;
    for(int j=0;j<function_count;j++) {
        Node *n=functions[j].node;
        if(!n->unit||(n->alias&&n->visibility==S_PUBLIC))
            layout_require(k<size && order[k++]==j+1);
    }
    layout_require(k==size);
    for(int i=0;i<size;i++) core_enqueue(order[i]-1,queue);
    layout_stats.roots=size;
}
static int instruction_calls(CoreOp op);
#ifdef OM_GROW_DOCUMENT
#include "document_layout.inc"
#else
#define document_layout om_layout_indices
#endif
static void layout_indices(void) {
    /* The input node array follows structure numbers, document_index follows
       file order. Preserve the latter unless a linked body was removed. */
    const int nf=function_count,ns=node_count;
    int *owner=om_alloc((size_t)ns*sizeof(*owner));
    int *live=om_alloc((size_t)nf*sizeof(*live));
    int *calls=om_alloc((size_t)nf*sizeof(*calls));
    int *positions=om_alloc((size_t)ns*sizeof(*positions));
    OmSite *sites=om_alloc((size_t)ns*sizeof(*sites));
    for(int j=0;j<nf;j++) {
        int index=functions[j].node->document_index;
        layout_require(index>=0 && index<ns && !owner[index]);
        owner[index]=j+1;
        live[j]=core_functions[j].source!=NULL;
    }
    Node **by_location=om_alloc((size_t)ns*sizeof(*by_location));
    for(int k=0;k<ns;k++) {
        Node *n=nodes[k],*root=n;
        while(root->parent) root=root->parent;
        layout_require(root->document_index>=0 && root->document_index<ns &&
                       n->document_index>=0 && n->document_index<ns);
        sites[k]=(OmSite){n->document_index+1,owner[root->document_index]};
    }
    document_layout(live,nf,sites,ns,calls,positions);
    int kept=0,retained=0;
    for(int j=0;j<nf;j++) {
        if(live[j]) ++kept;
        if(layout_trace) {
            layout_trace[j].node=functions[j].node;
            layout_trace[j].slot=calls[j];
        }
        layout_require(calls[j]==(live[j]?kept:0));
    }
    layout_require(kept==core_function_count && (active_lock||kept==nf));
    for(int k=0;k<ns;k++) {
        int fn=sites[k].owner;
        if(fn&&!live[fn-1]) { layout_require(positions[k]==0);continue; }
        ++retained;
        int pos=positions[k];
        layout_require(pos==(kept==nf?sites[k].original:retained) && !by_location[pos-1]);
        by_location[pos-1]=nodes[k];
        if(pos!=sites[k].original) ++layout_stats.moved;
    }
    for(int j=0;j<nf;j++) if(live[j]) {
        CoreFunction *f=core_functions+j;
        for(int pc=0;pc<f->count;pc++) {
            CoreInst *ins=f->code+pc;
            if(!instruction_calls(ins->op)) continue;
            layout_require(ins->a>=0 && ins->a<nf && calls[ins->a]>0);
            ++layout_stats.references;
            if(calls[ins->a]-1!=ins->a) ++layout_stats.changed;
        }
    }
    /* All tables and cross-references have been checked, including recursive
       calls. The validated relocation is stable and can compact in place. */
    for(int j=0;j<nf;j++) if(calls[j]) {
        CoreFunction *f=core_functions+j;
        for(int pc=0;pc<f->count;pc++) {
            CoreInst *ins=f->code+pc;
            if(instruction_calls(ins->op)) ins->a=calls[ins->a]-1;
        }
        int index=calls[j]-1;
        functions[index]=functions[j];core_functions[index]=*f;
    }
    for(int k=0;k<retained;k++) {
        layout_require(by_location[k]!=NULL);
        by_location[k]->document_index=k;
        if(nf!=kept) nodes[k]=by_location[k];
    }
    function_count=kept;node_count=retained;
    layout_stats.functions=kept;layout_stats.omitted=nf-kept;
    layout_stats.sites=retained;layout_stats.dropped=ns-retained;
}
typedef struct {
    OmDecl facts[OM_DECL_GROUP];
    const char *primary[OM_DECL_GROUP],*secondary[OM_DECL_GROUP];
    OmFields encoded[OM_DECL_GROUP];
    int count;
} LayoutBatch;
static void layout_emit(ObcStream *s,LayoutBatch *b) {
    if(!b->count) return;
    /* Retain a reusable buffer per row, sized to its actual local table. */
    for(int i=0;i<b->count;i++) {
        OmFields *r=b->encoded+i;
        int need=OM_DECL_PREFIX+b->facts[i].slots;
        if(need>r->capacity) {
            r->capacity=need>2*r->capacity?need:2*r->capacity;
            r->words=om_alloc((size_t)r->capacity*sizeof(int));
        }
    }
    om_layout_declare(s->version,b->facts,b->count,b->encoded);
    for(int i=0;i<b->count;i++) {
        const OmFields *r=b->encoded+i;
        int seen=0;
        for(int k=0;k<r->count;k++) {
            int field=r->words[k];
            if(field>=0) obc_uint(s,field,INT_MAX);
            else {
                /* Negative symbols are row-local string references, never
                   offsets into untrusted memory. No repeats or other tags. */
                layout_require((field==-1||field==-2)&&!(seen&-field));
                seen|=-field;
                obc_string(s,field==-1?b->primary[i]:b->secondary[i]);
            }
        }
    }
    ++layout_stats.batches;layout_stats.rows+=b->count;b->count=0;
}
static void layout_add(ObcStream *s,LayoutBatch *b,OmDecl row,const char *primary,const char *secondary) {
    int i=b->count++;
    b->facts[i]=row;b->primary[i]=primary;b->secondary[i]=secondary;
    if(b->count==OM_DECL_GROUP) layout_emit(s,b);
}
static void layout_begin(ObcStream *s,ObcStream *check,int initial,const char *label) {
    LayoutBatch *b=om_alloc(sizeof(*b));
    size_t start=s->out.length;
    layout_add(s,b,(OmDecl){.shape="source",.first=initial,.second=node_count},label,active_lock?active_lock->text:NULL);
    Node **by_location=om_alloc((size_t)node_count*sizeof(*by_location));
    for(int i=0;i<node_count;i++) by_location[nodes[i]->document_index]=nodes[i];
    for(int i=0;i<node_count;i++) {
        Node *n=by_location[i];
        layout_add(s,b,(OmDecl){.shape="location",.first=n->line,.second=n->unit},n->path_text,n->id);
    }
    layout_add(s,b,(OmDecl){.shape="count",.first=type_count},NULL,NULL);
    for(Type t=FIRST_COMPOUND;t<type_count;t++) {
        Family f=types[t].family;
        if(f==F_RECORD) {
            Node *r=record_decls[t];
            layout_add(s,b,(OmDecl){.shape="record",.family=f,.first=r->slot,.origin=r->document_index,
                       .scoped=r->module!=NULL,.visibility=r->visibility},r->name,r->module);
            for(Node *p=r->child;p;p=p->next)
                layout_add(s,b,(OmDecl){.shape="field",.first=p->declared},p->name,NULL);
        } else if(f==F_PLAIN) {
            int bits=bit_width(t);
            layout_add(s,b,(OmDecl){.shape=bits?"bits":"fixed",.family=f,
                       .first=bits?bits:abs(fixed_bits[t]),.second=!bits&&fixed_bits[t]<0},NULL,NULL);
        } else {
            layout_add(s,b,(OmDecl){.shape=f==F_ARRAY?"array":"pair",.family=f,.first=types[t].first,
                       .second=f==F_ARRAY?(int)types[t].array_length:types[t].second},NULL,NULL);
        }
    }
    layout_add(s,b,(OmDecl){.shape="count",.first=function_count},NULL,NULL);
    for(int i=0;i<function_count;i++) {
        CoreFunction *f=core_functions+i;
        Node *n=functions[i].node;
        layout_add(s,b,(OmDecl){.shape="function",.origin=f->source->document_index,.scoped=n->module!=NULL,
                   .visibility=n->visibility,.first=f->result,.second=f->params,.locals=f->locals,
                   .slots=f->slots,.iterators=f->iterators,.commands=f->count},functions[i].name,n->module);
    }
    layout_emit(s,b);wire_flush(s);
    /* Now drive the seed table grammar in compare-only mode. It cannot
       append or reallocate out until the last table byte was consumed. */
    layout_stats.cells=(int)wire_stats.cells;
    layout_stats.bytes=(int)(s->out.length-start);
    check->cursor=(const unsigned char *)s->out.data+start;
    check->end=(const unsigned char *)s->out.data+s->out.length;
    s->mirror=check;
}
