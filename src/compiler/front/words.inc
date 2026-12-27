/* Windows adapters: UTF-8 file paths and identifier NFC. Replaced when the
   independent Omnis platform layer is available. String values stay unchanged. */
static wchar_t *wide(const char *s) {
    int n=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,-1,NULL,0);
    if(!n) om_fail("E_UTF8","올바른 UTF-8 텍스트가 아닙니다.");
    wchar_t *w=om_alloc((size_t)n*sizeof(wchar_t));
    MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,-1,w,n); return w;
}
static char *utf8(const wchar_t *w) {
    int n=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,w,-1,NULL,0,NULL,NULL);
    if(!n) om_fail("E_UTF8","올바른 유니코드 텍스트가 아닙니다.");
    char *s=om_alloc((size_t)n);
    WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,w,-1,s,n,NULL,NULL); return s;
}
static char *identifier(const char *s) {
    if(!*s) om_fail("E_NAME","빈 이름은 사용할 수 없습니다.");
    wchar_t *w=wide(s);
    int n=NormalizeString(NormalizationC,w,-1,NULL,0);
    if(n<=0) om_fail("E_UTF8","이름을 정규화할 수 없습니다.");
    wchar_t *normalized=om_alloc(((size_t)n+1)*sizeof(wchar_t));
    if(NormalizeString(NormalizationC,w,-1,normalized,n)<=0)
        om_fail("E_UTF8","이름을 정규화할 수 없습니다.");
    return utf8(normalized);
}
typedef struct { const char *en,*ko; } Alias;
static const Alias aliases[]={
    {"function","함수"},{"input","입력"},{"output","출력"},{"return","반환"},
    {"task","작업"},{"task_reason","작업사유"},{"start_error","시작실패"},{"stop_reason","중단사유"},
    {"start","시작"},{"wait","기다림"},{"cancel","취소요청"},{"cancelled","취소됨"},
    {"execution_failed","실행실패"},{"stopped","작업중단"},
    {"const","상수"},{"var","변수"},{"set","바꾸기"},{"if","조건"},
    {"then","참일때"},{"else","거짓일때"},{"call","호출"},
    {"name","이름"},{"type","종류"},{"value","값"},{"target","대상"},
    {"integer","정수"},{"rational","분수"},{"text","글자"},{"boolean","판정"},
    {"signed","부호정수"},{"unsigned","무부호정수"},{"checked","담기"},{"widen","넓히기"},
    {"wrap","순환"},{"saturate","포화"},
    {"bits","비트열"},{"bit_and","논리곱"},{"bit_or","논리합"},{"bit_xor","배타합"},
    {"bit_not","반전"},{"shift_left","왼쪽이동"},{"shift_right","오른쪽이동"},
    {"concat","이어붙이기"},{"slice","잘라내기"},{"reinterpret","재해석"},
    {"wrap_add","순환더하기"},{"wrap_sub","순환빼기"},{"wrap_mul","순환곱하기"},
    {"saturate_add","포화더하기"},{"saturate_sub","포화빼기"},{"saturate_mul","포화곱하기"},
    {"true","참"},{"false","거짓"},{"and","그리고"},{"or","또는"},{"not","아님"},
    {"option","선택"},{"observation","관측"},{"result","결과"},
    {"some","있음"},{"none","없음"},{"confirmed","확인"},{"unknown_value","미확인"},
    {"ok","성공"},{"err","실패"},{"match","대조"},{"case","경우"},{"pattern","패턴"},{"propagate","전파"},
    {"logic","논리"},{"unknown_value","모름"},{"unknown","모름일때"},{"structural_equal","구조같음"},
    {"list","목록"},{"of","만들기"},{"at","조회"},{"length","길이"},{"append","추가"},
    {"array","배열"},
    {"loop","반복"},{"mode","방식"},{"each","각각"},{"times","정해진횟수"},{"while","동안"},{"forever","계속"},
    {"items","모음"},{"count","횟수"},{"test","조건값"},{"break","중단"},{"continue","건너뜀"},
    {"record","묶음"},{"field","칸"},{"copy","복사"},
    {"module","모듈"},{"visibility","범위"},{"public","공개"},{"package","패키지"}
};
/* These words are syntax only in their built-in namespace or member position. An identically
   spelled variable, field or free function keeps its original spelling. */
static const Alias contextual_words[]={
    {"get","고정조회"},{"to_list","목록으로"},{"from_list","목록에서"},
    {"replace","교체"},{"join","합치기"},{"from_utf8","바이트에서"},{"from_number","수에서"},{"exact_decimal","정확소수"},{"find_any","하나찾기"},{"take_until","구분전까지"},
    {"channel","연결"},{"send_end","송신끝"},{"receive_end","수신끝"},{"open","열기"},
    {"direct","직접열기"},{"sender","보낼곳"},{"arm","받을준비"},{"send","보내기"},
    {"receive","받기"},{"close","닫기"},{"recover","회수"},
    {"file","파일"},{"source","읽기권한"},{"reader","읽기표"},{"error","오류"},{"receiver","인수권"},
    {"receive_here","여기서받기"},{"move_read","읽기넘기기"},
    {"open_read","읽기열기"},{"byte_at","바이트읽기"},{"byte_length","바이트길이"},{"error_code","오류코드"},{"os_code","운영체제코드"},{"cleanup","정리등록"},{"is_cleanup","정리문제인가"},{"scope","구역"},{"issues","문제목록"},{"issue","작업문제"},
    {"chunk","바이트조각"},{"read_chunk","조각읽기"},{"chunk_length","조각길이"},{"chunk_at","조각바이트"},
    {"reason","사유"},{"issue_id","문제번호"},{"child_failed","하위실패"}
};
static const Alias *contextual_alias(const char *s) {
    for(size_t k=0;k<sizeof(contextual_words)/sizeof(*contextual_words);++k)
        if(equal(s,contextual_words[k].en)||equal(s,contextual_words[k].ko)) return &contextual_words[k];
    return NULL;
}
static const char *canonical(const char *s) {
    for(size_t i=0;i<sizeof(aliases)/sizeof(*aliases);++i)
        if(equal(s,aliases[i].en)||equal(s,aliases[i].ko)) return aliases[i].en;
    return s;
}
static const char *member_name(const char *s) {
    const Alias *member=contextual_alias(s);
    return member?member->en:canonical(s);
}
typedef enum { T_END,T_NAME,T_NUMBER,T_STRING,T_QUOTED,T_PUNCT,T_BITS } TokenKind;
typedef struct {
    TokenKind kind; unsigned char word_size,logic_unknown,primary_label,implicit;
    const char *s; int line; unsigned char inferable; size_t start,end;
} Token;
typedef struct {
    Token *t; int n,pos;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    struct InlineTypes *inline_types;
#endif
} Parser;
static void append_utf8(char *buf,size_t *n,unsigned cp) {
    if(!cp || cp>0x10ffff || (cp>=0xd800 && cp<=0xdfff)) om_fail("E_STRING","잘못된 유니코드 이스케이프입니다.");
    if(cp<0x80) buf[(*n)++]=(char)cp;
    else if(cp<0x800) { buf[(*n)++]=(char)(0xc0|(cp>>6)); buf[(*n)++]=(char)(0x80|(cp&63)); }
    else if(cp<0x10000) { buf[(*n)++]=(char)(0xe0|(cp>>12)); buf[(*n)++]=(char)(0x80|((cp>>6)&63)); buf[(*n)++]=(char)(0x80|(cp&63)); }
    else { buf[(*n)++]=(char)(0xf0|(cp>>18)); buf[(*n)++]=(char)(0x80|((cp>>12)&63)); buf[(*n)++]=(char)(0x80|((cp>>6)&63)); buf[(*n)++]=(char)(0x80|(cp&63)); }
}
static Parser lex(const char *s,int line,size_t offset) {
    const char *origin=s;
    /* Most statements fit here. Their permanent array needs one slot per
       token, independent of the UTF-8 width of the spelling. */
    Token small[48],*tokens=small; int n=0;
    size_t capacity=sizeof(small)/sizeof(*small);
    while(*s) {
        if(space(*s)) { if(*s=='\n') ++line; ++s; continue; }
        current_line=line;
        if((size_t)n>=capacity-1) {
            if(tokens!=small) om_fail("E_RESOURCE","한 문장의 토큰 수 한도를 넘었습니다.");
            capacity=(size_t)n+strlen(s)+1;
            if(capacity>MAX_TOKENS) capacity=MAX_TOKENS;
            tokens=om_alloc(capacity*sizeof(Token));
            memcpy(tokens,small,(size_t)n*sizeof(Token));
        }
        Token t={.kind=T_PUNCT,.line=line}; const char *begin=s;
        if(name_start((unsigned char)*s)) {
            ++s; while(name_part((unsigned char)*s)) ++s;
            t.kind=T_NAME; t.s=identifier(om_copy(begin,(size_t)(s-begin)));
        } else if(s[0]=='0'&&s[1]=='b') {
            s+=2;
            while(digit(*s)||*s=='_') ++s;
            t.kind=T_BITS; t.s=om_copy(begin,(size_t)(s-begin));
        } else if(digit(*s)) {
            while(digit(*s)) ++s;
            if(*s=='.') { ++s; if(!digit(*s)) om_fail("E_NUMBER","소수점 뒤에 숫자가 필요합니다."); while(digit(*s)) ++s; }
            if(*s=='e'||*s=='E') { ++s; if(*s=='+'||*s=='-') ++s; if(!digit(*s)) om_fail("E_NUMBER","지수에 정수가 필요합니다."); while(digit(*s)) ++s; }
            t.kind=T_NUMBER; t.s=om_copy(begin,(size_t)(s-begin));
        } else if(*s=='"'||*s=='`') {
            char quote=*s++; size_t len=0;
            const char *stop=s;
            while(*stop&&*stop!=quote) {
                if(*stop=='\\'&&stop[1]) ++stop;
                ++stop;
            }
            /* Decoding an escape never increases its UTF-8 byte count. */
            char *buf=om_alloc((size_t)(stop-s)+1);
            while(*s && *s!=quote) {
                if(*s=='\\') {
                    ++s; char c=*s++;
                    if(c=='n') buf[len++]='\n';
                    else if(c=='r') buf[len++]='\r';
                    else if(c=='t') buf[len++]='\t';
                    else if(c=='\\'||c=='"'||c=='`') buf[len++]=c;
                    else if(c=='u') {
                        unsigned cp=0;
                        for(int j=0;j<4;++j) {
                            unsigned char h=(unsigned char)*s;
                            if(!isxdigit(h)) om_fail("E_STRING","\\u 뒤에 16진수 네 자리가 필요합니다.");
                            cp=cp*16+(digit((char)h)?h-'0':(unsigned)(tolower(h)-'a'+10)); ++s;
                        }
                        append_utf8(buf,&len,cp);
                    } else om_fail("E_STRING","지원하지 않는 문자열 이스케이프입니다.");
                } else { if(*s=='\n') ++line; buf[len++]=*s++; }
            }
            if(*s!=quote) om_fail("E_STRING","인용이 닫히지 않았습니다.");
            ++s; t.kind=quote=='"'?T_STRING:T_QUOTED; t.s=quote=='`'?identifier(buf):buf;
        } else {
            if(!strchr("@.()[]:,+-*/%^=<>!",*s)) om_fail("E_SYNTAX","지원하지 않는 기호입니다: %c",*s);
            ++s;
            if((*begin=='<'||*begin=='>'||*begin=='!') && *s=='=') ++s;
            if(*begin==':' && *s==':') ++s;
            if(*begin=='=' && *s=='=') om_fail("E_SYNTAX","같음 비교는 = 하나를 씁니다.");
            t.s=om_copy(begin,(size_t)(s-begin));
        }
        t.start=offset+(size_t)(begin-origin); t.end=offset+(size_t)(s-origin);
        tokens[n++]=t;
    }
    tokens[n]=(Token){.kind=T_END,.s="",.line=line};
    if(tokens==small) {
        size_t bytes=((size_t)n+1)*sizeof(Token);
        tokens=om_alloc(bytes); memcpy(tokens,small,bytes);
    }
    Parser p={.t=tokens,.n=n}; return p;
}
static Token *peek(Parser *p) { return &p->t[p->pos]; }
static int take(Parser *p,const char *s) {
    if(p->pos<p->n && peek(p)->kind==T_PUNCT && equal(peek(p)->s,s)) { current_line=peek(p)->line; ++p->pos; return 1; }
    return 0;
}
static void expect(Parser *p,const char *s) { if(!take(p,s)) om_fail("E_SYNTAX","'%s'가 필요합니다.",s); }
static const char *read_word(Parser *p,int member_context) {
    if(p->pos>=p->n || peek(p)->kind!=T_NAME) om_fail("E_SYNTAX","키워드가 필요합니다.");
    const char *s=member_context?member_name(peek(p)->s):canonical(peek(p)->s); ++p->pos;
    if(p->pos+2<p->n && p->t[p->pos].kind==T_PUNCT && equal(p->t[p->pos].s,"(") &&
       p->t[p->pos+1].kind==T_NAME && p->t[p->pos+2].kind==T_PUNCT && equal(p->t[p->pos+2].s,")")) {
        const char *other=member_context?member_name(p->t[p->pos+1].s):canonical(p->t[p->pos+1].s);
        if(equal(s,other) && (s!=p->t[p->pos-1].s || other!=p->t[p->pos+1].s)) p->pos+=3;
    }
    return s;
}
static const char *word(Parser *p) { return read_word(p,0); }
/* A speculative word() must never mark an identifier as syntax. Only
   committed reads record the one-token or paired spelling for projection. */
static void mark_word(Parser *p,int start) {
    p->t[start].word_size=(unsigned char)(p->pos-start);
}
static const char *syntax_word(Parser *p) {
    int start=p->pos;
    const char *key=word(p);
    mark_word(p,start);
    return key;
}
typedef struct Node Node;
typedef struct {
    size_t start,end,suffix_start,suffix_end;
    const char *id;
    Node *declaration;
} Reference;

static const char *validate_id(const char *s) {
    if(strlen(s)!=36) om_fail("E_ID","고정 번호에는 36자의 UUID v4가 필요합니다.");
    char *id=om_copy(s,36);
    for(int i=0;i<36;++i) {
        if(i==8||i==13||i==18||i==23) {
            if(id[i]!='-') om_fail("E_ID","고정 번호의 구분 기호가 잘못됐습니다.");
        } else {
            if(!isxdigit((unsigned char)id[i])) om_fail("E_ID","고정 번호의 숫자가 잘못됐습니다.");
            id[i]=(char)tolower((unsigned char)id[i]);
        }
    }
    if(id[14]!='4'||!strchr("89ab",id[19])) om_fail("E_ID","UUID v4 형식이 필요합니다.");
    return id;
}
static const char *read_id(Parser *p) {
    if(peek(p)->kind!=T_STRING) om_fail("E_ID","고정 번호를 큰따옴표로 감싸 주세요.");
    return validate_id(p->t[p->pos++].s);
}
static int punctuation(Token *t,const char *s) { return t->kind==T_PUNCT && equal(t->s,s); }
static Reference reference(Parser *p,Token name) {
    Reference ref={.start=name.start,.end=name.end};
    if(p->pos+1<p->n && punctuation(peek(p),"@") && p->t[p->pos+1].kind==T_STRING) {
        ref.suffix_start=peek(p)->start;
        ++p->pos; ref.id=read_id(p); ref.suffix_end=p->t[p->pos-1].end;
    }
    return ref;
}
static int qualified(Parser *p) {
    return p->pos+1<p->n && (peek(p)->kind==T_NAME||peek(p)->kind==T_QUOTED) &&
           punctuation(&p->t[p->pos+1],"::");
}
/* Span the entire display label so unfolding, stamping and renaming
   cannot leave an old qualifier attached to an identity-bound name. */
static const char *read_qualifier(Parser *p,Token *member) {
    if(!qualified(p)) return NULL;
    size_t start=member->start;
    const char *scope=member->s;
    p->pos+=2; *member=*peek(p); member->start=start;
    if(member->kind!=T_NAME && member->kind!=T_QUOTED)
        om_fail("E_NAME","모듈 뒤에 선언 이름이 필요합니다.");
    return scope;
}
