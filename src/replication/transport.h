/* Fixed IPv4 endpoints. Provision once and deliver the secret file to
   members out of band. MACs authenticate group membership, not honesty.
   No client command is accepted from a network socket. */
enum { CONFIG_SIZE=74, WIRE=48, AUTH=32 };
static SOCKADDR_IN peers[MAX_MEMBERS+1];
static SOCKET channel=INVALID_SOCKET;
static BCRYPT_ALG_HANDLE mac;
static Byte secret[32];
#ifdef OMNIS_STORE_TESTING
static int manual;
#endif

static int integer(const char *s,uint64_t max,uint64_t *out) {
    if (!s || !*s || (*s=='0' && s[1])) return 0;
    uint64_t value=0;
    for (;*s;s++) {
        if (*s<'0'||*s>'9') return 0;
        uint32_t d=*s-'0';
        if (d>max || value>(max-d)/10) return 0;
        value=10*value+d;
    }
    *out=value;
    return 1;
}
static int unhex(const char *s,Byte *p,uint32_t limit,uint32_t *size) {
    if (!s) return 0;
    size_t n=strlen(s);
    if (n%2 || n>2*limit) return 0;
    for (size_t i=0;i<n;i++) {
        char c=s[i];
        if (c>='A'&&c<='F') c=(char)(c-'A'+'a');
        if (!((c>='0'&&c<='9')||(c>='a'&&c<='f'))) return 0;
        Byte part=(Byte)(c<='9'?c-'0':c-'a'+10);
        if (!(i%2)) p[i/2]=(Byte)(part<<4);
        else p[i/2]|=part;
    }
    *size=(uint32_t)(n/2);
    return 1;
}
static int identical(SOCKADDR_IN a,SOCKADDR_IN b) {
    return a.sin_family==AF_INET && a.sin_port==b.sin_port && a.sin_addr.s_addr==b.sin_addr.s_addr;
}
static void configuration(Span config) {
    const Byte *p=config.p;
    if (config.n!=CONFIG_SIZE || memcmp(p,"OMPEER01",8) || zeros(p+12,32)) fail("E_CONFIG");
    r.n=u32(p+8);
    if ((r.n!=3 && r.n!=5) || !zeros(p+44+6*r.n,6*(MAX_MEMBERS-r.n))) fail("E_MEMBERS");
    for (uint32_t i=1;i<=r.n;i++) {
        const Byte *v=p+44+6*(i-1);
        if (!v[0] || v[0]>=224 || !u16(v+4)) fail("E_ADDRESS");
        peers[i].sin_family=AF_INET;
        memcpy(&peers[i].sin_addr,v,4);
        peers[i].sin_port=htons((u_short)u16(v+4));
        for (uint32_t j=1;j<i;j++) if (identical(peers[i],peers[j])) fail("E_DUPLICATE_PEER");
    }
    if (BCryptHash(mac,(PUCHAR)p+12,32,(PUCHAR)p,config.n,secret,32)<0) fail("E_HASH");
}
static void provision(const wchar_t *path,uint32_t count,wchar_t **names) {
    Byte p[CONFIG_SIZE]="OMPEER01";
    if (count!=3 && count!=5) fail("E_MEMBERS");
    w32(p+8,count); random_bytes(p+12,32);
    for (uint32_t i=0;i<count;i++) {
        Span address=utf8(names[i]);
        char text[256]={0}; memcpy(text,address.p,address.n);
        char *port=strchr(text,':');
        if (!port) fail("E_ADDRESS");
        *port++=0;
        uint64_t n;
        IN_ADDR ip;
        if (InetPtonA(AF_INET,text,&ip)!=1 || !integer(port,65535,&n)) fail("E_ADDRESS");
        memcpy(p+44+6*i,&ip,4);
        w16(p+48+6*i,(uint32_t)n);
    }
    configuration((Span){p,sizeof(p)});
    HANDLE file=create_new(path);
    write_at(file,0,p,sizeof(p),"cluster");
    publish(path);
}
static void bind_peer(void) {
    channel=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
    BOOL exclusive=TRUE;
    u_long nonblocking=1;
    if (channel==INVALID_SOCKET ||
        setsockopt(channel,SOL_SOCKET,SO_EXCLUSIVEADDRUSE,(const char *)&exclusive,sizeof(exclusive)) ||
        bind(channel,(SOCKADDR *)&peers[r.id],sizeof(SOCKADDR_IN)) ||
        ioctlsocket(channel,FIONBIO,&nonblocking)) fail("E_BIND");
}
static void sign_bytes(const Byte *p,uint32_t n,Byte tag[AUTH]) {
    if (BCryptHash(mac,secret,32,(PUCHAR)p,n,tag,AUTH)<0) fail("E_HASH");
}
static void transmit(const Message *m) {
    Byte bytes[MAX_PACKET]="OMMSG001";
    w32(bytes+8,m->type); w32(bytes+12,m->from); w32(bytes+16,m->to); w32(bytes+20,m->term);
    w32(bytes+24,m->index); w32(bytes+28,m->prior); w32(bytes+32,m->commit); w32(bytes+36,m->yes);
    w64(bytes+40,m->round);
    uint32_t n=WIRE;
    if (m->item.term) n+=encode_item(bytes+n,&m->item);
    sign_bytes(bytes,n,bytes+n);
    n+=AUTH;
#ifdef OMNIS_STORE_TESTING
    if (manual) {
        char wire[2*MAX_PACKET+1];
        hex(bytes,n,wire);
        printf("{\"to\":%u,\"type\":%u,\"index\":%u,\"packet\":\"%s\"}\n",m->to,m->type,m->index,wire);
        return;
    }
#endif
    /* Loss is handled by the next heartbeat or election. No send result is a vote. */
    (void)sendto(channel,(const char *)bytes,(int)n,0,(SOCKADDR *)&peers[m->to],sizeof(SOCKADDR_IN));
}
static void on_packet(const Byte *p,uint32_t len,const SOCKADDR_IN *source) {
    if (len<WIRE+AUTH || len>MAX_PACKET || memcmp(p,"OMMSG001",8)) return;
    uint32_t n=len-AUTH;
    Message m={.type=u32(p+8),.from=u32(p+12),.to=u32(p+16),.term=u32(p+20),
               .index=u32(p+24),.prior=u32(p+28),.commit=u32(p+32),.yes=u32(p+36),.round=u64(p+40)};
    if (!m.from || m.from>r.n || m.from==r.id || m.to!=r.id || !m.term ||
        (source && !identical(*source,peers[m.from]))) return;
    Byte tag[AUTH];
    sign_bytes(p,n,tag);
    uint32_t diff=0;
    for (uint32_t i=0;i<AUTH;i++) diff|=tag[i]^p[n+i];
    if (diff || m.type<VOTE || m.type>ACK || m.index>MAX_LOG || m.commit>MAX_LOG || m.yes>1) return;
    if (m.type==APPEND && n>WIRE) {
        uint32_t used=decode_item(p+WIRE,n-WIRE,&m.item);
        if (!used || used!=n-WIRE || m.item.term>m.term || m.index==MAX_LOG) return;
    } else if (n!=WIRE) return;
    receive(&m);
}
static void poll_peers(void) {
    for (uint32_t i=0;i<32;i++) {
        Byte bytes[MAX_PACKET];
        SOCKADDR_IN src={0};
        int addrlen=sizeof(src);
        int n=recvfrom(channel,(char *)bytes,sizeof(bytes),0,(SOCKADDR *)&src,&addrlen);
        if (n==SOCKET_ERROR) {
            int code=WSAGetLastError();
            if (code==WSAEWOULDBLOCK) break;
            if (code==WSAECONNRESET || code==WSAEMSGSIZE) continue;
            fail("E_SOCKET");
        }
        on_packet(bytes,(uint32_t)n,&src);
    }
}
