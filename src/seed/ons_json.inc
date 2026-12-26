/* Canonical ONS JSON. Strings are UTF-8, metadata numbers are signed
   32-bit integers. Each parsed value retains its exact canonical bytes. */
#define ONS_LIMIT (8u*1024u*1024u)
/* A source call contributes one expression level and three JSON arrays
   (call, argument list, named argument pair). Leave room for node fields. */
#define ONS_JSON_DEPTH (3*128+16)
typedef struct { char *data; size_t length,capacity; } Buffer;
static void json_reserve(Buffer *b,size_t n) {
    if(n>ONS_LIMIT-b->length) om_fail("E_RESOURCE","저장 형식의 크기 한도를 넘었습니다.");
    size_t needed=b->length+n+1;
    if(needed>b->capacity) {
        size_t cap=b->capacity?b->capacity:64;
        while(cap<needed) cap*=2;
        char *next=om_alloc(cap);
        if(b->length) memcpy(next,b->data,b->length);
        b->data=next; b->capacity=cap;
    }
}
static __declspec(noinline) void append_bytes(Buffer *b,const char *s,size_t n) {
    json_reserve(b,n);
    memcpy(b->data+b->length,s,n); b->length+=n; b->data[b->length]=0;
}
static void append(Buffer *b,const char *s) { append_bytes(b,s,strlen(s)); }
static void json_string(Buffer *b,const char *s) {
    /* Growth leaves earlier buffers allocated until collection. Reserve
       the unescaped lower bound up front, even for a string with escapes.
       Every append still checks the actual encoded length. */
    json_reserve(b,strlen(s)+2);
    append(b,"\"");
    while(*s) {
        const char *start=s;
        while((unsigned char)*s>=32 && *s!='"' && *s!='\\') ++s;
        if(s!=start) append_bytes(b,start,(size_t)(s-start));
        if(!*s) break;
        switch(*s) {
            case '"': append(b,"\\\""); break;
            case '\\': append(b,"\\\\"); break;
            case '\b': append(b,"\\b"); break;
            case '\f': append(b,"\\f"); break;
            case '\n': append(b,"\\n"); break;
            case '\r': append(b,"\\r"); break;
            case '\t': append(b,"\\t"); break;
            default: {
                char escaped[7]; snprintf(escaped,sizeof(escaped),"\\u%04x",(unsigned)(unsigned char)*s);
                append(b,escaped);
            }
        }
        ++s;
    }
    append(b,"\"");
}
typedef struct Json Json;
struct Json {
    const char *start,*end,*key,*string;
    char kind;
    Json *child,*next;
    int count;
};
static _Noreturn void bad_package(const char *reason) { om_fail("E_PACKAGE","%s",reason); }
static void consume(const char **s,char c) {
    if(**s!=c) bad_package("정규 JSON 구분 기호를 확인하세요.");
    ++*s;
}
static char *json_read_string(const char **cursor) {
    const char *s=*cursor; consume(&s,'"'); Buffer b={0};
    while(*s!='"') {
        unsigned char c=(unsigned char)*s++;
        if(c<32) bad_package("문자열에 잘못된 제어 문자가 있습니다.");
        if(c!='\\') { append_bytes(&b,(const char *)&c,1); continue; }
        char e=*s++;
        switch(e) {
            case '"': case '\\': append_bytes(&b,&e,1); break;
            case 'b': append(&b,"\b"); break;
            case 'f': append(&b,"\f"); break;
            case 't': append(&b,"\t"); break;
            case 'r': append(&b,"\r"); break;
            case 'n': append(&b,"\n"); break;
            case 'u': {
                unsigned value=0;
                for(int i=0;i<4;++i) {
                    char d=*s++;
                    if(digit(d)) value=value*16+(unsigned)(d-'0');
                    else if(d>='a'&&d<='f') value=value*16+(unsigned)(d-'a'+10);
                    else bad_package("유니코드 이스케이프가 정규 형식과 다릅니다.");
                }
                if(value==0||value>=32||strchr("\b\f\t\r\n",(int)value))
                    bad_package("문자열이 씨앗 정규 표기와 다릅니다.");
                char byte=(char)value; append_bytes(&b,&byte,1); break;
            }
            default: bad_package("문자열 이스케이프를 확인하세요.");
        }
    }
    *cursor=s+1;
    return b.data?b.data:om_copy("",0);
}
static Json *read_json(const char **cursor,int depth) {
    if(depth>ONS_JSON_DEPTH) om_fail("E_RESOURCE","저장 자료의 중첩 한도를 넘었습니다.");
    om_tick();
    Json *v=om_alloc(sizeof(*v)); const char *s=*cursor;
    v->start=s; v->kind=*s;
    if(*s=='"' ) v->string=json_read_string(&s);
    else if(*s=='{'||*s=='[') {
        char close=*s++=='{'?'}':']'; Json **tail=&v->child;
        const char *previous=NULL;
        if(*s!=close) for(;;) {
            const char *key=NULL;
            if(close=='}') {
                key=json_read_string(&s);
                if(previous && strcmp(previous,key)>=0) bad_package("개체 키가 중복되거나 정렬되지 않았습니다.");
                previous=key; consume(&s,':');
            }
            Json *item=read_json(&s,depth+1); item->key=key; *tail=item; tail=&item->next; ++v->count;
            if(*s!=',') break;
            ++s;
        }
        consume(&s,close);
    } else if(!strncmp(s,"true",4)||!strncmp(s,"null",4)) s+=4;
    else if(!strncmp(s,"false",5)) s+=5;
    else {
        int negative=*s=='-'; if(negative) ++s;
        if(!digit(*s) || (*s=='0'&&(negative||digit(s[1])))) bad_package("메타 정수 표기가 잘못됐습니다.");
        uint64_t value=0;
        do {
            value=value*10+(unsigned)(*s++-'0');
            if(value>(uint64_t)INT32_MAX+(unsigned)negative) bad_package("메타 정수 범위를 넘었습니다.");
        } while(digit(*s));
        v->kind='i';
    }
    v->end=s; *cursor=s; return v;
}
static Json *property(Json *object,const char *key,char kind) {
    for(Json *v=object->child;v;v=v->next)
        if(v->key&&equal(v->key,key)&&v->kind==kind) return v;
    bad_package("필수 자리 또는 그 자료형이 잘못됐습니다.");
}
static const char *string_value(Json *v) {
    if(!v||v->kind!='"') bad_package("문자열 값이 필요합니다.");
    return v->string;
}
static char *json_copy(Json *v) { return om_copy(v->start,(size_t)(v->end-v->start)); }
static char *read_package_header(char *s,int *line) {
    if(strncmp(s,"@package ",9)) return s;
    const char *cursor=s+9;
    const char *id=validate_id(json_read_string(&cursor));
    const char *extensions="{}";
    if(*cursor==' ') {
        ++cursor; Json *ext=read_json(&cursor,1);
        if(ext->kind!='{') bad_package("확장 자료는 개체여야 합니다.");
        extensions=json_copy(ext);
    }
    if(*cursor=='\r') ++cursor;
    consume(&cursor,'\n');
    if(package_id && (!equal(id,package_id)||!equal(extensions,package_extensions)))
        bad_package("서로 다른 패키지 머리말이 섞였습니다.");
    package_id=id; package_extensions=extensions;
    ++*line; return (char *)cursor;
}
