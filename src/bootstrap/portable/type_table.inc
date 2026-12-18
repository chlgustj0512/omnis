/* OBC1 has at most 3 bytes per unsigned integer in this table.
   Decode the next 128 starts plus two bytes for a split integer. Only
   advance the real stream after the independent host agrees with the VM.
   Name payloads still undergo UTF-8 and NFC validation in obc_name. */
enum { TT_COUNT, TT_KIND, TT_MACHINE, TT_FIRST, TT_SECOND, TT_NAME, TT_ORIGIN,
       TT_SCOPE, TT_MODULE, TT_FIELDS, TT_FIELD, TT_REFERENCE };
typedef struct TypeTrace {
    OmTypeTable table;
    const unsigned char *start,*window;
    int next,role,words,chunks,length,storage[MAX_NODES+1],*offsets,entries;
} TypeTrace;
/* Header phases 7 and 8 use the same scope decoder as nominal types. */
enum { FH_COUNT, FH_NAME, FH_ORIGIN, FH_RESULT, FH_PARAMS, FH_SLOTS, FH_LOCAL,
       FH_ITERATORS=9, FH_CODE };
static TypeTrace type_trace,header_trace;
static ObcStream *type_source(ObcStream *s) {
#ifdef OM_WIRE_HOST
    if(!s->cursor) return s->mirror;
#endif
    return s;
}
static void table_begin(ObcStream *s) {
    ObcStream *r=type_source(s);
    if(!r || !om_types_ready()) return;
#ifdef OM_PROFILE_CLIENT
    if(!profile_input) return;
#endif
    TypeTrace *x=&type_trace;
    memset(x,0,sizeof(*x));
    x->start=r->cursor;
    x->offsets=x->storage;
    x->table=(OmTypeTable){.version=s->version,.machine=s->machine,.tasks=s->tasks,
        .level=s->groups+s->cleanups+s->files+s->handoff+s->channels+s->record_channels+s->chunks,
        .arrays=s->arrays,.origins=s->origin_count,.index=FIRST_COMPOUND};
    r->trace=x;
}
static void headers_begin(ObcStream *s) {
    ObcStream *r=type_source(s);
    if(!r || !om_headers_ready()) return;
#ifdef OM_PROFILE_CLIENT
    if(!profile_input) return;
#endif
    TypeTrace *x=&header_trace;
    memset(x,0,sizeof(*x));
    x->start=r->cursor;
    x->offsets=x->storage;
    x->table=(OmTypeTable){.headers=1,.version=s->version,.origins=s->origin_count,
                          .type_limit=type_count,.declarations=s->declarations};
    r->trace=x;
}
static void table_role(ObcStream *s,int step) {
    ObcStream *r=type_source(s);
    if(r && r->trace) r->trace->role=step;
}
static int table_number(ObcStream *s,const unsigned char *p,int ref) {
    TypeTrace *x=s->trace;
    OmTypeTable *t=&x->table;
    if(x->next==t->count) {
        obc_expect(t->phase!=OM_TYPE_END && (!x->window || p-x->window==t->used));
        x->window=p;
        size_t n=(size_t)(s->end-p);
        if(n>OM_TYPE_WINDOW+OM_TYPE_LOOKAHEAD) n=OM_TYPE_WINDOW+OM_TYPE_LOOKAHEAD;
        obc_expect(om_type_chunk(t,p,(int)n));
        obc_expect(t->used>0 && t->used<=s->end-p);
        x->next=0;++x->chunks;
    }
    const OmTypeCell *cell=t->cells+x->next++;
    obc_expect(cell->step==x->role && cell->offset==p-x->window &&
               cell->size==s->cursor-p && cell->number==ref);
    ++x->words;
    if(cell->step==(t->headers?(int)FH_NAME:(int)TT_KIND)) {
        int base=t->headers?0:FIRST_COMPOUND;
        obc_expect(x->entries<(t->headers?function_count:MAX_NODES)-base);
        x->offsets[base+x->entries++]=(int)(p-x->start);
    }
    return cell->number;
}
static void table_end(ObcStream *s,int count) {
    ObcStream *r=type_source(s);
    if(!r || !r->trace) return;
    TypeTrace *x=r->trace;
    OmTypeTable *t=&x->table;
    obc_expect(t->phase==OM_TYPE_END && t->total==count && t->index==count &&
               t->declarations==s->declarations && !t->left && !t->first && !t->family &&
               !t->params && x->entries==count-(t->headers?0:FIRST_COMPOUND) && x->next==t->count &&
               x->window && r->cursor-x->window==t->used);
    x->offsets[count]=x->length=(int)(r->cursor-x->start);
    r->trace=NULL;
}
