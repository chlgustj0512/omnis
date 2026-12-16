/* Index only validated receivers. A member's slot is local to that
   receiver, never a global ordinal or its local-variable storage slot. */
static RootIndex member_keys;
typedef struct { Node *decl; int slot; } MemberSlot;
#ifdef OM_GROW_DOCUMENT
static MemberSlot *members;
#else
static MemberSlot members[MAX_NODES];
#endif
static unsigned member_inputs,member_fields,member_candidates,member_pins,member_overlaps,member_unnamed;
static int indexed_members;
static void begin_member_check(void) {
    indexed_members=om_members_available();
    if(!indexed_members) return;
    memset(&member_keys,0,sizeof(member_keys));
#ifdef OM_GROW_DOCUMENT
    /* Total across all signatures, independent of any one signature's limit. */
    int total=0;
    for(Node *owner=roots;owner;owner=owner->next)
        for(Node *n=owner->child;n&&(n->kind==K_INPUT||n->kind==K_FIELD);n=n->next) ++total;
    members=om_alloc((size_t)total*sizeof(*members));
    member_keys.member_links=total>MAX_NODES?
        om_alloc((size_t)total*ROOT_KEYS*sizeof(int)):member_keys.next;
#endif
    int i=0;
    for(Node *owner=roots;owner;owner=owner->next) {
        int slot=0;
        for(Node *n=owner->child;n && (n->kind==K_INPUT || n->kind==K_FIELD);n=n->next) {
            members[i].decl=n; members[i].slot=slot++;
            unsigned key=root_bucket(n->name,owner->name);
            index_key(&member_keys,key,i*ROOT_KEYS);
            if(n->id) {
                unsigned pin=root_bucket(n->id,owner->name);
                if(pin!=key) index_key(&member_keys,pin,i*ROOT_KEYS+1);
            }
            ++i;
        }
    }
}
static int member_slot(Node *owner,const char *word,Reference *ref,int arity) {
    static const char *words[MAX_NODES],*ids[MAX_NODES];
    static int slots[MAX_NODES];
    static Node *decls[MAX_NODES];
    int count=0,input=owner->kind==K_FUNCTION;
    const char *key=ref->id?ref->id:word;
    if(key) {
        unsigned bucket=root_bucket(key,owner->name);
#ifdef OM_GROW_DOCUMENT
        int *links=member_keys.member_links;
#else
        int *links=member_keys.next;
#endif
        for(int k=member_keys.first[bucket];k;k=links[k-1]) {
            int i=(k-1)/ROOT_KEYS;
            Node *n=members[i].decl;
            if(n->parent!=owner) continue;
            words[count]=n->name; ids[count]=n->id;
            slots[count]=members[i].slot; decls[count++]=n;
        }
    } else {
        /* Anonymous arguments must see the entire signature. */
        for(Node *n=owner->child;count<arity;n=n->next) {
            words[count]=n->name; ids[count]=n->id;
            slots[count]=count; decls[count++]=n;
        }
        ++member_unnamed;
    }
    ++call_positions;
    if(input) ++member_inputs; else ++member_fields;
    member_candidates+=count; member_overlaps+=count>1; member_pins+=ref->id!=NULL;
    int hit=om_pick_member(words,ids,count,word,ref->id,input);
    /* The old slot contract takes the last exact match before duplicate
       parameter diagnostics. A bad checker must not remap a read. */
    for(int i=count-1;i>=0;--i) {
        int match=key?matches_reference(decls[i],word,ref->id):input && arity==1;
        if(match!=(hit==i)) om_fail("E_BIND_PROFILE","입력 또는 칸이 실제 선언과 일치하지 않습니다.");
        if(match) { ref->declaration=decls[i]; return slots[i]; }
    }
    return -1;
}
