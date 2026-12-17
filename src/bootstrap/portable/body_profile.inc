/* Feature requirements come from facts about the final image, after linking.
   One representative per identical type shape or operation is sufficient.
   Keep file-local positions on the host. Only bounded scalars and vocabulary
   words cross the isolated VM boundary. Never pass constants or source text. */
typedef struct { int type,slot,pc; } BodySite;
typedef struct {
    OmBodyFact facts[OM_FACT_LIMIT];
    BodySite sites[OM_FACT_LIMIT];
    int count;
    OmBodyReasons result;
} BodyEvidence;
static BodyEvidence body_evidence;

static void body_add(BodyEvidence *e,OmBodyFact fact,BodySite site) {
    obc_expect(e->count<OM_FACT_LIMIT);
    e->facts[e->count]=fact;
    e->sites[e->count++]=site;
}
static void body_collect(BodyEvidence *e) {
    enum { FAMILIES=OBC_COUNT(family_words), SYMBOLS=OBC_COUNT(obc_primitives), OPS=OBC_COUNT(core_names) };
    _Static_assert(FAMILIES*FAMILIES+192+OPS+2*SYMBOLS<=OM_FACT_LIMIT,"body fact capacity");
    unsigned char types_seen[FAMILIES][FAMILIES]={0},width_seen[193]={0};
    unsigned char ops[OPS][SYMBOLS+1]={0};
    e->count=0;
    for(Type t=FIRST_COMPOUND;t<type_count;++t) {
        Family f=types[t].family;
        obc_expect((unsigned)f<FAMILIES);
        if(f==F_PLAIN) {
            int key=fixed_bits[t];
            obc_expect(key>=-64 && key!=0 && key<=128);
            if(width_seen[64+key]) continue;
            width_seen[64+key]=1;
            body_add(e,(OmBodyFact){1,key,"machine",""},(BodySite){t,0,0});
        } else {
            Type child=types[t].first;
            obc_expect(child>=0 && child<type_count);
            /* Options already have their own entries. The channel
               profile is selected by the storage at the leaf. */
            Family sub=types[channel_end(f)?channel_leaf(child):child].family;
            obc_expect((unsigned)sub<FAMILIES);
            if(types_seen[f][sub]) continue;
            types_seen[f][sub]=1;
            body_add(e,(OmBodyFact){1,0,family_words[f],family_words[sub]},(BodySite){t,0,0});
        }
    }
    for(int j=0;j<function_count;++j) {
        CoreFunction *fn=&core_functions[j];
        for(int p=0;p<fn->count;++p) {
            CoreInst *i=fn->code+p;
            CoreOp op=i->op;
            obc_expect((unsigned)op<OPS);
            int symbol=0;
            if(op==IR_UNARY || op==IR_BINARY) {
                obc_expect(i->primitive!=NULL);
                while(symbol<SYMBOLS && !equal(obc_primitives[symbol],i->primitive)) ++symbol;
                obc_expect(symbol<SYMBOLS);
                ++symbol;
            }
            if(ops[op][symbol]) continue;
            ops[op][symbol]=1;
            body_add(e,(OmBodyFact){0,0,core_names[op],symbol?obc_primitives[symbol-1]:""},
                     (BodySite){0,j+1,p+1});
        }
    }
}

/* An external checker could claim the right mask but point to a wrong row.
   Verify the first witness, including ties, against the actual host records.
   This never indexes the program using a position supplied by that checker. */
static void body_verify_sites(const BodyEvidence *e) {
    OmBodyReasons expected={0};
    int *first=expected.at;
    for(int k=0;k<e->count;++k) {
        BodySite s=e->sites[k];
        int level=0;
        if(s.type) {
            Type t=s.type;
            Family f=types[t].family;
            if(!first[OM_REQ_FIXED] && fixed(t)) first[OM_REQ_FIXED]=k+1;
            if(!first[OM_REQ_BITS] && bit_width(t)) first[OM_REQ_BITS]=k+1;
            if(!first[OM_REQ_TASKS] && f>=F_TASK && f<=F_FILE_CHUNK) first[OM_REQ_TASKS]=k+1;
            if(!first[OM_REQ_ARRAY] && f==F_ARRAY) first[OM_REQ_ARRAY]=k+1;
            if(f==F_FILE_CHUNK) level=7;
            else if(channel_end(f) && types[channel_leaf(types[t].first)].family==F_RECORD) level=6;
            else if(f>=F_CHANNEL_RX && f<=F_CHANNEL_ERROR) level=5;
            else if(f==F_FILE_RECEIVER) level=4;
            else if(file_family(f)) level=3;
            else if(f==F_ISSUE) level=1;
        } else {
            CoreInst *i=&core_functions[s.slot-1].code[s.pc-1];
            CoreOp op=i->op;
            if(!first[OM_REQ_REPLACE] && op==IR_LIST_REPLACE) first[OM_REQ_REPLACE]=k+1;
            if(!first[OM_REQ_READ] && ((op==IR_UNARY && i->b==EX_TEXT_LENGTH) ||
                (op==IR_BINARY && i->c==EX_TEXT_AT))) first[OM_REQ_READ]=k+1;
            if(!first[OM_REQ_BUILD] && op==IR_UNARY &&
               (i->b==EX_TEXT_JOIN || i->b==EX_TEXT_DECODE)) first[OM_REQ_BUILD]=k+1;
            level=op>=IR_FILE_OPEN?3:op>=IR_CLEANUP?2:op>=IR_SCOPE?1:0;
        }
        if(level>expected.scope) { expected.scope=level; first[OM_REQ_SCOPE]=k+1; }
    }
    obc_expect(e->result.scope==expected.scope);
    for(int k=0;k<OM_REQ_TOTAL;++k) obc_expect(e->result.at[k]==first[k]);
}
static ObcFeatures body_features(void) {
    BodyEvidence *e=&body_evidence;
    body_collect(e);
    obc_expect(om_body_requirements(e->facts,e->count,&e->result));
    body_verify_sites(e);
    const int *at=e->result.at;
    return (ObcFeatures){
        .machine=!!at[OM_REQ_FIXED]+2*!!at[OM_REQ_BITS],
        .tasks=!!at[OM_REQ_TASKS],.scope=e->result.scope,
        .replace=!!at[OM_REQ_REPLACE],.arrays=!!at[OM_REQ_ARRAY],
        .text=!!at[OM_REQ_READ]+2*!!at[OM_REQ_BUILD]};
}
