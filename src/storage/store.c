/* Windows x64 storage host. One command per process. No SQL dependency. */
#include "base.h"
#include "file.h"
#include "tree.h"
#include "journal.h"
#include "change.h"

static void describe(const Store *db) {
    char token[65],schema[65],id[33];
    hex(db->checkpoint.b+END,32,token);
    hex(db->header.b+32,32,schema);
    hex(db->header.b+16,16,id);
    printf("{\"store\":\"%s\",\"schema\":\"%s\",\"token\":\"%s\",\"revision\":%"PRIu64
           ",\"rows\":%u,\"pages\":%u,\"depth\":%u,\"changedPages\":%u,\"recovered\":%s,\"ignoredTail\":%s",
           id,schema,token,db->rev,(uint32_t)(db->count-1-db->rev),db->tree.count,
           db->tree.depth,db->changed,db->recovered?"true":"false",db->ignored?"true":"false");
}
static _Noreturn void usage(void) {
    fputs("omnis-store init DB schema-file [key value-file]\n"
          "omnis-store check DB | receipt DB transaction-id\n"
          "omnis-store put DB token transaction-id key file [key file ...]\n"
          "omnis-store delete DB token transaction-id key\n"
          "omnis-store batch DB token transaction-id batch-file\n"
          "omnis-store get DB key new-file | schema DB new-file | export DB new-file\n"
          "omnis-store backup DB new-file | restore snapshot new-DB\n",stderr);
    exit(2);
}
int wmain(int argc,wchar_t **argv) {
    if (argc<3) usage();
    if (BCryptOpenAlgorithmProvider(&sha,BCRYPT_SHA256_ALGORITHM,NULL,0)<0) fail("E_HASH");
    Store db={0};
    const wchar_t *op=argv[1],*path=argv[2];
    int init=!wcscmp(op,L"init"),check=!wcscmp(op,L"check"),get=!wcscmp(op,L"get"),
        schema=!wcscmp(op,L"schema"),receipt=!wcscmp(op,L"receipt"),batch_op=!wcscmp(op,L"batch"),
        put=!wcscmp(op,L"put"),del=!wcscmp(op,L"delete"),backup=!wcscmp(op,L"backup"),
        restore=!wcscmp(op,L"restore"),dump=!wcscmp(op,L"export");
    if (put) {
        if (argc<7 || !(argc%2)) usage();
    } else if (init) {
        if (argc!=4 && argc!=6) usage();
    } else if (argc!=(check?3:batch_op||del?6:get?5:receipt||schema||backup||restore||dump?4:0)) usage();
    if (init) {
        Span spec=read_file(argv[3],MAX_VALUE);
        if (!spec.n) fail("E_SCHEMA");
        head(db.header.b,spec);
        Row initial[2]={{tagged(SCHEMA,(Span){0}),spec}};
        db.count=1;
        if (argc==6) initial[db.count++]=(Row){tagged(USER,utf8(argv[4])),read_file(argv[5],MAX_VALUE)};
        db.tree=pack(initial,db.count);
        metadata(db.checkpoint.b,&db,&db.tree,db.count,0);
        snapshot(&db,path);
        describe(&db);
    } else {
        open_store(&db,path,restore);
        if (put || del || batch_op) {
            Change *ops;
            uint32_t n=1;
            if (batch_op) ops=batch(read_file(argv[5],MAX_PAGES*PAGE),&n);
            else {
                if (put) n=(uint32_t)(argc-5)/2;
                ops=alloc(n+1,sizeof(Change));
                uint64_t total=0;
                for (uint32_t i=0;i<n;++i) {
                    ops[i].row.key=tagged(USER,utf8(argv[5+2*i]));
                    ops[i].remove=del;
                    if (put) ops[i].row.value=read_file(argv[6+2*i],MAX_VALUE);
                    total+=ops[i].row.value.n;
                    if (total>(uint64_t)MAX_PAGES*PAGE) fail("E_CAPACITY");
                }
                ordered(ops,n);
            }
            int again=0;
            uint64_t version=apply(&db,utf8(argv[3]),utf8(argv[4]),ops,n,&again);
            close_file(db.file);
            describe(&db);
            printf(",\"transactionRevision\":%"PRIu64",\"replayed\":%s",version,again?"true":"false");
        } else if (receipt || get || schema) {
            Row *r=schema?db.rows:find(&db.tree,db.rows,tagged(receipt?RECEIPT:USER,utf8(argv[3])));
            if (r && !receipt) {
                HANDLE f=create_new(argv[get?4:3]);
                write_at(f,0,r->value.p,r->value.n,"value");
                publish(argv[get?4:3]);
            }
            close_file(db.file);
            describe(&db);
            printf(",\"found\":%s",r?"true":"false");
            if (r && receipt) printf(",\"transactionRevision\":%"PRIu64,u64(r->value.p));
            if (r && !receipt) printf(",\"bytes\":%u",r->value.n);
        } else {
            if (backup || restore) snapshot(&db,argv[3]);
            if (dump) export_all(&db,argv[3]);
            close_file(db.file);
            describe(&db);
        }
    }
    puts("}");
    return 0;
}
