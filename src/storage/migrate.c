/* One typed table per store. Both the inactive rows and their progress marker
   use the existing WAL. Every operation holds the store's exclusive handle. */
#include "base.h"
#include "file.h"
#include "tree.h"
#include "journal.h"
#include "change.h"
#include "columns.h"

enum { IDLE, COPYING, READY, VERIFIED, LIVE, META=84, DAY_SECONDS=86400 };
static const char *const states[]={"idle","copy","ready","verified","live"};
static const char *const format="omnis.table/1";
typedef struct {
    Schema old,next;
    Mapping map;
    uint32_t high,days,expected,cursor,processed,failed;
    Byte bank,state,archive,token[32];
    uint64_t until;
    char job[65];
} Catalog;
typedef struct { uint32_t id; Span value; } Entry;
typedef struct { Entry *v; uint32_t n; } Rows;
typedef struct {
    Store db;
    Catalog cat;
    Rows a,b,errors;
} Table;

static uint64_t clock_seconds(void) {
#ifdef OMNIS_STORE_TESTING
    const char *fake=getenv("OMNIS_MIGRATE_TIME");
    if (fake) return positive(literal(fake),0);
#endif
    FILETIME t;
    GetSystemTimeAsFileTime(&t);
    uint64_t ticks=(uint64_t)t.dwHighDateTime<<32|t.dwLowDateTime;
    return ticks/10000000-11644473600ULL;
}
static Span meta_key(void) { return tagged(USER,literal("@")); }
static Span row_key(Byte bank,uint32_t id) {
    Byte data[9]={bank};
    for (uint32_t i=0;i<8;i++) data[8-i]=(Byte)hexdigit(id>>(4*i));
    return tagged(USER,(Span){data,9});
}
static uint32_t parse_key(Span key) {
    require(key.n==10);
    uint32_t id=0;
    for (uint32_t i=2;i<10;i++) {
        Byte c=key.p[i];
        require((c>='0' && c<='9') || (c>='a' && c<='f'));
        id=id*16+(c<='9'?c-'0':c-'a'+10);
    }
    require(id!=0);
    return id;
}
static Byte other(Byte bank) { return bank=='A'?'B':'A'; }
static Rows *rows(Table *t,Byte bank) { return bank=='A'?&t->a:&t->b; }
static const Schema *active(const Catalog *c) { return c->state==LIVE?&c->next:&c->old; }
static Byte current(const Catalog *c) { return c->state==LIVE && c->map.copy?other(c->bank):c->bank; }

static Span manifest(const Catalog *c,int identity) {
    /* Identity excludes progress, time and revision counters updated by the job. */
    Span a=c->old.spec,b=c->next.spec;
    Byte *p=alloc(META+a.n+b.n,1);
    memcpy(p,"OMMOVE01",8);
    w32(p+8,c->high);
    p[12]=c->bank; p[14]=c->archive;
    w32(p+16,c->days);
    memcpy(p+24,c->token,32);
    w32(p+68,a.n); w32(p+72,b.n);
    if (!identity) {
        p[13]=c->state; w32(p+20,c->expected);
        w32(p+56,c->cursor); w32(p+60,c->processed); w32(p+64,c->failed);
        w64(p+76,c->until);
    }
    memcpy(p+META,a.p,a.n);
    if (b.n) memcpy(p+META+a.n,b.p,b.n);
    return (Span){p,META+a.n+b.n};
}
static void identify(Catalog *c) {
    Span body=manifest(c,1);
    Byte digest[32];
    hash(body.p,body.n,digest);
    hex(digest,32,c->job);
    free((void *)body.p);
}
static void load_meta(Catalog *c,Span meta) {
    const Byte *p=meta.p;
    require(meta.n>=META && !memcmp(p,"OMMOVE01",8) && !p[15]);
    uint32_t a=u32(p+68),b=u32(p+72);
    require(a<=SPEC_SIZE && b<=SPEC_SIZE && META+a+b==meta.n);
    c->old=parse_spec((Span){p+META,a});
    c->high=u32(p+8); c->bank=p[12]; c->state=p[13]; c->archive=p[14];
    require(c->high>=highest(&c->old) && (c->bank=='A'||c->bank=='B') && c->state<=LIVE && c->archive<=1);
    c->days=u32(p+16); c->expected=u32(p+20);
    memcpy(c->token,p+24,32);
    c->cursor=u32(p+56); c->processed=u32(p+60); c->failed=u32(p+64);
    c->until=u64(p+76);
    if (!c->state) {
        require(!b && !c->archive && zeros(p+16,52) && !c->until);
        return;
    }
    require(c->days && c->days<=36500 && c->expected && c->failed<=c->processed);
    require((c->state==LIVE)==(c->until!=0));
    c->next=parse_spec((Span){p+META+a,b});
    c->map=match_fields(&c->old,&c->next,c->high,c->archive);
    identify(c);
}
static void open_table(Table *t,const wchar_t *path) {
    Store *db=&t->db;
    open_store(db,path,0);
    if (!same(db->rows[0].value,format)) fail("E_TABLE");
    Row *m=find(&db->tree,db->rows,meta_key());
    require(m!=NULL);
    load_meta(&t->cat,m->value);
    Catalog *c=&t->cat;
    require(c->expected<=db->rev);
    Entry *items=alloc(db->count,sizeof(Entry));
    for (uint32_t i=1;i<db->count && db->rows[i].key.p[0]==USER;i++) {
        Row r=db->rows[i];
        Byte tag=r.key.p[1];
        if (&db->rows[i]==m) continue;
        require(tag=='A' || tag=='B' || tag=='E');
        Rows *set=tag=='E'?&t->errors:rows(t,tag);
        if (!set->n) set->v=items;
        *items++=(Entry){parse_key(r.key),r.value};
        set->n++;
        if (tag=='E') require(r.value.n==5 && r.value.p[4] && r.value.p[4]<=TOO_LARGE);
    }
    Rows *shadow=rows(t,other(c->bank));
    require(t->errors.n==c->failed);
    if (!c->map.copy) require(!shadow->n && !c->processed && !c->failed && !c->cursor && c->state!=COPYING);
    else if (c->state!=LIVE) require(c->processed==shadow->n+c->failed);
    if (c->state>=VERIFIED) require(!c->failed);
}
static void init_table(Table *t,const wchar_t *path,const wchar_t *spec) {
    Catalog *c=&t->cat;
    Store *db=&t->db;
    c->old=parse_spec(normalized(spec,SPEC_SIZE));
    c->bank='A'; c->high=highest(&c->old);
    Span contract=literal(format);
    head(db->header.b,contract);
    Row initial[2]={{tagged(SCHEMA,(Span){0}),contract},{meta_key(),manifest(c,0)}};
    db->count=2;
    db->tree=pack(initial,2);
    metadata(db->checkpoint.b,db,&db->tree,2,0);
    snapshot(db,path);
}
static void describe(Table *t) {
    Catalog *c=&t->cat;
    char token[65],schema[65];
    Byte digest[32];
    Span spec=active(c)->spec;
    hash(spec.p,spec.n,digest); hex(digest,32,schema);
    hex(t->db.checkpoint.b+END,32,token);
    uint32_t high=highest(active(c))>c->high?highest(active(c)):c->high;
    printf("{\"token\":\"%s\",\"revision\":%"PRIu64",\"schema\":\"%s\",\"state\":\"%s\","
           "\"rows\":%u,\"job\":\"%s\",\"cursor\":%u,\"processed\":%u,\"failed\":%u,"
           "\"stale\":%s,\"rollbackAllowed\":%s,\"retainUntil\":%"PRIu64",\"highId\":%u",
           token,t->db.rev,schema,states[c->state],rows(t,current(c))->n,c->job,c->cursor,c->processed,
           c->failed,c->state && c->expected!=t->db.rev?"true":"false",
           c->state==LIVE && c->expected==t->db.rev?"true":"false",c->until,high);
}
static void set_meta(Change *ops,uint32_t *n,Catalog *c) {
    ops[(*n)++]=(Change){{meta_key(),manifest(c,0)},0};
}
static void commit(Table *t,Change *ops,uint32_t n,const char *op) {
    Catalog *c=&t->cat;
    char id[115],token[65];
    hex(t->db.checkpoint.b+END,32,token);
    snprintf(id,sizeof(id),"migration/%s/%s/%u",c->job,op,c->cursor);
    if (c->state) c->expected=(uint32_t)t->db.rev+1;
    set_meta(ops,&n,c);
    ordered(ops,n);
    int again=0;
    apply(&t->db,literal(token),literal(id),ops,n,&again);
    require(!again);
    if (!c->state) c->job[0]=0;
}
static void check_job(Table *t,const wchar_t *job,int fresh) {
    if (!t->cat.state || cmp(utf8(job),literal(t->cat.job))) fail("E_JOB");
    if (fresh && t->cat.expected!=t->db.rev)
        fail(t->cat.state==LIVE?"E_WRITTEN_AFTER_SWITCH":"E_SOURCE_CHANGED");
}
static void expect_schema(Table *t,const wchar_t *path) {
    if (cmp(normalized(path,SPEC_SIZE),active(&t->cat)->spec)) fail("E_CLIENT_SCHEMA");
}

/* Sort only the column being checked. Cells compare by canonical value; no
   identifier normalization, decimal rounding or locale collation. */
typedef struct { uint32_t row; Span s; } UniqueKey;
static int order_unique(const void *left,const void *right) {
    const UniqueKey *a=left,*b=right;
    int d=cmp(a->s,b->s);
    return d?d:(a->row>b->row)-(a->row<b->row);
}
static void constraints(Rows set,const Schema *s) {
    Cell cells[FIELDS];
    int checked=0;
    for (uint32_t k=0;k<s->n;k++) {
        if (!s->col[k].unique) continue;
        checked=1;
        /* Sort a separate array, so numeric text addresses stay stable. */
        UniqueKey *keys=alloc(set.n,sizeof(*keys));
        Byte *digits=s->col[k].kind?alloc(set.n,24):NULL;
        for (uint32_t i=0;i<set.n;i++) {
            decode_row(s,set.v[i].value,cells);
            keys[i].row=set.v[i].id;
            keys[i].s=cells[k].s;
            if (digits) {
                memcpy(digits+24*i,cells[k].s.p,cells[k].s.n);
                keys[i].s.p=digits+24*i;
            }
        }
        qsort(keys,set.n,sizeof(*keys),order_unique);
        for (uint32_t i=1;i<set.n;i++) if (!cmp(keys[i-1].s,keys[i].s)) {
            fprintf(stderr,"{\"error\":\"E_UNIQUE\",\"field\":%u,\"row\":%u,\"other\":%u}\n",
                    s->col[k].id,keys[i].row,keys[i-1].row);
            exit(2);
        }
        free(digits); free(keys);
    }
    if (!checked) for (uint32_t i=0;i<set.n;i++) decode_row(s,set.v[i].value,cells);
}
static int write_rows(Table *t,wchar_t **argv) {
    expect_schema(t,argv[3]);
    Span id=utf8(argv[5]);
    if (id.n>MAX_KEY-4) fail("E_KEY");
    char receipt[MAX_KEY+1];
    snprintf(receipt,sizeof(receipt),"app/%.*s",(int)id.n,(const char *)id.p);
    Span data=normalized(argv[6],MAX_PAGES*PAGE);
    const Schema *s=active(&t->cat);
    Byte bank=current(&t->cat);
    Rows *set=rows(t,bank);
    uint32_t count=1;
    for (uint32_t j=0;j<data.n;j++) if (data.p[j]=='\n' && ++count>=MAX_RECORDS) fail("E_CAPACITY");
    Change *ops=alloc(count+1,sizeof(Change));
    Rows merged={alloc(set->n+count,sizeof(Entry)),0};
    uint32_t n=0,i=0,last=0;
    uint64_t total=0;
    while (data.p) {
        require(n<count);
        Span line=take(&data,'\n');
        uint32_t row=positive(take(&line,'\t'),0);
        if (row<=last) fail("E_ROW_ORDER");
        last=row;
        Span values[FIELDS];
        for (uint32_t k=0;k<s->n;k++) {
            values[k]=take(&line,'\t');
            if (!valid_text(values[k])) fail("E_TEXT");
        }
        if (line.p) fail("E_TSV");
        Issue issue={0};
        Span value=encode_row(s,values,&issue);
        if (!value.p) {
            fprintf(stderr,"{\"error\":\"E_CELL\",\"row\":%u,\"field\":%u,\"problem\":\"%s\"}\n",
                    row,issue.field,problems[issue.problem]);
            exit(2);
        }
        total+=value.n;
        if (total>(uint64_t)MAX_PAGES*PAGE) fail("E_CAPACITY");
        while (i<set->n && set->v[i].id<row) merged.v[merged.n++]=set->v[i++];
        if (i<set->n && set->v[i].id==row) i++;
        merged.v[merged.n++]=(Entry){row,value};
        ops[n++]=(Change){{row_key(bank,row),value},0};
    }
    while (i<set->n) merged.v[merged.n++]=set->v[i++];
    /* A retry's old values may conflict with newer rows. Let apply compare
       the original request fingerprint without re-applying today's constraints. */
    if (!find(&t->db.tree,t->db.rows,tagged(RECEIPT,literal(receipt)))) constraints(merged,s);
    int again=0;
    apply(&t->db,utf8(argv[4]),literal(receipt),ops,n,&again);
    if (!again) set->n=merged.n;
    return again;
}
static void dump_rows(Table *t,const wchar_t *path,int view) {
    const Schema *s=active(&t->cat);
    Rows *set=rows(t,current(&t->cat));
    HANDLE out=create_new(path);
    Cell cells[FIELDS];
    uint64_t at=0;
    if (view) {
        char header[16+12*FIELDS]="row";
        uint32_t size=3;
        for (uint32_t k=0;k<s->n;k++)
            size+=(uint32_t)snprintf(header+size,sizeof(header)-size,"\t%u",s->col[k].id);
        header[size++]='\n';
        write_at(out,at,(const Byte *)header,size,"fields");
        at+=size;
    }
    for (uint32_t i=0;i<set->n;i++) {
        char id[16];
        int len=snprintf(id,sizeof(id),"%u",set->v[i].id);
        decode_row(s,set->v[i].value,cells);
        write_at(out,at,(const Byte *)id,(uint32_t)len,"row-id"); at+=len;
        for (uint32_t k=0;k<s->n;k++) {
            write_at(out,at++,(const Byte *)"\t",1,"tab");
            Span value=cells[k].s;
            if (view && memchr(value.p,'"',value.n)) {
                Byte *quoted=alloc(2*value.n+2,1);
                uint32_t size=0;
                quoted[size++]='"';
                for (uint32_t j=0;j<value.n;j++) {
                    if (value.p[j]=='"') quoted[size++]='"';
                    quoted[size++]=value.p[j];
                }
                quoted[size++]='"';
                write_at(out,at,quoted,size,"cell"); at+=size;
                free(quoted);
            } else {
                write_at(out,at,value.p,value.n,"cell"); at+=value.n;
            }
        }
        write_at(out,at++,(const Byte *)"\n",1,"line");
    }
    publish(path);
}
static void plan_table(Table *t,wchar_t **argv,int begin) {
    Catalog *c=&t->cat;
    if (c->state) fail("E_PENDING");
    c->next=parse_spec(normalized(argv[3],SPEC_SIZE));
    if (!cmp(c->old.spec,c->next.spec)) fail("E_NO_CHANGE");
    if (!wcscmp(argv[4],L"archive")) c->archive=1;
    else if (wcscmp(argv[4],L"strict")) fail("E_POLICY");
    c->days=positive(utf8(argv[5]),0);
    if (c->days>36500) fail("E_RETENTION");
    c->map=match_fields(&c->old,&c->next,c->high,c->archive);
    memcpy(c->token,t->db.checkpoint.b+END,32);
    identify(c);
    Rows *old=rows(t,c->bank);
    if (begin) {
        if (cmp(utf8(argv[6]),literal(c->job))) fail("E_PLAN_CHANGED");
        c->state=old->n && c->map.copy?COPYING:READY;
        Change ops[2];
        commit(t,ops,0,"begin");
    }
}
static void describe_plan(Table *t) {
    Catalog *c=&t->cat;
    Rows *old=rows(t,c->bank);
    uint64_t upper=c->next.spec.n;
    if (c->map.copy) {
        for (uint32_t i=0;i<old->n;i++) upper+=(old->v[i].value.n<5?5:old->v[i].value.n)+c->map.growth;
    }
    printf(",\"copyRows\":%u,\"extraPayloadUpperBytes\":%"PRIu64",\"policy\":\"%s\","
           "\"retentionDays\":%u,\"added\":%u,\"removed\":%u,\"renamed\":%u,"
           "\"typeChanges\":%u,\"uniqueChanges\":%u,\"exclusive\":\"per-command\","
           "\"validation\":\"full-table\",\"recovery\":\"original-until-write\",\"dropIds\":[",
           c->map.copy?old->n:0,upper,c->archive?"archive":"strict",c->days,
           c->map.added,c->map.dropped,c->map.renamed,c->map.types,c->map.constraints);
    int first=1;
    for (uint32_t i=0;i<c->old.n;i++) if (slot(&c->next,c->old.col[i].id)<0) {
        printf("%s%u",first?"":",",c->old.col[i].id);
        first=0;
    }
    printf("],\"convertedIds\":[");
    first=1;
    for (uint32_t i=0;i<c->next.n;i++) {
        int src=c->map.source[i];
        if (src>=0 && c->old.col[src].kind!=c->next.col[i].kind) {
            printf("%s%u",first?"":",",c->next.col[i].id);
            first=0;
        }
    }
    printf("]");
}
static void copy_chunk(Table *t,uint32_t cursor,uint32_t limit) {
    Catalog *c=&t->cat;
    if (c->state!=COPYING) fail("E_PHASE");
    if (cursor!=c->cursor) fail("E_CURSOR");
    Rows *old=rows(t,c->bank);
    require(c->processed<old->n && (c->processed?old->v[c->processed-1].id==cursor:!cursor));
    if (limit>old->n-c->processed) limit=old->n-c->processed;
    Change *ops=alloc(limit+2,sizeof(Change));
    uint64_t total=0;
    for (uint32_t i=0;i<limit;i++) {
        Entry r=old->v[c->processed++];
        Issue issue={0};
        Span value=convert_row(&c->old,&c->next,&c->map,r.value,&issue);
        Byte bank=other(c->bank);
        if (!value.p) {
            Byte *reason=alloc(5,1);
            w32(reason,issue.field); reason[4]=(Byte)issue.problem;
            value=(Span){reason,5};
            bank='E'; c->failed++;
        }
        total+=value.n;
        if (total>(uint64_t)MAX_PAGES*PAGE) fail("E_CAPACITY");
        ops[i]=(Change){{row_key(bank,r.id),value},0};
        c->cursor=r.id;
    }
    if (c->processed==old->n) c->state=READY;
    commit(t,ops,limit,"step");
}
static void verify_table(Table *t) {
    Catalog *c=&t->cat;
    if (c->state!=READY) fail("E_PHASE");
    if (c->failed) fail("E_ROW_ERRORS");
    Rows *old=rows(t,c->bank),*next=c->map.copy?rows(t,other(c->bank)):old;
    if (c->map.copy) {
        require(c->processed==old->n && old->n==next->n);
        for (uint32_t i=0;i<old->n;i++) {
            Issue issue={0};
            Span expected=convert_row(&c->old,&c->next,&c->map,old->v[i].value,&issue);
            require(expected.p && old->v[i].id==next->v[i].id && !cmp(expected,next->v[i].value));
            free((void *)expected.p);
        }
    }
    constraints(*next,&c->next);
    c->state=VERIFIED;
    Change ops[2];
    commit(t,ops,0,"verify");
}
static void switch_table(Table *t) {
    Catalog *c=&t->cat;
    if (c->state!=VERIFIED) fail("E_PHASE");
    c->state=LIVE;
    c->until=clock_seconds()+(uint64_t)c->days*DAY_SECONDS;
    Change ops[2];
    commit(t,ops,0,"switch");
}

/* A terminal operation removes only the unused bank. The underlying store
   keeps its transaction receipts. A logical removal is not a secure erase. */
static void finish(Table *t,int aborting,int retire) {
    Catalog *c=&t->cat;
    if (aborting ? c->state==LIVE : c->state!=LIVE) fail("E_PHASE");
    if (retire && clock_seconds()<c->until) fail("E_RETAINED");
    Byte keep=retire?current(c):c->bank;
    Rows *discard=rows(t,other(keep));
    Change *ops=alloc(discard->n+t->errors.n+2,sizeof(Change));
    uint32_t n=0;
    for (uint32_t i=0;i<discard->n;i++)
        ops[n++]=(Change){.row.key=row_key(other(keep),discard->v[i].id),.remove=1};
    for (uint32_t i=0;i<t->errors.n;i++)
        ops[n++]=(Change){.row.key=row_key('E',t->errors.v[i].id),.remove=1};
    Catalog idle={.old=retire?c->next:c->old,.bank=keep,.high=c->high};
    if (!aborting && highest(&c->next)>idle.high) idle.high=highest(&c->next);
    memcpy(idle.job,c->job,sizeof(idle.job));
    *c=idle;
    commit(t,ops,n,aborting?"abort":retire?"retire":"rollback");
}
/* A lost final response can be resolved even after a later job has started. */
static void status_of(Table *t,const wchar_t *job) {
    Span id=utf8(job);
    if (id.n!=64 || strspn((const char *)id.p,"0123456789abcdef")!=64) fail("E_JOB");
    const char *const final[]={"abort","rollback","retire"};
    const char *action="unknown";
    uint64_t revision=0;
    if (t->cat.state && !cmp(id,literal(t->cat.job))) {
        action=states[t->cat.state];
        revision=t->cat.expected;
    } else for (uint32_t i=0;i<3;i++) {
        char key[112];
        snprintf(key,sizeof(key),"migration/%s/%s/0",(const char *)id.p,final[i]);
        Row *r=find(&t->db.tree,t->db.rows,tagged(RECEIPT,literal(key)));
        if (r) {
            action=final[i];
            revision=u64(r->value.p);
            break;
        }
    }
    describe(t);
    printf(",\"requestedJob\":\"%s\",\"outcome\":\"%s\",\"lastJobRevision\":%"PRIu64,
           (const char *)id.p,action,revision);
}
static void list_errors(const Table *t) {
    printf(",\"errors\":[");
    for (uint32_t i=0;i<t->errors.n;i++) {
        Entry entry=t->errors.v[i];
        printf("%s{\"row\":%u,\"field\":%u,\"problem\":\"%s\"}",i?",":"",
               entry.id,u32(entry.value.p),problems[entry.value.p[4]]);
    }
    printf("]");
}
static _Noreturn void usage(void) {
    fputs("omnis-migrate init DB schema.tsv | info DB\n"
          "omnis-migrate write DB schema.tsv token request-id rows.tsv\n"
          "omnis-migrate export|view DB schema.tsv new-rows.tsv\n"
          "omnis-migrate plan DB next.tsv strict|archive days\n"
          "omnis-migrate begin DB next.tsv strict|archive days job\n"
          "omnis-migrate step DB job cursor max-rows\n"
          "omnis-migrate status|errors|verify|switch|abort|rollback|retire DB job\n",stderr);
    exit(2);
}
int wmain(int argc,wchar_t **argv) {
    if (argc<3) usage();
    if (BCryptOpenAlgorithmProvider(&sha,BCRYPT_SHA256_ALGORITHM,NULL,0)<0) fail("E_HASH");
    Table t={0};
    const wchar_t *op=argv[1],*path=argv[2];
    int init=!wcscmp(op,L"init"),info=!wcscmp(op,L"info"),write_op=!wcscmp(op,L"write"),
        view=!wcscmp(op,L"view"),dump=!wcscmp(op,L"export")||view,plan=!wcscmp(op,L"plan"),begin=!wcscmp(op,L"begin"),
        step=!wcscmp(op,L"step"),verify=!wcscmp(op,L"verify"),activate=!wcscmp(op,L"switch"),
        aborting=!wcscmp(op,L"abort"),retire=!wcscmp(op,L"retire"),rollback=!wcscmp(op,L"rollback"),
        errors=!wcscmp(op,L"errors"),status=!wcscmp(op,L"status"),again=0;
    if (argc!=(info?3:write_op||begin?7:plan||step?6:dump?5:
              init||verify||activate||aborting||retire||rollback||errors||status?4:0)) usage();
    if (init) init_table(&t,path,argv[3]);
    else {
        open_table(&t,path);
        if (write_op) again=write_rows(&t,argv);
        else if (dump) { expect_schema(&t,argv[3]); dump_rows(&t,argv[4],view); }
        else if (plan || begin) plan_table(&t,argv,begin);
        else if (!info && !status) {
            check_job(&t,argv[3],!(aborting||retire||errors));
            if (step) copy_chunk(&t,positive(utf8(argv[4]),1),positive(utf8(argv[5]),0));
            else if (verify) verify_table(&t);
            else if (activate) switch_table(&t);
            else if (!errors) finish(&t,aborting,retire);
        }
        close_file(t.db.file);
    }
    if (status) status_of(&t,argv[3]);
    else describe(&t);
    if (write_op) printf(",\"replayed\":%s",again?"true":"false");
    if (plan || begin) describe_plan(&t);
    if (errors) list_errors(&t);
    puts("}");
    return 0;
}
