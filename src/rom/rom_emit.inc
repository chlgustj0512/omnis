/* Single-build intern table. No byte of an address depends on host pointers. */
typedef struct RomWord {
    const char *text;
    CoreInst *origin;
    int length,bytes,address,references;
    struct RomWord *next,*chain;
} RomWord;
typedef struct StatePlan {
    RomWord *buckets[2048],*first,*last;
    int count,used,occurrences;
    unsigned long long plain;
} StatePlan;
void om_rom_positions(int,const int *,int,int *);

static int state_string(StatePlan *p,const char *s,CoreInst *origin) {
    uint32_t hash=2166136261u;
    for(const unsigned char *b=(const unsigned char *)s;*b;b++) hash=(hash^*b)*16777619u;
    RomWord **slot=&p->buckets[hash%2048];
    for(RomWord *r=*slot;r;r=r->chain) if(equal(s,r->text)) {
        if(origin) { r->references++; p->occurrences++; p->plain+=(unsigned)r->bytes; }
        else core_require(r->address!=0);
        return r->address;
    }
    if(!origin) om_fail("E_RV_TEXT_PLAN","등록되지 않은 글자 상수입니다.");
    size_t length=strlen(s),chars=8+((length+7)&~(size_t)7);
    if(chars>(size_t)(ROM_CAP-p->used)) {
        instruction_location(origin);
        om_fail("E_RV_TEXT_LIMIT","글자 저장에 %zu바이트가 필요합니다. 한도 %d바이트, 기존 %d바이트, 이 항목 %zu바이트입니다.",
                p->used+chars,ROM_CAP,p->used,chars);
    }
    RomWord *r=om_alloc(sizeof *r);
    r->text=s; r->length=(int)length; r->bytes=(int)chars; r->references=1; r->origin=origin;
    r->chain=*slot; *slot=r;
    if(p->last) p->last->next=r;
    else p->first=r;
    p->last=r; p->count++; p->used+=r->bytes; p->occurrences++; p->plain+=chars;
    return 0;
}
static void rom_plan(RvEmit *e) {
    StatePlan *p=e->states;
    if(!p) return;
    if(e->range_site) state_string(p,"E_RANGE",e->range_site);
    if(!p->count) return;
    e->data=om_alloc((size_t)p->used);
    e->data_size=(unsigned)p->used;
    int start=0;
    RomWord *item=p->first;
    while(item) {
        int lengths[128],locations[129],n=0;
        RomWord *head=item;
        for(;item&&n<128;item=item->next) lengths[n++]=item->length;
        om_rom_positions(start,lengths,n,locations);
        for(int k=0;k<n;k++,head=head->next) {
            if(locations[k]!=ROM_BASE+start||start+head->bytes>p->used)
                om_fail("E_RV_TEXT_PLAN","글자 저장 위치가 겹치거나 비었습니다.");
            head->address=locations[k];
            rv_put(e->data+start,(unsigned)head->length,8);
            memcpy(e->data+start+8,head->text,(size_t)head->length);
            start+=head->bytes;
        }
        if(start!=locations[n]) om_fail("E_RV_TEXT_PLAN","글자 저장 끝 위치가 다릅니다.");
    }
    core_require(start==p->used);
}
static void rom_file(RvEmit *e,unsigned prefix,unsigned size) {
    unsigned offset=prefix;
    if(e->data_size&&prefix) offset=(unsigned)rom_code_offset(e->data_size);
    e->file_size=offset+size+(prefix?0:e->data_size);
    e->file=om_alloc(e->file_size);
    e->code=e->file+offset;
    if(e->data_size) {
        memcpy(e->file+(prefix?ROM_META:size),e->data,e->data_size);
        if(prefix) {
            om_rom_header(e->file,(int)size,(int)e->data_size);
            if(!rom_header_valid(e->file,e->file_size))
                om_fail("E_RV_HEADER","글자 구간과 명령 구간이 배치 규칙과 다릅니다.");
        }
    } else if(prefix) rv_header(e->file,size);
}
static void rom_map(const RvEmit *e) {
    if(!e->data_size) return;
    const StatePlan *p=e->states;
    printf(",\"text\":{\"virtual\":%u,\"bytes\":%u,\"capacity\":%u,\"unique\":%d,"
           "\"references\":%d,\"unsharedBytes\":%llu,\"sha256\":\"%s\",\"items\":[",
           ROM_BASE,e->data_size,ROM_CAP,p->count,p->occurrences,p->plain,
           revision_hash((const char *)e->data,e->data_size));
    for(const RomWord *r=p->first;r;r=r->next) {
        CoreInst *i=r->origin;
        printf("%s{\"address\":%d,\"length\":%d,\"bytes\":%d,\"references\":%d,\"unit\":%d,",
               r==p->first?"":",",r->address,r->length,r->bytes,r->references,i->source->unit);
        print_origin_for(i->source,i->line,e->program.multiple);
        putchar('}');
    }
    fputs("]}",stdout);
}
static void state_init(RvEmit *e) {
    if(!e->data_size) return;
    unsigned code=e->code?(unsigned)e->fixups->total:0;
    rv_addi(e,0,0,ROM_MAGIC);
    rv_addi(e,0,0,(int)(code&2047)); rv_addi(e,0,0,(int)(code>>11));
    rv_addi(e,0,0,(int)(e->data_size&2047)); rv_addi(e,0,0,(int)(e->data_size>>11));
}
static void rom_text_length(RvEmit *e,int slot) {
    rv_get(e,T0,slot);
    rv_i(e,3,T0,3,T0,0);
    rv_set(e,slot,T0);
}
static void rom_text_at(RvEmit *e,int slot) {
    rv_get(e,T0,slot); rv_get(e,T1,slot+1);
    rv_i(e,3,T2,3,T0,0);
    rv_r(e,3,0,12,T1,T2); /* unsigned comparison also excludes negative positions */
    rv_i(e,19,12,4,12,1);
    rv_sd(e,12,e->layout->shadow+e->operands+slot);
    rv_addi(e,T2,0,0);
    RV_OVER(RV_DIFFERENT,12,0,rv_r(e,0,0,T0,T0,T1); rv_i(e,3,T2,4,T0,8));
    rv_set(e,slot,T2);
}
