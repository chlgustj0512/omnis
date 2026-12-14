/* A single container binds the journal to the exact database. Page 0 is
   immutable. Blocks 1,2 hold the checkpoint and the redo commit marker.
   Logical page i uses physical blocks 2*i+1 (base) and 2*i+2 (redo). */
typedef struct {
    HANDLE file;
    Page header,checkpoint;
    Tree tree;
    Row *rows;
    uint32_t count,changed;
    uint64_t rev;
    int recovered,ignored;
} Store;

static uint64_t offset(uint32_t id,int redo) { return (uint64_t)(2*id+1+redo)*PAGE; }
static int marked(const Byte *meta,uint32_t id) {
    return (meta[MASK+(id-1)/8]>>((id-1)%8))&1;
}
static void mark(Byte *meta,uint32_t id) {
    meta[MASK+(id-1)/8]|=(Byte)(1u<<((id-1)%8));
}
static void head(Byte *h,Span schema) {
    memcpy(h,"OMNISDB1",8); w32(h+8,1); w32(h+12,PAGE);
    random_bytes(h+16,16);
    hash(schema.p,schema.n,h+32);
    seal(h);
}
static void metadata(Byte *m,const Store *db,const Tree *tree,uint32_t rows,uint64_t rev) {
    memset(m,0,PAGE);
    memcpy(m,"OMBASE01",8);
    memcpy(m+8,db->header.b+8,24);
    w64(m+32,rev); w32(m+40,tree->count); w32(m+44,tree->root);
    w32(m+48,1); w32(m+52,rows); w32(m+56,tree->depth);
    hash(tree->pages,(size_t)tree->count*PAGE,m+64);
    memcpy(m+96,db->header.b+32,32);
    seal(m);
}
static void check_meta(const Byte *m,const Store *db,int redo) {
    uint32_t n=u32(m+40);
    require(!memcmp(m,redo?"OMREDO01":"OMBASE01",8) &&
            !memcmp(m+8,db->header.b+8,24) && !memcmp(m+96,db->header.b+32,32));
    require(n && n<=MAX_PAGES && u32(m+44)>0 && u32(m+44)<=n && u32(m+48)==1);
    require(u32(m+52) && u32(m+52)<=MAX_RECORDS && u32(m+56) && !u32(m+60));
    if (redo) {
        require(u64(m+32)>0 && !zeros(m+MASK,MAX_PAGES/8));
        for (uint32_t i=n+1;i<=MAX_PAGES;++i) require(!marked(m,i));
        require(zeros(m+MASK+MAX_PAGES/8,END-MASK-MAX_PAGES/8));
    } else require(zeros(m+128,END-128));
}
/* Reconstruct without touching the checkpoint. A sealed marker with a bad
   page is corruption, never an uncommitted tail. */
static void load_tree(Store *db,const Byte *m) {
    Tree *tree=&db->tree;
    db->count=u32(m+52); db->rev=u64(m+32);
    tree->root=u32(m+44); tree->depth=u32(m+56);
    tree->count=tree->cap=u32(m+40);
    tree->pages=alloc(tree->count,PAGE);
    for (uint32_t i=1;i<=tree->count;++i)
        read_at(db->file,offset(i,marked(m,i)),page(tree,i),PAGE);
    Byte digest[32];
    hash(tree->pages,(size_t)tree->count*PAGE,digest);
    require(!memcmp(m+64,digest,32));
    db->rows=decode(tree,db->count,m+96,db->rev);
}
static void clear_log(HANDLE f) {
    Page zero={0};
    write_at(f,2*PAGE,zero.b,PAGE,"clear");
    sync_file(f,"clear-sync");
}
static void checkpoint(Store *db,const Tree *tree,const Byte *m) {
    for (uint32_t i=1;i<=tree->count;++i)
        if (marked(m,i)) write_at(db->file,offset(i,0),page(tree,i),PAGE,"base-page");
    sync_file(db->file,"base-sync");
    Byte *cp=db->checkpoint.b;
    metadata(cp,db,tree,u32(m+52),u64(m+32));
    write_at(db->file,PAGE,cp,PAGE,"base-meta");
    sync_file(db->file,"checkpoint-sync");
    clear_log(db->file);
}
static void open_store(Store *db,const wchar_t *path,int backup) {
    HANDLE f=db->file=open_db(path,backup);
    Byte *h=db->header.b,*cp=db->checkpoint.b;
    Page journal;
    Byte *m=journal.b;
    read_at(f,0,h,PAGE);
    if (memcmp(h,"OMNISDB1",8) || u32(h+8)!=1 || u32(h+12)!=PAGE) fail("E_FORMAT");
    require(sealed(h) && zeros(h+64,END-64));
    read_at(f,PAGE,cp,PAGE);
    read_at(f,2*PAGE,m,PAGE);
    if (backup && !zeros(m,PAGE)) fail("E_BACKUP_PENDING");
    if (sealed(m)) {
        check_meta(m,db,1);
        if (sealed(cp)) {
            check_meta(cp,db,0);
            uint64_t prior=u64(cp+32),next=u64(m+32);
            require((prior==next && !memcmp(cp+64,m+64,32)) ||
                    (prior<MAX_RECORDS && prior+1==next && !memcmp(cp+64,m+128,32)));
            for (uint32_t i=u32(cp+40)+1;i<=u32(m+40);++i) require(marked(m,i));
        }
        load_tree(db,m);
        /* A new process may see a marker which had not yet been flushed. */
        sync_file(f,"recover-sync");
        checkpoint(db,&db->tree,m);
        db->recovered=1;
    } else {
        require(sealed(cp));
        check_meta(cp,db,0);
        load_tree(db,cp);
        if (!zeros(m,PAGE)) {
            /* Only safe after every base page and its root have passed. */
            db->ignored=1;
            clear_log(f);
        }
    }
}
static void save(Store *db,Tree *tree,uint32_t n) {
    Page journal;
    Byte *m=journal.b;
    metadata(m,db,tree,n,db->rev+1);
    memcpy(m,"OMREDO01",8);
    memcpy(m+128,db->checkpoint.b+64,32);
    phase="before";
    /* A previous process may have died between clearing a marker and
       flushing it. Persist that clear before recycling any redo slot. */
    sync_file(db->file,"reuse-sync");
    for (uint32_t i=1;i<=tree->count;++i) {
        if (i<=db->tree.count && !memcmp(page(tree,i),page(&db->tree,i),PAGE)) continue;
        mark(m,i); ++db->changed;
        write_at(db->file,offset(i,1),page(tree,i),PAGE,"redo-page");
    }
    sync_file(db->file,"redo-sync");
    seal(m);
    phase="unknown";
    write_at(db->file,2*PAGE,m,PAGE,"commit");
    sync_file(db->file,"commit-sync");
    phase="recorded";
    checkpoint(db,tree,m);
    db->tree=*tree; db->count=n; ++db->rev;
}
static void snapshot(Store *db,const wchar_t *path) {
    HANDLE f=create_new(path);
    Page zero={0};
    write_at(f,0,db->header.b,PAGE,"header");
    write_at(f,PAGE,db->checkpoint.b,PAGE,"base-meta");
    write_at(f,2*PAGE,zero.b,PAGE,"empty-log");
    for (uint32_t i=1;i<=db->tree.count;++i)
        write_at(f,offset(i,0),page(&db->tree,i),PAGE,"base-page");
    publish(path);
}
