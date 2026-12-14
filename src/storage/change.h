typedef struct { Row row; int remove; } Change;
static int order_changes(const void *a,const void *b) {
    return cmp(((const Change *)a)->row.key,((const Change *)b)->row.key);
}
static void ordered(Change *ops,uint32_t n) {
    qsort(ops,n,sizeof(Change),order_changes);
    for (uint32_t i=1;i<n;++i)
        if (!cmp(ops[i-1].row.key,ops[i].row.key)) fail("E_DUPLICATE_KEY");
}
static Change *batch(Span wire,uint32_t *count) {
    if (wire.n<12 || memcmp(wire.p,"OMBATCH1",8)) fail("E_BATCH");
    uint32_t n=*count=u32(wire.p+8),off=12;
    if (!n || n>=MAX_RECORDS) fail("E_BATCH");
    Change *changes=alloc(n+1,sizeof(Change));
    for (uint32_t i=0;i<n;++i) {
        if (wire.n-off<7) fail("E_BATCH");
        uint32_t op=wire.p[off],nk=u16(wire.p+off+1),nv=u32(wire.p+off+3);
        off+=7;
        if (op>1 || (op && nv) || nv>MAX_VALUE || nk>wire.n-off || nv>wire.n-off-nk) fail("E_BATCH");
        changes[i].remove=(int)op;
        changes[i].row.key=tagged(USER,(Span){wire.p+off,nk});
        changes[i].row.value=(Span){wire.p+off+nk,nv};
        off+=nk+nv;
    }
    if (off!=wire.n) fail("E_BATCH");
    ordered(changes,n);
    return changes;
}
/* Bind retries to the same base token and canonical operations. Empty
   values and deletions have distinct op bytes. */
static void fingerprint(Span token,const Change *ops,uint32_t n,Byte out[32]) {
    size_t bytes=64+(size_t)n*65;
    Byte *buf=alloc(bytes,1);
    memcpy(buf,token.p,64);
    for (uint32_t i=0;i<n;++i) {
        Byte *p=buf+64+65*i;
        Row r=ops[i].row;
        p[0]=(Byte)ops[i].remove;
        hash(r.key.p,r.key.n,p+1);
        hash(r.value.p,r.value.n,p+33);
    }
    hash(buf,bytes,out);
    free(buf);
}
static uint64_t apply(Store *db,Span token,Span id,Change *ops,uint32_t n,int *again) {
    if (token.n!=64) fail("E_TOKEN");
    Span k=tagged(RECEIPT,id);
    Byte saved[40];
    w64(saved,db->rev+1);
    fingerprint(token,ops,n,saved+8);
    Row *prior=find(&db->tree,db->rows,k);
    if (prior) {
        if (memcmp(prior->value.p+8,saved+8,32)) fail("E_REUSED_ID");
        *again=1;
        return u64(prior->value.p);
    }
    char expected[65];
    hex(db->checkpoint.b+END,32,expected);
    if (memcmp(expected,token.p,64)) fail("E_STALE");
    ops[n++]=(Change){{k,{saved,40}},0};
    Row *rows=alloc(db->count+n,sizeof(Row));
    uint32_t i=0,j=0,size=0;
    while (i<db->count || j<n) {
        int c=i==db->count?1:j==n?-1:cmp(db->rows[i].key,ops[j].row.key);
        if (c<0) rows[size++]=db->rows[i++];
        else {
            if (ops[j].remove) {
                if (c) fail("E_MISSING");
            } else rows[size++]=ops[j].row;
            if (!c) ++i;
            ++j;
        }
    }
    Tree next=pack(rows,size);
    save(db,&next,size);
    return db->rev;
}
static void export_all(const Store *db,const wchar_t *path) {
    HANDLE f=create_new(path);
    Byte header[12]="OMBATCH1";
    w32(header+8,(uint32_t)(db->count-1-db->rev));
    write_at(f,0,header,12,"export-header");
    uint64_t at=12;
    for (uint32_t i=1;i<db->count && db->rows[i].key.p[0]==USER;++i) {
        Row r=db->rows[i];
        Byte entry[7]={0};
        w16(entry+1,r.key.n-1); w32(entry+3,r.value.n);
        write_at(f,at,entry,7,"export-entry"); at+=7;
        write_at(f,at,r.key.p+1,r.key.n-1,"export-key"); at+=r.key.n-1;
        write_at(f,at,r.value.p,r.value.n,"export-value"); at+=r.value.n;
    }
    publish(path);
}
