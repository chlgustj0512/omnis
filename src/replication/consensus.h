/* Fixed-membership Raft. The event loop owns one node. There is no shared
   log or shared election state. A zero index denotes the empty prefix. */
enum { MAX_MEMBERS=5, MAX_LOG=8192, BARRIER_RESERVE=32, KEY_BYTES=63, VALUE_BYTES=900,
       MAX_ITEM=20+KEY_BYTES+VALUE_BYTES, MAX_PACKET=48+MAX_ITEM+32,
       ELECTION_MIN=800, HEARTBEAT=120, REQUEST_MS=3500 };
enum { FOLLOWER, CANDIDATE, LEADER };
enum { VOTE=1, VOTED, APPEND, ACK };
enum { NONE, GET, LOOKUP, WRITE };
#define ANY_INDEX UINT32_MAX

typedef struct {
    uint32_t term,expected;
    uint64_t id;                   /* zero is the election barrier */
    char key[KEY_BYTES+1];
    uint32_t size;
    Byte value[VALUE_BYTES];
} Item;
typedef struct {
    uint32_t type,from,to,term,index,prior,commit,yes;
    uint64_t round;
    Item item;                     /* term zero means no entry */
} Message;
typedef struct {
    uint32_t kind,proposed,confirmed;
    uint64_t round,deadline;
    Item item;
} Client;
typedef struct {
    uint32_t id,n,term,vote,last,commit;
    Item log[MAX_LOG+1];
    uint32_t role,leader,votes,match[MAX_MEMBERS+1],next[MAX_MEMBERS+1];
    uint32_t known;                /* best known committed index, a lower bound */
    uint64_t now,election,beat,serial;
    Client client;
} Node;
static Node r;
static const char *const roles[]={"follower","candidate","leader"};
static void persist(void);
static void transmit(const Message *msg);
static void respond(const char *answer);

static uint32_t bit(uint32_t node) { return 1u<<(node-1); }
static int quorum(uint32_t mask) {
    uint32_t n=0;
    for (;mask;mask&=mask-1) ++n;
    return n>r.n/2;
}
static int same_item(const Item *a,const Item *b) {
    return a->id==b->id && a->expected==b->expected && !strcmp(a->key,b->key) &&
           a->size==b->size && !memcmp(a->value,b->value,a->size);
}
/* The committed prefix IS the state machine. No second database to recover.
   Each successful key version and each request receipt is its log index. */
static uint32_t latest(const char *key,uint32_t end) {
    for (uint32_t i=end;i;i--) if (r.log[i].id && !strcmp(key,r.log[i].key)) return i;
    return 0;
}
static uint32_t receipt(uint64_t id,uint32_t end) {
    for (uint32_t i=end;i;i--) if (id==r.log[i].id) return i;
    return 0;
}
static void error_reply(const char *code) {
    char out[256];
    snprintf(out,sizeof(out),"{\"ok\":false,\"error\":\"%s\",\"term\":%u,\"leader\":%u,\"committed\":%u}",
             code,r.term,r.leader,r.commit);
    respond(out);
}
static void read_reply(uint32_t index,int stale) {
    char out[2*VALUE_BYTES+512],data[2*VALUE_BYTES+1],key[2*KEY_BYTES+1],expected[16]="*";
    Item *item=&r.log[index];
    hex(item->value,item->size,data);
    hex((const Byte *)item->key,strlen(item->key),key);
    if (item->expected!=ANY_INDEX) snprintf(expected,sizeof(expected),"%u",item->expected);
    snprintf(out,sizeof(out),"{\"ok\":true,\"strong\":%s,\"found\":%s,\"index\":%u,"
             "\"term\":%u,\"committed\":%u,\"knownThrough\":%u,\"lagAtLeast\":%u,"
             "\"request\":\"%"PRIu64"\",\"keyHex\":\"%s\",\"expected\":\"%s\",\"hex\":\"%s\"}",
             stale?"false":"true",index?"true":"false",index,r.term,r.commit,r.known,
             r.known-r.commit,item->id,key,expected,data);
    respond(out);
}
static void written(uint32_t index,int replayed) {
    char out[256];
    snprintf(out,sizeof(out),"{\"ok\":true,\"index\":%u,\"term\":%u,\"committed\":%u,"
             "\"request\":\"%"PRIu64"\",\"replayed\":%s}",index,r.term,r.commit,
             r.log[index].id,replayed?"true":"false");
    respond(out);
}
static void deadline(void) {
    uint32_t jitter;
    random_bytes((Byte *)&jitter,sizeof(jitter));
    r.election=r.now+ELECTION_MIN+jitter%ELECTION_MIN;
}
static void abandon(const char *code) {
    if (r.client.kind) {
        int uncertain=r.client.proposed!=0;
        r.client=(Client){0};
        error_reply(uncertain?"E_UNKNOWN":code);
    }
}
static void follow(uint32_t term,uint32_t leader) {
    int higher=term>r.term;
    if (higher) { r.term=term; r.vote=0; }
    if (r.role==LEADER) deadline();
    r.role=FOLLOWER; r.leader=leader; r.votes=0;
    if (higher) persist();
    abandon("E_NOT_LEADER");
}
static void send_append(uint32_t peer) {
    uint32_t next=r.next[peer];
    require(next && next<=r.last+1);
    Message m={.type=APPEND,.from=r.id,.to=peer,.term=r.term,.index=next-1,
               .prior=r.log[next-1].term,.commit=r.commit,.round=r.client.round};
    if (next<=r.last) m.item=r.log[next];
    transmit(&m);
}
static void broadcast(void) {
    for (uint32_t p=1;p<=r.n;p++) if (p!=r.id) send_append(p);
    r.beat=r.now+HEARTBEAT;
}
static void propose(Item item) {
    require(r.last<MAX_LOG);
    item.term=r.term;
    r.log[++r.last]=item;
    r.match[r.id]=r.last;
    persist();
    broadcast();
}
static void advance_client(void) {
    Client *c=&r.client;
    if (!c->kind || r.role!=LEADER) return;
    if (c->proposed) {
        if (r.commit<c->proposed) return;
        uint32_t done=c->proposed;
        *c=(Client){0};
        written(done,0);
        return;
    }
    /* Wait for a fresh majority and a committed current-term barrier. Drain
       even an earlier timed-out write before checking the next precondition. */
    if (!quorum(c->confirmed) || r.commit!=r.last || r.log[r.commit].term!=r.term) return;
    uint32_t kind=c->kind;
    Item intent=c->item;
    uint32_t prior=receipt(intent.id,r.commit);
    if (kind==WRITE && !prior) {
        if (intent.expected!=ANY_INDEX && intent.expected!=latest(intent.key,r.commit)) {
            *c=(Client){0}; error_reply("E_STALE"); return;
        }
        if (r.last>=MAX_LOG-BARRIER_RESERVE) { *c=(Client){0}; error_reply("E_LOG_FULL"); return; }
        c->proposed=r.last+1;
        propose(intent);
        return;
    }
    *c=(Client){0};
    if (kind==WRITE) {
        if (!same_item(&intent,&r.log[prior])) error_reply("E_REUSED_ID");
        else written(prior,1);
    } else read_reply(kind==GET?latest(intent.key,r.commit):prior,0);
}
static void request(uint32_t kind,Item intent) {
    require(!r.client.kind);
    if (r.role!=LEADER) { error_reply("E_NOT_LEADER"); return; }
    if (r.serial==UINT64_MAX) fail("E_ROUND_LIMIT");
    r.client=(Client){.kind=kind,.item=intent,.round=++r.serial,
                      .confirmed=bit(r.id),.deadline=r.now+REQUEST_MS};
    broadcast();
}
static void campaign(void) {
    if (r.term==UINT32_MAX) fail("E_TERM_LIMIT");
    ++r.term; r.vote=r.id; r.leader=0; r.role=CANDIDATE; r.votes=bit(r.id);
    deadline();
    persist();
    for (uint32_t p=1;p<=r.n;p++) if (p!=r.id) {
        Message m={.type=VOTE,.from=r.id,.to=p,.term=r.term,.index=r.last,.prior=r.log[r.last].term};
        transmit(&m);
    }
}
static void vote_reply(const Message *m) {
    if (r.role!=CANDIDATE || !m->yes) return;
    r.votes|=bit(m->from);
    if (!quorum(r.votes)) return;
    if (r.last==MAX_LOG) fail("E_LOG_FULL");
    r.role=LEADER; r.leader=r.id;
    for (uint32_t i=1;i<=r.n;i++) { r.match[i]=0; r.next[i]=r.last+1; }
    /* No client result until this barrier (or a later entry) commits. */
    propose((Item){0});
}
static void grant(const Message *m,Message *reply) {
    uint32_t end=r.log[r.last].term;
    if ((r.vote && r.vote!=m->from) || m->prior<end || (m->prior==end && m->index<r.last)) return;
    if (!r.vote) {
        r.vote=m->from;
        persist();
    }
    deadline();
    reply->yes=1;
}
static void append_from(const Message *m,Message *reply) {
    if (r.role!=FOLLOWER) follow(m->term,m->from);
    r.leader=m->from;
    deadline();
    if (m->commit>r.known) r.known=m->commit;
    if (m->index>r.last || r.log[m->index].term!=m->prior) {
        reply->index=m->index>r.last?r.last+1:m->index;
        return;
    }
    uint32_t match=m->index;
    int changed=0;
    if (m->item.term) {
        ++match;
        if (match<=r.last && r.log[match].term==m->item.term) {
            require(same_item(&m->item,&r.log[match]));
        } else {
            /* Truncate only on an actual conflict. An old heartbeat cannot
               remove a newer tail or commit any unmatched local suffix. */
            require(match>r.commit && match<=MAX_LOG);
            r.last=match;
            r.log[match]=m->item;
            changed=1;
        }
    }
    uint32_t safe=m->commit<match?m->commit:match;
    if (safe>r.commit) { r.commit=safe; changed=1; }
    if (changed) persist();
    reply->yes=1;
    reply->index=match;
}
static void acknowledge(const Message *m) {
    if (r.role!=LEADER) return;
    uint32_t peer=m->from;
    if (!m->yes) {
        /* Only back up the request that actually failed. Ignore late rejects. */
        if (m->prior+1!=r.next[peer] || !m->index || m->index<=r.match[peer] || m->index>=r.next[peer]) return;
        r.next[peer]=m->index;
        send_append(peer);
        return;
    }
    if (m->index>r.last) return;
    if (m->index>r.match[peer]) {
        r.match[peer]=m->index;
        r.next[peer]=m->index+1;
    }
    if (r.client.kind && m->round==r.client.round) r.client.confirmed|=bit(peer);
    uint32_t old=r.commit;
    for (uint32_t i=r.last;i>old && r.log[i].term==r.term;i--) {
        uint32_t count=0;
        for (uint32_t p=1;p<=r.n;p++) if (r.match[p]>=i) ++count;
        if (count>r.n/2) {
            r.commit=i;
            if (i>r.known) r.known=i;
            persist();
            break;
        }
    }
    if (r.commit!=old) broadcast();
    else if (r.next[peer]<=r.last && m->index==r.match[peer]) send_append(peer);
    advance_client();
}
static void receive(const Message *m) {
    if (m->term>r.term) follow(m->term,0);
    if (m->type==VOTED || m->type==ACK) {
        if (m->term!=r.term) return;
        if (m->type==VOTED) vote_reply(m);
        else acknowledge(m);
        return;
    }
    Message reply={.type=m->type==VOTE?VOTED:ACK,.from=r.id,.to=m->from,
                   .term=r.term,.prior=m->index,.round=m->round};
    if (m->term==r.term) {
        if (m->type==VOTE) grant(m,&reply);
        else append_from(m,&reply);
    }
    transmit(&reply);
}
static void tick(uint64_t now) {
    r.now=now;
    if (r.client.kind && r.now>=r.client.deadline) abandon("E_NO_QUORUM");
    if (r.role==LEADER) {
        if (r.now>=r.beat) broadcast();
    } else if (r.now>=r.election) campaign();
}
