/* Check the entire VM reply by reading it as OBC before publishing.
   A text event borrows immutable UTF-8 from the compiler arena. Its
   length is encoded by Omnis. The actual octets stay out of the VM. */
static struct { unsigned batches,cells,bytes,raw,tags,bits; } wire_stats;
struct WireBatch {
    OmWireCell cells[OM_WIRE_BATCH];
    const char *payload[OM_WIRE_BATCH];
    int count;
};
static void wire_require(int ok) {
    if(!ok) om_fail("E_WRITER","실행 기록을 다시 읽은 결과가 원래 명령과 다릅니다.");
}
static void wire_flush(ObcStream *s) {
    struct WireBatch *w=s->writer;
    if(!w||!w->count) return;
    unsigned char data[OM_WIRE_BATCH*8];
    int size=om_wire_write(w->cells,w->count,data,sizeof(data));
    ObcStream r={.cursor=data,.end=data+size};
    const unsigned char *begin=data;
    for(int i=0;i<w->count;++i) {
        OmWireCell c=w->cells[i];
        if(c.form==OM_WIRE_UINT) {
            int value=obc_uint(&r,0,INT_MAX);
            wire_require((uint64_t)value==c.value);
            if(w->payload[i]) {
                append_bytes(&s->out,(const char *)begin,r.cursor-begin);
                append_bytes(&s->out,w->payload[i],value);
                wire_stats.raw+=value;
                begin=r.cursor;
            }
        } else if(c.form==OM_WIRE_OP) {
            int tag=obc_uint(&r,0,127);
            int op=tag&OBC_OPCODE;
            if(op==OBC_OPCODE) op+=obc_uint(&r,0,OBC_COUNT(obc_ops)-1-OBC_OPCODE);
            wire_require((uint64_t)op==c.value&&!!(tag&OBC_SAME_LOCATION)==c.same&&
                         !!(tag&OBC_UNTYPED)==!c.width);
            ++wire_stats.tags;
        } else {
            wire_require(c.form==OM_WIRE_BITS&&c.width>=1&&c.width<=8&&r.end-r.cursor>=c.width);
            uint64_t bits=0;
            for(int j=0;j<c.width;j++) bits|=(uint64_t)(*r.cursor++)<<(8*j);
            wire_require(bits==c.value);
            ++wire_stats.bits;
        }
    }
    wire_require(r.cursor==r.end);
    if(begin<r.end) append_bytes(&s->out,(const char *)begin,r.end-begin);
    wire_stats.bytes+=size;
    wire_stats.cells+=w->count;
    ++wire_stats.batches;
    w->count=0;
}
static void wire_put(ObcStream *s,OmWireCell cell) {
    struct WireBatch *w=s->writer;
    if(w->count==OM_WIRE_BATCH) wire_flush(s);
    w->payload[w->count]=NULL;
    w->cells[w->count++]=cell;
}
static void obc_read_profile(ObcStream *stream);
static void wire_start(ObcStream *s,int scope,int text) {
    unsigned char header[15];
    int n=om_wire_header(s->version,s->machine,s->tasks,scope,s->list_replace,s->arrays,text,
                         header,sizeof(header));
    size_t magic=sizeof(obc_magic)-1;
    wire_require((size_t)n>magic&&!memcmp(header,obc_magic,magic));
    ObcStream r={.cursor=header+magic,.end=header+n};
    obc_read_profile(&r);
    wire_require(r.cursor==r.end&&s->version==r.version&&s->machine==r.machine&&
        s->tasks==r.tasks&&s->arrays==r.arrays&&s->list_replace==r.list_replace&&
        s->text_build==r.text_build&&s->text_ops==r.text_ops&&
        scope==r.groups+r.cleanups+r.files+r.handoff+r.channels+r.record_channels+r.chunks);
    append_bytes(&s->out,(const char *)header,n);
    wire_stats.bytes=n;
    s->writer=om_alloc(sizeof(*s->writer));
}
