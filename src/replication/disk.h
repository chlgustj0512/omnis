/* The checked page store supplies exclusive open, crash recovery, and flush
   ordering. Keep one document of hard state and one receipt per durable save. */
enum { HARD_HEADER=24, MAX_SAVES=65535 };
typedef struct { Byte key[10],data[40]; } Stamp;
static Stamp stamps[MAX_SAVES+1];
static Store db;
static Byte contract[48];
static const Byte schema_key[]={SCHEMA},state_key[]={USER,'r'};
static Byte buffer[HARD_HEADER+MAX_ITEM*MAX_LOG];

static int valid_key(const char *key,uint32_t n) {
    if (!n || n>KEY_BYTES) return 0;
    for (uint32_t i=0;i<n;i++) if ((Byte)key[i]<=32 || key[i]==127) return 0;
    return MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,key,(int)n,NULL,0)>0;
}
static uint32_t encode_item(Byte *p,const Item *e) {
    uint32_t k=(uint32_t)strlen(e->key);
    w32(p,e->term); w32(p+4,e->expected); w64(p+8,e->id);
    w16(p+16,k); w16(p+18,e->size);
    memcpy(p+20,e->key,k); memcpy(p+20+k,e->value,e->size);
    return 20+k+e->size;
}
static uint32_t decode_item(const Byte *p,uint32_t available,Item *out) {
    if (available<20) return 0;
    uint32_t k=u16(p+16),n=u16(p+18);
    if (!u32(p) || k>KEY_BYTES || n>VALUE_BYTES || available<20+k+n) return 0;
    Item e={.term=u32(p),.expected=u32(p+4),.id=u64(p+8),.size=n};
    if (e.id) {
        if (!valid_key((const char *)p+20,k) || (e.expected!=ANY_INDEX && e.expected>MAX_LOG)) return 0;
    } else if (k || n || e.expected) return 0;
    memcpy(e.key,p+20,k); memcpy(e.value,p+20+k,n);
    *out=e;
    return 20+k+n;
}
static Span hard_state(void) {
    memcpy(buffer,"OMRAFT01",8);
    w32(buffer+8,r.term); w32(buffer+12,r.vote); w32(buffer+16,r.commit); w32(buffer+20,r.last);
    uint32_t at=HARD_HEADER;
    for (uint32_t i=1;i<=r.last;i++) at+=encode_item(buffer+at,&r.log[i]);
    return (Span){buffer,at};
}
static void restore_state(Span value) {
    const Byte *p=value.p;
    require(value.n>=HARD_HEADER && !memcmp(p,"OMRAFT01",8));
    r.term=u32(p+8); r.vote=u32(p+12); r.commit=u32(p+16); r.last=u32(p+20);
    require(r.vote<=r.n && (!r.vote || r.term) && r.commit<=r.last && r.last<=MAX_LOG);
    r.known=r.commit;
    uint32_t at=HARD_HEADER;
    for (uint32_t i=1;i<=r.last;i++) {
        Item *e=&r.log[i];
        uint32_t bytes=decode_item(p+at,value.n-at,e);
        require(bytes && e->term>=r.log[i-1].term && e->term<=r.term);
        if (e->id) {
            require(e->term==r.log[i-1].term && !receipt(e->id,i-1));
            require(e->expected==ANY_INDEX || latest(e->key,i-1)==e->expected);
        } else require(e->term>r.log[i-1].term);
        at+=bytes;
    }
    require(at==value.n);
}
static void stamp_name(uint32_t rev,Byte *out) {
    out[0]=RECEIPT; out[1]='r';
    for (uint32_t i=0;i<8;i++) out[9-i]=(Byte)hexdigit(rev>>(4*i));
}
static Tree contents(uint32_t rev) {
    Span data=hard_state();
    if (rev) {
        stamp_name(rev,stamps[rev].key);
        w64(stamps[rev].data,rev);
        hash(data.p,data.n,stamps[rev].data+8);
    }
    Row *items=alloc(2+rev,sizeof(Row));
    items[0]=(Row){{schema_key,1},{contract,sizeof(contract)}};
    items[1]=(Row){{state_key,2},data};
    for (uint32_t i=1;i<=rev;i++) items[i+1]=(Row){{stamps[i].key,10},{stamps[i].data,40}};
    Tree tree=pack(items,2+rev);
    free(items);
    return tree;
}
static void persist(void) {
    if (db.rev>=MAX_SAVES) fail("E_STORE_FULL");
    Tree next=contents((uint32_t)db.rev+1);
    Page *old=db.tree.pages;
    save(&db,&next,(uint32_t)db.rev+3);
    free(old);
    phase="none";
}
static void storage(const wchar_t *path,Span config,uint32_t initialize) {
    memcpy(contract,"OMNODE01",8);
    hash(config.p,config.n,contract+8);
    w32(contract+40,r.n);
    if (initialize) {
        w32(contract+44,initialize);
        head(db.header.b,(Span){contract,sizeof(contract)});
        db.tree=contents(0);
        db.count=2;
        metadata(db.checkpoint.b,&db,&db.tree,db.count,0);
        snapshot(&db,path);
        return;
    }
    open_store(&db,path,0);
    Span spec=db.rows[0].value;
    if (spec.n!=sizeof(contract) || memcmp(spec.p,contract,44)) fail("E_DEPLOYMENT");
    r.id=u32(spec.p+44);
    require(r.id && r.id<=r.n);
    w32(contract+44,r.id);
    require(db.rev<=MAX_SAVES && db.count==db.rev+2);
    require(!cmp(db.rows[1].key,(Span){state_key,2}));
    restore_state(db.rows[1].value);
    for (uint32_t i=1;i<=db.rev;i++) {
        Row row=db.rows[i+1];
        stamp_name(i,stamps[i].key);
        require(!cmp(row.key,(Span){stamps[i].key,10}) && u64(row.value.p)==i);
        memcpy(stamps[i].data,row.value.p,40);
    }
    if (db.rev) {
        Byte digest[32];
        hash(db.rows[1].value.p,db.rows[1].value.n,digest);
        require(!memcmp(digest,stamps[db.rev].data+8,32));
    } else require(!r.term && !r.last);
    if (db.rows[1].value.n>INLINE_LIMIT) free((void *)db.rows[1].value.p);
    free(db.rows);
    db.rows=NULL;
}
