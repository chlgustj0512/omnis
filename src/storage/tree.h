/* A bulk-loaded B+ tree. IDs are 1-based. Only leaves contain values.
   Each branch entry names a child by its inclusive minimum key. */
typedef struct { Span key,value; } Row;
typedef struct { Page *pages; uint32_t count,cap,root,depth; } Tree;
typedef struct { Span low; uint32_t id; } Ref;

static Span tagged(Byte tag,Span name) {
    if (tag!=SCHEMA) key_check(name);
    Byte *p=alloc(name.n+1,1);
    p[0]=tag;
    if (name.n) memcpy(p+1,name.p,name.n);
    return (Span){p,name.n+1};
}
static Byte *page(const Tree *tree,uint32_t id) {
    require(id && id<=tree->count);
    return tree->pages[id-1].b;
}
static uint32_t new_page(Tree *tree,uint32_t kind,uint32_t level) {
    if (tree->count>=MAX_PAGES) fail("E_CAPACITY");
    if (tree->count==tree->cap) {
        tree->cap=tree->cap?tree->cap*2:8;
        Page *grown=realloc(tree->pages,(size_t)tree->cap*PAGE);
        if (!grown) fail("E_MEMORY");
        tree->pages=grown;
    }
    uint32_t id=++tree->count;
    Byte *p=page(tree,id);
    memset(p,0,PAGE);
    w32(p,id); w32(p+4,kind); w32(p+8,DATA); w32(p+16,level);
    return id;
}
static uint32_t blob(Tree *tree,Span value) {
    uint32_t first=tree->count+1;
    while (value.n) {
        uint32_t id=new_page(tree,OVERFLOW,0);
        Byte *p=page(tree,id);
        uint32_t n=value.n>END-DATA ? END-DATA : value.n;
        memcpy(p+DATA,value.p,n);
        w32(p+8,DATA+n);
        value.p+=n; value.n-=n;
        if (value.n) w32(p+12,id+1);
    }
    return first;
}
static Tree pack(const Row *rows,uint32_t n) {
    require(n>0);
    if (n>MAX_RECORDS) fail("E_CAPACITY");
    Tree tree={0};
    Ref *level=alloc(n,sizeof(Ref));
    uint32_t count=0,leaf=0;
    for (uint32_t i=0;i<n;++i) {
        Span k=rows[i].key,v=rows[i].value;
        if (i) require(cmp(rows[i-1].key,k)<0);
        uint32_t size=v.n>INLINE_LIMIT ? 0 : v.n;
        if (!leaf || u32(page(&tree,leaf)+8)+10+k.n+size>END) {
            uint32_t next=new_page(&tree,LEAF,0);
            if (leaf) w32(page(&tree,leaf)+12,next);
            leaf=next;
            w32(page(&tree,leaf)+20,i);
            level[count++]=(Ref){k,leaf};
        }
        uint32_t ptr=v.n>INLINE_LIMIT ? blob(&tree,v) : 0;
        Byte *p=page(&tree,leaf);
        uint32_t off=u32(p+8);
        w16(p+off,k.n); w32(p+off+2,v.n); w32(p+off+6,ptr);
        memcpy(p+off+10,k.p,k.n);
        if (size) memcpy(p+off+10+k.n,v.p,size);
        w32(p+8,off+10+k.n+size);
    }
    tree.depth=1;
    while (count>1) {
        uint32_t parent=0,parents=0;
        for (uint32_t i=0;i<count;++i) {
            Ref child=level[i];
            if (!parent || u32(page(&tree,parent)+8)+6+child.low.n>END) {
                parent=new_page(&tree,BRANCH,tree.depth);
                level[parents++]=(Ref){child.low,parent};
            }
            Byte *p=page(&tree,parent);
            uint32_t off=u32(p+8);
            w16(p+off,child.low.n); w32(p+off+2,child.id);
            memcpy(p+off+6,child.low.p,child.low.n);
            w32(p+8,off+6+child.low.n);
        }
        count=parents;
        ++tree.depth;
    }
    tree.root=level[0].id;
    for (uint32_t i=0;i<tree.count;++i) seal(tree.pages[i].b);
    free(level);
    return tree;
}

/* Treat page offsets and lengths as untrusted until the complete image
   has been checked. Repacking verifies all separator keys, counts, links,
   padding, overflow ownership and the exact set of allocated pages. */
static Row *decode(Tree *tree,uint32_t n,const Byte *schema,uint64_t rev) {
    require(n && n<=MAX_RECORDS && rev<n);
    Row *rows=alloc(n,sizeof(Row));
    Byte *used=alloc(tree->count+1,1);
    Byte *seen=alloc(n,1);
    uint32_t i=0,receipts=0;
    for (uint32_t id=1;id<=tree->count;++id) {
        Byte *p=page(tree,id);
        uint32_t end=u32(p+8);
        require(sealed(p) && u32(p)==id && end>DATA && end<=END);
        if (u32(p+4)!=LEAF) continue;
        for (uint32_t off=DATA;off<end;) {
            require(i<n && end-off>=10);
            uint32_t nk=u16(p+off),nv=u32(p+off+2),link=u32(p+off+6);
            off+=10;
            require(nk && nk<=MAX_KEY+1 && nk<=end-off && nv<=MAX_VALUE);
            Span k={p+off,nk};
            off+=nk;
            if (i) {
                require((k.p[0]==USER || k.p[0]==RECEIPT) && cmp(rows[i-1].key,k)<0);
                key_check((Span){k.p+1,k.n-1});
            } else require(nk==1 && k.p[0]==SCHEMA && nv);
            Span v={p+off,nv};
            if (nv<=INLINE_LIMIT) {
                require(!link && nv<=end-off);
                off+=nv;
            } else {
                require((uint64_t)nv<=(uint64_t)tree->count*(END-DATA));
                Byte *dest=alloc(nv,1);
                v.p=dest;
                uint32_t remaining=nv;
                while (remaining) {
                    Byte *q=page(tree,link);
                    require(!used[link] && u32(q+4)==OVERFLOW);
                    used[link]=1;
                    uint32_t part=remaining>END-DATA ? END-DATA : remaining;
                    require(u32(q+8)==part+DATA);
                    memcpy(dest,q+DATA,part);
                    dest+=part; remaining-=part;
                    link=u32(q+12);
                }
                require(!link);
            }
            if (!i) {
                Byte digest[32]; hash(v.p,nv,digest);
                require(!memcmp(digest,schema,32));
            }
            if (k.p[0]==RECEIPT) {
                require(nv==40);
                uint64_t version=u64(v.p);
                require(version && version<=rev && !seen[version]);
                seen[version]=1; ++receipts;
            }
            rows[i++]=(Row){k,v};
        }
    }
    require(i==n && receipts==rev);
    Tree canonical=pack(rows,n);
    require(tree->root==canonical.root && tree->depth==canonical.depth &&
            tree->count==canonical.count && !memcmp(tree->pages,canonical.pages,(size_t)tree->count*PAGE));
    free(canonical.pages); free(used); free(seen);
    return rows;
}
static Row *find(const Tree *tree,Row *rows,Span key) {
    const Byte *p=page(tree,tree->root);
    while (u32(p+4)==BRANCH) {
        uint32_t next=0;
        for (uint32_t off=DATA;off<u32(p+8);) {
            uint32_t nk=u16(p+off);
            if (cmp((Span){p+off+6,nk},key)>0) break;
            next=u32(p+off+2);
            off+=nk+6;
        }
        if (!next) return NULL;
        p=page(tree,next);
    }
    uint32_t index=u32(p+20);
    for (uint32_t off=DATA;off<u32(p+8);++index) {
        int c=cmp(rows[index].key,key);
        if (!c) return rows+index;
        if (c>0) break;
        off+=10+u16(p+off)+(u32(p+off+6)?0:u32(p+off+2));
    }
    return NULL;
}
