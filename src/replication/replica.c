/* Windows x64 host for an explicitly provisioned set of Omnis replicas. */
#include "../storage/base.h"
#include <winsock2.h>
#include <ws2tcpip.h>
#include "../storage/file.h"
#include "../storage/tree.h"
#include "../storage/journal.h"
#include "consensus.h"
#include "disk.h"
#include "transport.h"

enum { LINE_SIZE=2*MAX_PACKET+256 };
static HANDLE available,consumed;
static char line[LINE_SIZE];
static int ended;

static void respond(const char *answer) {
    if (puts(answer)<0 || fflush(stdout)) exit(2);
}
static void status(void) {
    char out[400];
    snprintf(out,sizeof(out),"{\"ok\":true,\"node\":%u,\"members\":%u,\"role\":\"%s\",\"term\":%u,"
             "\"vote\":%u,\"leader\":%u,\"last\":%u,\"committed\":%u,\"knownThrough\":%u,"
             "\"pending\":%s,\"saves\":%"PRIu64"}",r.id,r.n,roles[r.role],r.term,r.vote,r.leader,
             r.last,r.commit,r.known,r.client.kind?"true":"false",db.rev);
    respond(out);
}
static int read_line(void) {
    uint32_t n=0;
    int c,invalid=0;
    while ((c=getchar())!=EOF && c!='\n') {
        if (!c || n>=LINE_SIZE-1) invalid=1;
        else line[n++]=(char)c;
    }
    if (c==EOF) return 0;
    if (n && line[n-1]=='\r') n--;
    line[invalid?0:n]=0;
    return 1;
}
static DWORD WINAPI input_thread(LPVOID ignored) {
    (void)ignored;
    for (;;) {
        ended=!read_line();
        if (!SetEvent(available) || ended) return 0;
        if (WaitForSingleObject(consumed,INFINITE)!=WAIT_OBJECT_0) return 1;
    }
}
static int command(void) {
    char *v[6]={0},*context=NULL;
    uint32_t n=0;
    for (char *s=strtok_s(line," \t",&context);s && n<6;s=strtok_s(NULL," \t",&context)) v[n++]=s;
    if (!n || n>5) goto bad;
    if (n==1 && !strcmp(v[0],"quit")) return 0;
    if (n==1 && !strcmp(v[0],"status")) { status(); return 1; }
#ifdef OMNIS_STORE_TESTING
    if (manual) {
        if (n==1 && !strcmp(v[0],"elect") && r.role!=LEADER) { campaign(); return 1; }
        if (n==1 && !strcmp(v[0],"pulse") && r.role==LEADER) { broadcast(); return 1; }
        if (n==1 && !strcmp(v[0],"expire") && r.role==LEADER) { tick(r.now+REQUEST_MS); return 1; }
        if (n==2 && !strcmp(v[0],"deliver")) {
            Byte packet[MAX_PACKET]; uint32_t size;
            if (!unhex(v[1],packet,sizeof(packet),&size)) goto bad;
            on_packet(packet,size,NULL);
            return 1;
        }
        if (n==1 && !strcmp(v[0],"log")) {
            printf("{\"log\":[");
            for (uint32_t i=1;i<=r.last;i++) {
                Byte bytes[MAX_ITEM],digest[32]; char name[65];
                hash(bytes,encode_item(bytes,&r.log[i]),digest); hex(digest,32,name);
                printf("%s[%u,\"%"PRIu64"\",\"%s\"]",i==1?"":",",r.log[i].term,r.log[i].id,name);
            }
            puts("]}");
            return 1;
        }
    }
#endif
    if (r.client.kind) { error_reply("E_PENDING"); return 1; }
    Item intent={0};
    if (n==2 && (!strcmp(v[0],"read") || !strcmp(v[0],"stale"))) {
        if (!valid_key(v[1],(uint32_t)strlen(v[1]))) goto bad;
        strcpy(intent.key,v[1]);
        if (!strcmp(v[0],"stale")) read_reply(latest(intent.key,r.commit),1);
        else request(GET,intent);
        return 1;
    }
    if (n==2 && !strcmp(v[0],"receipt")) {
        if (!integer(v[1],UINT64_MAX,&intent.id) || !intent.id) goto bad;
        request(LOOKUP,intent);
        return 1;
    }
    if (n==5 && !strcmp(v[0],"write")) {
        uint64_t prior;
        if (!integer(v[1],UINT64_MAX,&intent.id) || !intent.id || !valid_key(v[2],(uint32_t)strlen(v[2]))) goto bad;
        strcpy(intent.key,v[2]);
        if (!strcmp(v[3],"*")) intent.expected=ANY_INDEX;
        else if (integer(v[3],MAX_LOG,&prior)) intent.expected=(uint32_t)prior;
        else goto bad;
        if (strcmp(v[4],"-") && !unhex(v[4],intent.value,sizeof(intent.value),&intent.size)) goto bad;
        request(WRITE,intent);
        return 1;
    }
bad:
    error_reply("E_ARGUMENT");
    return 1;
}
static void serve(void) {
    bind_peer();
    available=CreateEventW(NULL,FALSE,FALSE,NULL);
    consumed=CreateEventW(NULL,FALSE,FALSE,NULL);
    if (!available || !consumed || !CreateThread(NULL,0,input_thread,NULL,0,NULL)) fail("E_THREAD");
    r.now=GetTickCount64(); deadline();
    status();
    for (;;) {
        tick(GetTickCount64());
        poll_peers();
        if (!r.client.kind && WaitForSingleObject(available,0)==WAIT_OBJECT_0) {
            if (ended || !command()) break;
            if (!SetEvent(consumed)) fail("E_THREAD");
        }
        Sleep(4);
    }
    closesocket(channel);
}
static _Noreturn void usage(void) {
    fputs("omnis-replica config new-file IPv4:port IPv4:port IPv4:port [IPv4:port IPv4:port]\n"
          "omnis-replica init new-db config node-number\n"
          "omnis-replica serve db config\n"
          "stdin: status | read key | stale key | receipt id | write id key index|* hex|- | quit\n",stderr);
    exit(2);
}
int wmain(int argc,wchar_t **argv) {
    WSADATA data;
    if (WSAStartup(MAKEWORD(2,2),&data)) fail("E_SOCKET");
    if (BCryptOpenAlgorithmProvider(&sha,BCRYPT_SHA256_ALGORITHM,NULL,0)<0 ||
        BCryptOpenAlgorithmProvider(&mac,BCRYPT_SHA256_ALGORITHM,NULL,BCRYPT_ALG_HANDLE_HMAC_FLAG)<0)
        fail("E_HASH");
    if (argc>=3 && !wcscmp(argv[1],L"config")) {
        provision(argv[2],(uint32_t)argc-3,argv+3);
        printf("{\"ok\":true,\"members\":%u}\n",r.n);
        return 0;
    }
    if (argc<4) usage();
    Span config=read_file(argv[3],CONFIG_SIZE);
    configuration(config);
    if (argc==5 && !wcscmp(argv[1],L"init")) {
        uint64_t id;
        if (!integer((const char *)utf8(argv[4]).p,r.n,&id) || !id) fail("E_NODE");
        storage(argv[2],config,(uint32_t)id);
        printf("{\"ok\":true,\"node\":%u}\n",(uint32_t)id);
        return 0;
    }
    if (argc!=4) usage();
#ifdef OMNIS_STORE_TESTING
    manual=!wcscmp(argv[1],L"manual");
    if (manual) {
        storage(argv[2],config,0);
        while (read_line() && command()) respond("{\"done\":true}");
        close_file(db.file);
        return 0;
    }
#endif
    if (wcscmp(argv[1],L"serve")) usage();
    storage(argv[2],config,0);
    serve();
    close_file(db.file);
    WSACleanup();
    return 0;
}
