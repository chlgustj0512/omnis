/* Semantic checks annotate Token. The original words used to generate the
   plan remain immutable, with byte spans relative to the first keyword. */
static Node *rejected_word;
static OmScan word_failure;
static int custom_generator;
static unsigned word_reads,word_reuses,word_restores;
static unsigned prepared_sites;
static OmCommandSink prepare_commands;
typedef struct WordEntry WordEntry;
struct WordEntry { const char *source; OmScan scan; WordEntry *next; };
static unsigned plan_hash(unsigned h,const void *data,size_t n) {
    const unsigned char *p=data;
    for(size_t i=0;i<n;++i) h=(h^p[i])*16777619u;
    return h;
}
/* Normally one table per parse. In a read edit only, the original survives
   until the derived candidate is checked in the same process. No plan,
   resolved name, absolute position, type or mutable Token crosses parses. */
static WordEntry **edit_words;
#ifdef OMNIS_READBACK
#include "readback.inc"
#endif
static OmScan *statement_scan(WordEntry **cache,const char *s,int bytes) {
    WordEntry **slot=&cache[plan_hash(2166136261u,s,(size_t)bytes)%MAX_NODES];
    for(WordEntry *p=*slot;p;p=p->next)
        if(bytes==p->scan.bytes && !memcmp(s,p->source,(size_t)bytes)) {
            ++word_reuses;
            return &p->scan;
        }
#ifdef OMNIS_READBACK
    WordEntry *entry=readback_take(s,bytes);
    if(entry) {
        ++word_reuses;
        entry->next=*slot; *slot=entry;
        return &entry->scan;
    }
    size_t before_scan=allocated;
    entry=om_alloc(sizeof(*entry));
#else
    WordEntry *entry=om_alloc(sizeof(*entry));
#endif
    ++word_reads;
    if(om_scan_planned(s,bytes,&entry->scan,om_alloc,prepare_commands)) {
        entry->source=s; entry->next=*slot; *slot=entry;
#ifdef OMNIS_READBACK
        readback_note(entry,before_scan);
#endif
    }
    return &entry->scan;
}

static void require_word(int ok) {
    if(!ok) om_fail("E_LEX_PROFILE","낱말 또는 선언 이름이 원문의 위치와 일치하지 않습니다.");
}
static size_t word_bytes(const OmWord *w) {
    size_t bytes=0;
    for(int i=0;i<w->count;++i) {
        unsigned cp=w->points[i];
        bytes+=cp<0x80?1u:cp<0x800?2u:cp<0x10000?3u:4u;
    }
    return bytes+1;
}
static size_t write_word(char *result,const OmWord *w) {
    size_t n=0;
    for(int i=0;i<w->count;++i) append_utf8(result,&n,w->points[i]);
    result[n]=0;
    return n+1;
}
static const char *word_text(const OmWord *w) {
    char *result=om_alloc(word_bytes(w));
    write_word(result,w);
    return result;
}
static void validate_spelling(const OmWord *w,const char *text,const char *actual) {
    const char *raw=text+w->begin;
    size_t bytes=(size_t)(w->end-w->begin);
    int quoted=w->kind==OM_WORD_QUOTED || w->kind==OM_WORD_STRING;
    if(quoted) {
        char delim=w->kind==OM_WORD_QUOTED?96:'"';
        require_word(bytes>=2 && *raw==delim && raw[bytes-1]==delim);
    }
    /* Check only escapes, numeric forms and normalized identifiers against
       their platform contracts. The ordinary path needs no second scan. */
    Allocation *base=allocations; size_t before=allocated;
    if((quoted && memchr(raw,'\\',bytes)) ||
       (w->kind==OM_WORD_NUMBER && strspn(actual,"0123456789")!=bytes)) {
        Parser check=lex(om_copy(raw,bytes),task_run->site.line,0);
        require_word(check.n==1 && check.t[0].kind==(TokenKind)w->kind &&
                     check.t[0].end==bytes && equal(actual,check.t[0].s));
    } else {
        if(quoted) {
            ++raw; bytes-=2;
            require_word(!memchr(raw,raw[-1],bytes));
        }
        if(w->kind==OM_WORD_NAME || w->kind==OM_WORD_QUOTED) {
            if(w->kind==OM_WORD_NAME) {
                require_word(name_start((unsigned char)*raw));
                for(size_t k=1;k<bytes;++k) require_word(name_part((unsigned char)raw[k]));
            }
            require_word(equal(identifier(om_copy(raw,bytes)),actual));
        } else {
            require_word(strlen(actual)==bytes && !memcmp(raw,actual,bytes));
            if(w->kind==OM_WORD_BITS)
                require_word(bytes>=2 && raw[0]=='0' && raw[1]=='b' && strspn(actual+2,"0123456789_")==bytes-2);
            if(w->kind==OM_WORD_PUNCT)
                require_word((bytes==1 && strchr("@.()[]:,+-*/%^=<>!",*raw)) ||
                             equal(actual,"::") || equal(actual,"!=") || equal(actual,">=") || equal(actual,"<="));
        }
    }
    release_since(base,before);
}
static void verify_custom_reader(const char *text,int bytes,int line,size_t offset,Parser p) {
    Allocation *base=allocations; size_t before=allocated;
    Parser check=lex(om_copy(text,(size_t)bytes),line,offset);
    require_word(p.n==check.n);
    for(int i=0;i<p.n;++i) {
        Token *a=p.t+i,*b=check.t+i;
        require_word(a->start==b->start && a->end==b->end && a->line==b->line &&
                     a->kind==b->kind && equal(a->s,b->s));
    }
    release_since(base,before);
}
static void parse_native_statement(Node *n,const char *s,int bytes,size_t offset,WordEntry **cache) {
    location(n);
    if(!bytes || !space(*s)) om_fail("E_PATH","번호 다음에는 공백이 필요합니다.");
    while(bytes && space(*s)) { ++s; --bytes; ++offset; }
    OmScan *scan=statement_scan(cache,s,bytes);
    if(*scan->error) {
        /* Replay for the established diagnostic, without ever accepting a
           refusal. Some declaration errors arise only in parse_fields. */
        if(!rejected_word) { rejected_word=n; word_failure=*scan; }
        parse_statement(n,om_copy(s-1,(size_t)bytes+1),offset-1);
        return;
    }
    n->scan=scan;
    /* A token and its decoded spelling have the same lifetime. Keep them
       in this occurrence, outside the cache of reusable relative words.
       copy_words bounds nonoverlapping spans and code points per span. */
    size_t table=((size_t)scan->count+1)*sizeof(Token),total=table;
    for(int i=0;i<scan->count;++i) total+=word_bytes(scan->words+i);
    Token *tokens=om_alloc(total);
    Parser p={.t=tokens,.n=scan->count};
    char *spelling=(char *)tokens+table;
    int cursor=0,line=1;
    static const TokenKind kinds[]={T_END,T_NAME,T_NUMBER,T_STRING,T_QUOTED,T_PUNCT,T_BITS};
    for(int i=0;i<p.n;++i) {
        const OmWord *w=scan->words+i;
        while(cursor<w->begin) {
            require_word(space(s[cursor]));
            if(s[cursor++]=='\n') ++line;
        }
        task_run->site.line=n->line+line-1;
        require_word(line==w->line && w->kind>=OM_WORD_NAME && w->kind<=OM_WORD_BITS);
        const char *v=spelling;
        spelling+=write_word(spelling,w);
        validate_spelling(w,s,v);
        p.t[i]=(Token){.kind=kinds[w->kind],.s=v,.line=task_run->site.line,.start=offset+w->begin,.end=offset+w->end};
        while(cursor<w->end) if(s[cursor++]=='\n') ++line;
    }
    while(cursor<bytes) { require_word(space(s[cursor])); if(s[cursor++]=='\n') ++line; }
    require_word(line==scan->last_line);
    p.t[p.n]=(Token){.kind=T_END,.s="",.line=n->line+line-1};
    if(custom_generator) verify_custom_reader(s,bytes,n->line,offset,p);
    const char *expected=syntax_word(&p);
    require_word(equal(expected,scan->kind) && p.t[p.pos-1].end==offset+scan->kind_end);
    n->kind=kind_of(scan->kind);
    n->kind_end=offset+scan->kind_end;
    n->fields=p;
    n->document_index=node_count;
    nodes[node_count++]=n;
}
static int has_declared_name(Kind k) {
    return k==K_FUNCTION || k==K_RECORD || k==K_FIELD || k==K_INPUT || k==K_CONST || k==K_VAR;
}
static void apply_declared_name(Node *n) {
    const OmWord *d=&n->scan->declared;
    if(!has_declared_name(n->kind)) { require_word(!d->count); return; }
    size_t offset=n->fields.t[0].start;
    require_word(d->count && n->name && offset+d->begin==n->name_site.start && offset+d->end==n->name_site.end);
    const char *name=word_text(d);
    require_word(equal(n->name,name));
    n->name=name;
}
