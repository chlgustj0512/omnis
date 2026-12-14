/* Closed table profile. UTF-8 TSV at the boundary, typed cells in the store.
   Labels never participate in the source -> destination binding. */
enum { FIELDS=64, SPEC_SIZE=16384, ROW_SIZE=1024*1024, TEXT=0, U8=1, I32=4, I64=8 };
enum { OK_CELL, BAD_DECIMAL, OUT_OF_RANGE, TOO_LARGE };
static const char *const problems[]={"ok","decimal","range","size"};
typedef struct {
    uint32_t id,kind;
    int unique;
    Span name,fill; /* NULL means absent. A supplied empty text is distinct. */
} Column;
typedef struct { Span spec; uint32_t n; Column col[FIELDS]; } Schema;
typedef struct { Span s; Byte decimal[24]; } Cell;
typedef struct { uint32_t field,problem; } Issue;

static Span literal(const char *s) { return (Span){(const Byte *)s,(uint32_t)strlen(s)}; }
static int same(Span a,const char *s) { return !cmp(a,literal(s)); }
static uint32_t positive(Span s,int allow_zero) {
    if (!s.n || (s.n>1 && s.p[0]=='0')) fail("E_NUMBER");
    uint64_t x=0;
    for (uint32_t i=0;i<s.n;i++) {
        if (s.p[i]<'0' || s.p[i]>'9') fail("E_NUMBER");
        x=x*10+s.p[i]-'0';
        if (x>UINT32_MAX) fail("E_NUMBER");
    }
    if (!allow_zero && !x) fail("E_NUMBER");
    return (uint32_t)x;
}
static int valid_text(Span s) {
    if (!s.n) return 1;
    return !memchr(s.p,0,s.n) && !memchr(s.p,'\n',s.n) && !memchr(s.p,'\r',s.n) &&
           !memchr(s.p,'\t',s.n) &&
           MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,(const char *)s.p,(int)s.n,NULL,0);
}
static Span normalized(const wchar_t *path,uint32_t limit) {
    Span input=read_file(path,limit);
    Byte *p=alloc(input.n,1);
    uint32_t n=0;
    for (uint32_t i=0;i<input.n;i++) {
        if (input.p[i]=='\r' && i+1<input.n && input.p[i+1]=='\n') continue;
        p[n++]=input.p[i];
    }
    if (n && p[n-1]=='\n') n--;
    free((void *)input.p);
    if (!n || p[n-1]=='\n') fail("E_TSV");
    return (Span){p,n};
}
/* A trailing delimiter leaves one empty field. NULL means fully consumed. */
static Span take(Span *s,Byte delim) {
    Span part=*s;
    if (!s->p) fail("E_TSV");
    const Byte *end=memchr(s->p,delim,s->n);
    if (!end) *s=(Span){0};
    else {
        part.n=(uint32_t)(end-s->p);
        s->n-=part.n+1;
        s->p=end+1;
    }
    return part;
}
/* Strict decimal -> unsigned representation, including -2^63.
   No strtol, floating point, wrapping or locale-dependent parsing. */
static uint32_t number(Span s,uint32_t kind,uint64_t *bits) {
    int neg=s.n && *s.p=='-';
    uint32_t first=(uint32_t)neg;
    if (s.n<=first || (s.p[first]=='0' && (neg || s.n!=1))) return BAD_DECIMAL;
    uint64_t limit=kind==U8?255:((uint64_t)1<<(8*kind-1))-1+(uint32_t)neg;
    if (neg && kind==U8) return OUT_OF_RANGE;
    uint64_t x=0;
    for (uint32_t i=first;i<s.n;i++) {
        if (s.p[i]<'0' || s.p[i]>'9') return BAD_DECIMAL;
        uint32_t digit=s.p[i]-'0';
        if (x>(limit-digit)/10) return OUT_OF_RANGE;
        x=x*10+digit;
    }
    *bits=neg?(uint64_t)0-x:x;
    return OK_CELL;
}
static Schema parse_spec(Span input) {
    if (!input.n || input.n>SPEC_SIZE) fail("E_SCHEMA");
    Schema schema={.spec=input};
    while (input.p) {
        if (schema.n==FIELDS) fail("E_FIELDS");
        Column *c=&schema.col[schema.n];
        Span line=take(&input,'\n');
        c->id=positive(take(&line,'\t'),0);
        Span kind=take(&line,'\t');
        if (kind.n && kind.p[kind.n-1]=='!') { c->unique=1; kind.n--; }
        if (same(kind,"text")) c->kind=TEXT;
        else if (same(kind,"i64")) c->kind=I64;
        else if (same(kind,"i32")) c->kind=I32;
        else if (same(kind,"u8")) c->kind=U8;
        else fail("E_TYPE");
        c->name=take(&line,'\t');
        if (!c->name.n || !valid_text(c->name)) fail("E_NAME");
        for (uint32_t k=0;k<schema.n;k++) {
            if (schema.col[k].id>=c->id) fail("E_FIELD_ORDER");
            if (!cmp(schema.col[k].name,c->name)) fail("E_NAME");
        }
        if (line.p) {
            uint64_t val;
            c->fill=line;
            if (!valid_text(line) || (c->kind && number(line,c->kind,&val))) fail("E_FILL");
        }
        ++schema.n;
    }
    return schema;
}
static uint32_t highest(const Schema *s) { return s->col[s->n-1].id; }
static int slot(const Schema *s,uint32_t field) {
    for (uint32_t i=0;i<s->n;i++) if (s->col[i].id==field) return (int)i;
    return -1;
}
static Span encode_row(const Schema *s,const Span *values,Issue *issue) {
    uint64_t bits[FIELDS]={0};
    uint32_t size=0;
    for (uint32_t i=0;i<s->n;i++) {
        Column c=s->col[i];
        uint32_t problem=c.kind?number(values[i],c.kind,&bits[i]):0;
        size+=c.kind?c.kind:4+values[i].n;
        if (problem || size>ROW_SIZE) {
            *issue=(Issue){c.id,problem?problem:TOO_LARGE};
            return (Span){0};
        }
    }
    Byte *row=alloc(size,1);
    uint32_t at=0;
    for (uint32_t i=0;i<s->n;i++) {
        uint32_t kind=s->col[i].kind;
        if (!kind) {
            w32(row+at,values[i].n); at+=4;
            memcpy(row+at,values[i].p,values[i].n); at+=values[i].n;
        } else {
            for (uint32_t j=0;j<kind;j++) row[at++]=(Byte)(bits[i]>>(8*j));
        }
    }
    return (Span){row,size};
}
static void decode_row(const Schema *s,Span row,Cell *out) {
    require(row.n<=ROW_SIZE);
    for (uint32_t i=0;i<s->n;i++) {
        uint32_t width=s->col[i].kind;
        if (!width) {
            require(row.n>=4);
            uint32_t n=u32(row.p);
            require(n<=row.n-4);
            out[i].s=(Span){row.p+4,n};
            require(valid_text(out[i].s));
            width=n+4;
        } else {
            require(row.n>=width);
            uint64_t x=width==1?row.p[0]:width==4?u32(row.p):u64(row.p);
            int neg=width>1 && (row.p[width-1]&128);
            if (neg) x=width==4?(uint32_t)(0-x):0-x;
            int n=snprintf((char *)out[i].decimal,sizeof(out[i].decimal),"%s%"PRIu64,neg?"-":"",x);
            require(n>0 && (size_t)n<sizeof(out[i].decimal));
            out[i].s=(Span){out[i].decimal,(uint32_t)n};
        }
        row.p+=width; row.n-=width;
    }
    require(!row.n);
}

typedef struct {
    int source[FIELDS],copy;
    uint32_t added,dropped,renamed,types,constraints,growth;
} Mapping;
static Mapping match_fields(const Schema *old,const Schema *next,uint32_t high,int archive) {
    Mapping m={0};
    for (uint32_t i=0;i<next->n;i++) {
        Column c=next->col[i];
        int k=m.source[i]=slot(old,c.id);
        if (k<0) {
            if (c.id<=high) fail("E_RETIRED_ID");
            if (!c.fill.p) fail("E_FILL_REQUIRED");
            m.added++;
            m.growth+=c.kind?c.kind:4+c.fill.n;
        } else {
            Column prev=old->col[k];
            if (cmp(prev.name,c.name)) m.renamed++;
            if (prev.unique!=c.unique) m.constraints++;
            if (prev.kind!=c.kind) {
                m.types++;
                /* Max decimal representation and length prefix, less old width. */
                uint32_t before=prev.kind?prev.kind:4,after=c.kind?c.kind:24;
                if (after>before) m.growth+=after-before;
            }
        }
    }
    m.dropped=old->n+m.added-next->n;
    if (m.dropped && !archive) fail("E_DROP_POLICY");
    m.copy=m.added || m.dropped || m.types;
    return m;
}
static Span convert_row(const Schema *old,const Schema *next,const Mapping *map,Span row,Issue *issue) {
    Cell cells[FIELDS];
    Span fields[FIELDS];
    decode_row(old,row,cells);
    for (uint32_t i=0;i<next->n;i++) {
        int k=map->source[i];
        fields[i]=k<0?next->col[i].fill:cells[k].s;
    }
    return encode_row(next,fields,issue);
}
