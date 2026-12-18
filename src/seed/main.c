/* Omnis seed front end, tree interpreter and typed bytecode machine. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <ctype.h>
#include <setjmp.h>
#include <limits.h>
#include <fcntl.h>
#include <io.h>
#include "number.h"
#include "context_rules.h"
#ifdef OMNIS_BOOTSTRAP_BIND
#include "../bootstrap/bind/local_vm.h"
#endif
#ifdef OMNIS_BOOTSTRAP_NATIVE
#include "../bootstrap/lower/generator_vm.h"
#endif

#define MAX_NODES 4096
#define MAX_TOKENS 8192
#define OM_PATH_DEPTH 16
#define MAX_PARAMS 16
#define MAX_LOCALS 256
#define MAX_DEPTH 64
#define MEMORY_LIMIT (128u * 1024u * 1024u)
typedef struct Allocation {
    _Alignas(max_align_t) struct Allocation *next;
    size_t bytes;
    struct Allocation *bucket,*gray;
    unsigned mark,queued,scanned,visible;
} Allocation;
static Allocation *allocations;
static size_t allocated;
#ifdef OMNIS_HOST_REPLAY
static size_t retained_code_bytes,readback_reserved;
static void readback_drop(void);
#else
static size_t retained_code_bytes;
#endif
static void discard_idle_code(void);
#ifdef OMNIS_HOST_REPLAY
static size_t available_bytes(void) { return MEMORY_LIMIT-allocated-retained_code_bytes-readback_reserved; }
#else
static size_t available_bytes(void) { return MEMORY_LIMIT-allocated-retained_code_bytes; }
#endif
static size_t room_for(size_t required) {
#ifdef OMNIS_HOST_REPLAY
    if(readback_reserved && required>available_bytes()) readback_drop();
#endif
    if(retained_code_bytes && required>available_bytes()) discard_idle_code();
    return available_bytes();
}
static unsigned long steps;
static const char *source_name="<입력>", *current_path="-";
static const char *located_id,*located_file,*located_path;
static int current_line=1;
static void release_since(Allocation *base,size_t base_bytes) {
    while(allocations!=base) { Allocation *p=allocations; allocations=p->next; free(p); }
    allocated=base_bytes;
}
static void cleanup(void) { release_since(NULL,0); }
static jmp_buf *task_resource_trap;
/* Only an offline, read-only upgrade review installs this handler. Global
   allocation and internal failures abort the command rather than certify a row. */
typedef struct { jmp_buf jump; const char *code,*message,*file,*path,*id; int line; } ReviewFailure;
static ReviewFailure *review_failure;
_Noreturn void om_fail(const char *code, const char *format, ...) {
    if(task_resource_trap&&!strcmp(code,"E_RESOURCE")) longjmp(*task_resource_trap,1);
    if(review_failure&&strcmp(code,"E_INTERNAL")) {
        va_list args; va_start(args,format);
        int length=vsnprintf(NULL,0,format,args); va_end(args);
        if(length<0) om_fail("E_INTERNAL","검사 오류 메시지를 구성할 수 없습니다.");
        char *message=om_alloc((size_t)length+1);
        va_start(args,format); vsnprintf(message,(size_t)length+1,format,args); va_end(args);
        review_failure->code=code; review_failure->message=message;
        /* Capture the location before unwinding the failing document check. */
        review_failure->file=om_copy(source_name,strlen(source_name));
        review_failure->path=om_copy(current_path,strlen(current_path));
        review_failure->line=current_line;
        if(located_id&&located_file==source_name&&located_path==current_path)
            review_failure->id=om_copy(located_id,strlen(located_id));
        longjmp(review_failure->jump,1);
    }
    fprintf(stderr,"%s:%d [%s] %s: ",source_name,current_line,current_path,code);
    va_list args; va_start(args,format); vfprintf(stderr,format,args); va_end(args);
    if(located_id&&located_file==source_name&&located_path==current_path)
        fprintf(stderr," [id=%s]",located_id);
    fputc('\n',stderr);
    exit(!strcmp(code,"E_RESOURCE")?3:2);
}
static _Noreturn void allocation_failure(const char *message) {
    review_failure=NULL;
    om_fail("E_RESOURCE","%s",message);
}
void *om_alloc(size_t bytes) {
    if(bytes>MEMORY_LIMIT-sizeof(Allocation))
        allocation_failure("씨앗 실행기의 메모리 예산(128 MiB)을 넘었습니다.");
    if(bytes+sizeof(Allocation)>room_for(bytes+sizeof(Allocation)))
        allocation_failure("씨앗 실행기의 메모리 예산(128 MiB)을 넘었습니다.");
    Allocation *p=calloc(1,sizeof(*p)+bytes);
    if(!p) allocation_failure("메모리를 확보할 수 없습니다.");
    p->next=allocations; p->bytes=sizeof(*p)+bytes;
    allocations=p; allocated+=p->bytes;
    return p+1;
}
char *om_copy(const char *s,size_t n) { char *p=om_alloc(n+1); memcpy(p,s,n); return p; }
void om_tick(void) { if(++steps>1000000) om_fail("E_RESOURCE","씨앗 실행기의 계산 예산을 넘었습니다."); }
static int equal(const char *a,const char *b) { return !strcmp(a,b); }
static int space(char c) { return c==' '||c=='\t'||c=='\r'||c=='\n'; }
static int digit(char c) { return c>='0'&&c<='9'; }
static int name_start(unsigned char c) { return c>=128 || isalpha(c) || c=='_'; }
static int name_part(unsigned char c) { return name_start(c)||isdigit(c); }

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
    {"replace","교체"},{"join","합치기"},{"from_utf8","바이트에서"},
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
#include "variant_types.inc"
typedef struct Value Value;
typedef struct ListStorage ListStorage;
struct Value {
    Type type,inline_type; Number number; int boolean; const char *text; Variant tag;
    union { Value *payload; ListStorage *storage; };
    unsigned length;
};
/* The checker always uses ordinary slots. Only the host and its private
   generator opt into packed storage. Historical command variants have
   a paged host with an ordinary generator. */
#if defined(OMNIS_GATE_RECIPES) || defined(OMNIS_GENERATOR_EXPORT)
#if defined(OMNIS_PAGES_HOST) || (defined(OMNIS_GATE_RECIPES) && defined(OMNIS_VARIANT_HOST))
#define OMNIS_SEED_PAGES 1
#define OMNIS_SEED_PACKED 1
#elif defined(OMNIS_DENSE_HOST)
#define OMNIS_SEED_PACKED 1
#endif
#endif
#ifdef OMNIS_SEED_PAGES
struct ListStorage { unsigned used,capacity:27,packed:1,tier:4; Value items[]; };
#elif defined(OMNIS_SEED_PACKED)
struct ListStorage { unsigned used,capacity:31,packed:1; Value items[]; };
#else
struct ListStorage { unsigned used,capacity; Value items[]; };
#endif
typedef struct TaskReceipt TaskReceipt;
typedef struct TaskIssueLink TaskIssueLink;
struct TaskIssueLink { TaskReceipt *child; TaskIssueLink *next; };
struct TaskReceipt {
    Value result; /* First field: task handles point to this completion cell. */
    TaskIssueLink *first,*last;
    unsigned serial,owner,observed,count;
    unsigned is_cleanup:1,audit_read:1,cancel_origin:2;
};
enum { STOP_RESOURCE, STOP_CANCELLED, STOP_CHILD };

/* Some(item) from indexing can use the item's existing representation
   unless the item itself needs a variant tag. Never borrow an interior
   pointer into the collection. inline_type occupies padding on x64. */
static Value unwrap(Value v) {
    if(v.inline_type) {
        v.type=v.inline_type; v.inline_type=0; v.tag=V_INVALID;
        return v;
    }
    if(!v.payload) om_fail("E_INTERNAL","갈래에 담긴 값이 없습니다.");
    return *v.payload;
}

/* Each argument is evaluated once. Ordinary slots use a direct load,
   while packed slots must be decoded by the selected representation. */
#ifdef OMNIS_SEED_PACKED
#define SEED_LIST_ITEM list_item
#else
#define SEED_LIST_ITEM(list,index) ((list).storage->items[(index)])
#endif

static ListStorage *list_storage(unsigned required,size_t preferred) {
    size_t overhead=sizeof(Allocation)+sizeof(ListStorage);
    if(required>MEMORY_LIMIT/sizeof(Value)) om_fail("E_RESOURCE","목록을 저장할 메모리가 부족합니다(128 MiB 예산).");
    size_t available=room_for(overhead+(size_t)required*sizeof(Value));
    size_t limit=available>overhead?(available-overhead)/sizeof(Value):0;
    if(required>limit) om_fail("E_RESOURCE","목록을 저장할 메모리가 부족합니다(128 MiB 예산).");
    size_t capacity=preferred<limit?preferred:limit;
    ListStorage *storage=om_alloc(sizeof(*storage)+capacity*sizeof(Value));
    storage->capacity=(unsigned)capacity;
    return storage;
}
#ifdef OMNIS_SEED_PAGES
#include "../dense/flat_list.inc"
#include "../pages/page_tree.inc"
#elif defined(OMNIS_SEED_PACKED)
#include "../dense/dense_list.inc"
#else
/* A value sees only its prefix. Slots before used are write-once, even
   if earlier versions or index lookups still point into this block. */
static Value append_list(Value list,Value element) {
    ListStorage *storage=list.storage;
    if(list.length && (!storage||list.length>storage->used))
        om_fail("E_INTERNAL","목록의 길이와 저장된 항목 수가 맞지 않습니다.");
    unsigned length=list.length+1;
    if(!storage||storage->used!=list.length||storage->used==storage->capacity) {
        size_t capacity=list.length?(size_t)list.length*2:4;
        ListStorage *fresh=list_storage(length,capacity);
        if(list.length) memcpy(fresh->items,storage->items,(size_t)list.length*sizeof(Value));
        storage=fresh;
    }
    element.type=types[list.type].first;
    storage->items[list.length]=element; storage->used=length;
    list.storage=storage; list.length=length; return list;
}
#endif
typedef enum { EX_VALUE,EX_REF,EX_UNARY,EX_BINARY,EX_CALL,EX_VARIANT,EX_PROPAGATE,EX_STRUCTURE_EQUAL,
               EX_LIST,EX_AT,EX_LENGTH,EX_APPEND,EX_RECORD,EX_FIELD,EX_COPY,EX_FIXED,EX_START,EX_WAIT,EX_CANCEL,EX_CANCELLED,EX_SCOPE,EX_ISSUES,EX_REASON,EX_ISSUE_ID,EX_CHILD_FAILED,EX_CLEANUP,EX_IS_CLEANUP,EX_FILE_OPEN,EX_FILE_BYTE,EX_FILE_CODE,EX_FILE_OS_CODE,EX_FILE_RECEIVE,EX_FILE_MOVE,EX_FILE_CHUNK,EX_CHUNK_LENGTH,EX_CHUNK_AT,EX_CHANNEL,EX_REPLACE,EX_ARRAY_OP,EX_TEXT_LENGTH,EX_TEXT_AT,EX_TEXT_JOIN,EX_TEXT_DECODE } ExprKind;
typedef enum { CH_OPEN,CH_DIRECT,CH_SENDER,CH_ARM,CH_SEND,CH_RECEIVE,CH_CLOSE,CH_RECOVER,CH_CODE,CH_COUNT } ChannelOp;
typedef enum { ARR_GET,ARR_AT,ARR_LENGTH,ARR_FROM,ARR_TO,ARR_COUNT } ArrayOp;
static const char *const array_words[ARR_COUNT]={"get","at","length","from_list","to_list"};
static const char *const channel_ops[]={"open","direct","sender","arm","send","receive","close","recover","error_code"};
static int channel_op(const char *name) {
    for(int i=0;i<CH_COUNT;i++) if(equal(name,channel_ops[i])) return i;
    return -1;
}
static int starts_channel(Parser p) {
    if(peek(&p)->kind!=T_NAME||!equal(read_word(&p,1),"channel")||!take(&p,".")||peek(&p)->kind!=T_NAME) return 0;
    int start=p.pos, op=channel_op(read_word(&p,1));
    if(op<0) return 0;
    if(op<=CH_DIRECT) return punctuation(peek(&p),"<");
    return punctuation(peek(&p),"(")||(p.pos>start+1&&punctuation(&p.t[start+1],"("));
}
static const char *const task_names[]={
    [EX_START]="start",[EX_WAIT]="wait",[EX_CANCEL]="cancel",[EX_CANCELLED]="cancelled",
    [EX_SCOPE]="scope",[EX_ISSUES]="issues",[EX_REASON]="reason",[EX_ISSUE_ID]="issue_id",
    [EX_CHILD_FAILED]="child_failed",[EX_CLEANUP]="cleanup",[EX_IS_CLEANUP]="is_cleanup"
};
static const char *const file_operations[]={"open_read","byte_at","error_code","os_code","receive_here","move_read","read_chunk","chunk_length","chunk_at"};
static int file_two_operands(ExprKind op) {
    return op==EX_FILE_BYTE||op==EX_FILE_MOVE||op==EX_FILE_CHUNK||op==EX_CHUNK_AT;
}
static ExprKind file_kind(const char *name) {
    for(int k=EX_FILE_OPEN;k<=EX_CHUNK_AT;++k)
        if(equal(name,file_operations[k-EX_FILE_OPEN])) return (ExprKind)k;
    return EX_VALUE;
}
static ExprKind task_kind(const char *name) {
    for(int k=EX_START;k<=EX_IS_CLEANUP;++k) if(equal(name,task_names[k])) return (ExprKind)k;
    return EX_VALUE;
}
typedef struct Expr Expr;
typedef struct { Expr *value; const char *name; Reference site; int slot; } Argument;
struct Expr {
    ExprKind kind; Type type; int line,grouped; const char *name;
    const char *number_literal,*qualifier;
    Token *literal_head;
    Variant tag; Type annotation; int keyword_candidate,no_parentheses;
    Value value; Expr *left,*right; int slot,fn,argc;
    Expr *elements,*next_element; unsigned length;
    Argument *arguments; int capacity;
    Reference ref;
#ifdef OMNIS_BOOTSTRAP_BIND
    const char *context_basis;
    Type context_expected;
#endif
};
static Expr *expression(Parser *p,int min,int depth);
#ifdef OMNIS_BOOTSTRAP_NATIVE
typedef struct { Type *steps; Type type; } InlineType;
typedef struct InlineTypes { const OmScan *scan; InlineType *items; int used; } InlineTypes;
static Type read_expression_type(Parser *p);
#elif defined(OMNIS_TYPE_ORACLE)
static Type read_expression_type(Parser *p);
#else
static Type read_expression_type(Parser *p) { return read_type(p,0); }
#endif
static Expr *new_expr(ExprKind kind,int line) { Expr *e=om_alloc(sizeof(*e)); e->kind=kind; e->line=line; return e; }
#include "fixed.inc"
#include "bits.inc"
static Argument *next_argument(Expr *e) {
    if(e->argc==e->capacity) {
        int capacity=e->capacity?e->capacity*2:2;
        Argument *args=om_alloc((size_t)capacity*sizeof(*args));
        if(e->argc) memcpy(args,e->arguments,(size_t)e->argc*sizeof(*args));
        e->arguments=args; e->capacity=capacity;
    }
    return &e->arguments[e->argc++];
}
static void read_arguments(Parser *p,Expr *e,int depth) {
    do {
        Argument *arg=next_argument(e);
        arg->site.start=arg->site.end=peek(p)->start;
        if(peek(p)->kind==T_NAME||peek(p)->kind==T_QUOTED) {
            int colon=p->pos+1;
            if(colon+1<p->n && punctuation(&p->t[colon],"@") && p->t[colon+1].kind==T_STRING) colon+=2;
            if(colon<p->n && punctuation(&p->t[colon],":")) {
                Token name=p->t[p->pos++]; arg->name=name.s;
                arg->site=reference(p,name); expect(p,":");
            }
        }
        arg->value=expression(p,1,depth+1);
    } while(take(p,","));
    expect(p,")");
}
static int take_record_copy(Parser *p) {
    if(peek(p)->kind!=T_NAME||!equal(canonical(peek(p)->s),"record")) return 0;
    Parser probe=*p; word(&probe);
    if(!take(&probe,".")||peek(&probe)->kind!=T_NAME) return 0;
    int operation=probe.pos;
    if(!equal(word(&probe),"copy")) return 0;
    if(!punctuation(peek(&probe),"(")) probe.pos=operation+1;
    if(!take(&probe,"(")) return 0;
    p->t[p->pos].word_size=(unsigned char)(operation-1-p->pos);
    p->t[operation].word_size=(unsigned char)(probe.pos-1-operation);
    *p=probe; return 1;
}
static void list_elements(Parser *p,Expr *e,const char *closing,int depth) {
    e->kind=EX_LIST;
    if(take(p,closing)) return;
    Expr **next=&e->elements;
    do {
        *next=expression(p,1,depth+1); ++e->length; next=&(*next)->next_element;
    } while(take(p,","));
    expect(p,closing);
}
static int precedence(const char *op) {
    op=canonical(op);
    if(equal(op,"or")) return 10;
    if(equal(op,"and")) return 20;
    if(equal(op,"=")||equal(op,"!=")||equal(op,"<")||equal(op,">")||equal(op,"<=")||equal(op,">=")) return 30;
    if(equal(op,"+")||equal(op,"-")) return 40;
    if(equal(op,"*")||equal(op,"/")||equal(op,"%")) return 50;
    if(equal(op,"^")) return 70;
    return 0;
}
/* The dot distinguishes a constructor from an existing function or a
   comparison involving a variable named option, observation or result. */
static int starts_constructor(Parser p) {
    if(peek(&p)->kind!=T_NAME) return 0;
    const char *head=canonical(peek(&p)->s);
    if(!family_word(head)&&!equal(head,"logic")&&!fixed_head(head)&&!equal(head,"integer")&&!equal(head,"bits")) return 0;
    word(&p);
    if(take(&p,".")) {
        if(fixed_head(head)) return 0;
        if(peek(&p)->kind!=T_NAME) return 0;
        const char *member=equal(head,"task")?member_name(peek(&p)->s):canonical(peek(&p)->s);
        if(equal(head,"integer")&&!equal(member,"widen")) return 0;
        if(equal(head,"logic")&&equal(member,"unknown_value")) return 1;
        if(equal(head,"task")&&equal(member,"reason")) {
            read_word(&p,1); return punctuation(peek(&p),"<");
        }
        ++p.pos; return punctuation(peek(&p),"(");
    }
    if(equal(head,"logic")||equal(head,"integer")) return 0;
    if(!take(&p,"<")) return 0;
    int nesting=1;
    while(p.pos<p.n && nesting) {
        if(take(&p,"<")) ++nesting;
        else if(take(&p,">")) --nesting;
        else if(peek(&p)->kind==T_NUMBER||peek(&p)->kind==T_NAME||peek(&p)->kind==T_QUOTED||peek(&p)->kind==T_STRING||
                punctuation(peek(&p),"@")||punctuation(peek(&p),".")||punctuation(peek(&p),",")||punctuation(peek(&p),"::") ||
                punctuation(peek(&p),"(")||punctuation(peek(&p),")")) ++p.pos;
        else return 0;
    }
    return !nesting && take(&p,".");
}
static Expr *primary(Parser *p,int depth) {
    if(depth>128) om_fail("E_RESOURCE","식의 중첩 한도를 넘었습니다.");
    Token t=*peek(p); current_line=t.line;
    if(t.kind==T_END) om_fail("E_SYNTAX","값이나 식이 필요합니다.");
    if(qualified(p)) {
        Expr *e=new_expr(EX_CALL,t.line);
        e->qualifier=read_qualifier(p,&t); ++p->pos;
        e->name=t.s; e->ref=reference(p,t);
        expect(p,"(");
        if(!take(p,")")) read_arguments(p,e,depth);
        return e;
    }
    const char *c=canonical(t.s);
    if((t.kind==T_PUNCT && (equal(t.s,"+")||equal(t.s,"-")))||(t.kind==T_NAME && equal(c,"not"))) {
        if(t.kind==T_NAME) syntax_word(p); else ++p->pos;
        Expr *e=new_expr(EX_UNARY,t.line); e->name=c; e->left=expression(p,60,depth+1); return e;
    }
    if(take(p,"(")) { Expr *e=expression(p,1,depth+1); expect(p,")"); e->grouped=1; return e; }
    Expr *e=new_expr(EX_VALUE,t.line);
    if(t.kind==T_NAME&&equal(member_name(t.s),"channel")&&starts_channel(*p)) {
        int at=p->pos; (void)read_word(p,1); mark_word(p,at); expect(p,".");
        at=p->pos; e->kind=EX_CHANNEL; e->slot=channel_op(read_word(p,1));
        if(p->pos>at+1&&!punctuation(peek(p),"(")&&e->slot>CH_DIRECT) p->pos=at+1;
        mark_word(p,at);
        if(e->slot<=CH_DIRECT) { expect(p,"<"); e->annotation=read_expression_type(p); expect(p,">"); }
        expect(p,"(");
        if(e->slot>CH_DIRECT) e->left=expression(p,1,depth+1);
        if(e->slot==CH_SEND) { expect(p,","); e->right=expression(p,1,depth+1); }
        expect(p,")"); return e;
    }
    /* Only the exact member calls are syntax. Preserve identifiers,
       qualified calls and fields with the same spelling. */
    Parser text_probe=*p;
    if(t.kind==T_NAME&&equal(c,"text")&&equal(word(&text_probe),"text")&&take(&text_probe,".")&&
       peek(&text_probe)->kind==T_NAME&&text_probe.pos+1<text_probe.n&&
       punctuation(&text_probe.t[text_probe.pos+1],"(")) {
        const char *op=member_name(peek(&text_probe)->s);
        if(equal(op,"byte_length")||equal(op,"byte_at")||equal(op,"join")||equal(op,"from_utf8")) {
            syntax_word(p); expect(p,".");
            int start=p->pos;
            e->name=read_word(p,1);
            if(p->pos>start+1&&!punctuation(peek(p),"(")) p->pos=start+1;
            mark_word(p,start);
            e->kind=equal(op,"byte_length")?EX_TEXT_LENGTH:equal(op,"byte_at")?EX_TEXT_AT:
                    equal(op,"join")?EX_TEXT_JOIN:EX_TEXT_DECODE;
            expect(p,"("); e->left=expression(p,1,depth+1);
            if(e->kind==EX_TEXT_AT) { expect(p,","); e->right=expression(p,1,depth+1); }
            expect(p,")"); return e;
        }
    }
    Parser file_probe=*p;
    if(t.kind==T_NAME && equal(member_name(t.s),"file") &&
       equal(read_word(&file_probe,1),"file") && take(&file_probe,".") &&
       peek(&file_probe)->kind==T_NAME &&
       file_kind(member_name(peek(&file_probe)->s))!=EX_VALUE &&
       file_probe.pos+1<file_probe.n && punctuation(&file_probe.t[file_probe.pos+1],"(")) {
        int start=p->pos;
        (void)read_word(p,1); mark_word(p,start); expect(p,".");
        start=p->pos;
        const char *op=read_word(p,1);
        if(p->pos>start+1&&!punctuation(peek(p),"(")) p->pos=start+1;
        mark_word(p,start);
        e->kind=file_kind(op);
        expect(p,"(");
        if(e->kind!=EX_FILE_RECEIVE) e->left=expression(p,1,depth+1);
        if(file_two_operands(e->kind)) { expect(p,","); e->right=expression(p,1,depth+1); }
        expect(p,")");
    }
    else if(take(p,"[")) list_elements(p,e,"]",depth);
    else if(take_record_copy(p)) {
        e->kind=EX_COPY; e->left=expression(p,1,depth+1);
        if(take(p,",")) read_arguments(p,e,depth); else expect(p,")");
    }
    else if(starts_constructor(*p)) {
        int first=p->pos;
        e->kind=EX_VARIANT;
        Parser probe=*p; Family family=family_word(word(&probe));
        if(punctuation(peek(&probe),"<")) e->annotation=read_expression_type(p);
        else { mark_word(&probe,p->pos); *p=probe; }
        expect(p,"."); int operation_index=p->pos; const char *operation=read_word(p,((family==F_TASK||family==F_LIST)&&!e->annotation)||family==F_ARRAY);
        if(family==F_TASK&&!e->annotation) {
            if(p->pos>operation_index+1&&!punctuation(peek(p),"(")&&!equal(operation,"reason")) p->pos=operation_index+1;
            e->kind=task_kind(operation);
            if(e->kind==EX_VALUE) om_fail("E_TYPE","작업에 없는 연산입니다.");
            mark_word(p,operation_index);
            if(e->kind==EX_REASON) { expect(p,"<"); e->annotation=read_expression_type(p); expect(p,">"); }
            expect(p,"("); e->left=expression(p,1,depth+1);
            if((e->kind==EX_START||e->kind==EX_SCOPE||e->kind==EX_CLEANUP)&&take(p,",")) e->right=expression(p,1,depth+1);
            expect(p,")"); return e;
        }
        if(equal(c,"bits")||(fixed(e->annotation)&&equal(operation,"reinterpret"))) {
            if(p->pos>operation_index+1&&!punctuation(peek(p),"(")) p->pos=operation_index+1;
            mark_word(p,operation_index);
            int arity=bit_arity(operation);
            if(!arity) om_fail("E_TYPE","지원하지 않는 비트열 계산입니다.");
            e->kind=EX_FIXED; e->name=operation;
            expect(p,"("); e->left=expression(p,1,depth+1);
            if(arity==2) { expect(p,","); e->right=expression(p,1,depth+1); }
            expect(p,")"); return e;
        }
        if(fixed(e->annotation)||equal(c,"integer")) {
            if(p->pos>operation_index+1&&!punctuation(peek(p),"(")) p->pos=operation_index+1;
            mark_word(p,operation_index);
            int arity=fixed_arity(operation);
            if(!arity||equal(operation,"widen")!=equal(c,"integer"))
                om_fail("E_TYPE","정수.넓히기 또는 폭을 지정한 정수 연산이 필요합니다.");
            e->kind=EX_FIXED; e->name=operation;
            if(!e->annotation) e->annotation=TY_INTEGER;
            if(equal(operation,"of")) { e->literal_head=p->t+first; e->slot=p->pos-first; }
            expect(p,"("); e->left=expression(p,1,depth+1);
            if(arity==2) { expect(p,","); e->right=expression(p,1,depth+1); }
            expect(p,")"); return e;
        }
        if(!family) {
            if(!equal(operation,"unknown_value")) om_fail("E_TYPE","논리.모름 값이 필요합니다.");
            mark_word(p,operation_index);
            p->t[operation_index].logic_unknown=1;
            e->kind=EX_VALUE; e->value.type=TY_LOGIC; e->value.boolean=LOGIC_UNKNOWN; return e;
        }
        if(p->pos>operation_index+1 && !punctuation(peek(p),"(")) p->pos=operation_index+1;
        mark_word(p,operation_index);
        if(family==F_ARRAY) {
            expect(p,"(");
            if(equal(operation,"of")) {
                if(!e->annotation) om_fail("E_ARRAY_SIZE","배열<원소종류,길이>.만들기로 길이를 지정하세요.");
                list_elements(p,e,")",depth); return e;
            }
            int op=0;
            while(op<ARR_COUNT&&!equal(operation,array_words[op])) ++op;
            if(op==ARR_COUNT) om_fail("E_NAME","지원하지 않는 배열 연산입니다.");
            if((op==ARR_FROM)!=(e->annotation!=TY_NONE))
                om_fail("E_TYPE","목록에서 변환할 때 배열의 종류와 길이를 지정하세요. 조회는 입력 배열의 종류를 사용합니다.");
            e->kind=EX_ARRAY_OP; e->slot=op; e->left=expression(p,1,depth+1);
            if(op==ARR_GET||op==ARR_AT) { expect(p,","); e->right=expression(p,1,depth+1); }
            expect(p,")"); return e;
        }
        if(family==F_LIST) {
            expect(p,"(");
            if(equal(operation,"of")) list_elements(p,e,")",depth);
            else {
                if(e->annotation) om_fail("E_TYPE","목록 연산의 종류는 모음에서 결정합니다.");
                if(equal(operation,"at")) e->kind=EX_AT;
                else if(equal(operation,"length")) e->kind=EX_LENGTH;
                else if(equal(operation,"append")) e->kind=EX_APPEND;
                else if(equal(operation,"replace")) e->kind=EX_REPLACE;
                else om_fail("E_NAME","지원하지 않는 목록 연산입니다.");
                e->left=expression(p,1,depth+1);
                if(e->kind!=EX_LENGTH) { expect(p,","); e->right=expression(p,1,depth+1); }
                if(e->kind==EX_REPLACE) { expect(p,","); e->elements=expression(p,1,depth+1); }
                expect(p,")");
            }
            return e;
        }
        e->tag=variant_word(operation);
        if(family==F_OBSERVATION && equal(operation,"structural_equal") && !e->annotation) e->kind=EX_STRUCTURE_EQUAL;
        else if(family==F_RESULT && equal(operation,"propagate") && !e->annotation) e->kind=EX_PROPAGATE;
        else if(!e->tag||variants[e->tag].family!=family) om_fail("E_TYPE","이 자료형에 없는 갈래입니다.");
        expect(p,"(");
        if(e->tag!=V_NONE) e->left=expression(p,1,depth+1);
        if(e->kind==EX_STRUCTURE_EQUAL) { expect(p,","); e->right=expression(p,1,depth+1); }
        expect(p,")");
    } else if(t.kind==T_BITS) {
        ++p->pos; e->value=bit_literal(t.s);
    } else if(t.kind==T_NUMBER) {
        ++p->pos; e->value.number=num_literal(t.s); e->number_literal=t.s;
        e->value.type=(strchr(t.s,'.')||strchr(t.s,'e')||strchr(t.s,'E'))?TY_RATIONAL:TY_INTEGER;
    } else if(t.kind==T_STRING) { ++p->pos; e->value.type=TY_TEXT; e->value.text=t.s; e->value.length=(unsigned)strlen(t.s); }
    else if(t.kind==T_NAME && (equal(c,"true")||equal(c,"false"))) {
        syntax_word(p); e->value.type=TY_BOOLEAN; e->value.boolean=equal(c,"true");
    } else if(t.kind==T_NAME||t.kind==T_QUOTED) {
        e->keyword_candidate=t.kind==T_NAME;
        int after_name=p->pos+1;
        if(e->keyword_candidate && (variant_word(c)||equal(c,"propagate"))) {
            Parser pair=*p; (void)word(&pair);
            if(punctuation(peek(&pair),"(")) after_name=pair.pos;
        }
        p->pos=after_name; t.end=p->t[p->pos-1].end;
        e->kind=EX_REF; e->name=t.s; e->ref=reference(p,t);
        if(take(p,"(")) {
            e->kind=EX_CALL;
            if(!take(p,")")) read_arguments(p,e,depth);
        }
    } else om_fail("E_SYNTAX","값으로 사용할 수 없는 표기입니다: %s",t.s);
    if(e->kind==EX_VALUE && p->pos+1<p->n && punctuation(peek(p),"@") && p->t[p->pos+1].kind==T_STRING)
        om_fail("E_UNSUPPORTED","값 자체에는 선언의 고정 번호를 붙일 수 없습니다.");
    return e;
}
static Expr *expression(Parser *p,int min,int depth) {
    Expr *left=primary(p,depth); int comparison_seen=0,logic_seen=0;
    for(;;) {
        if(take(p,".")) {
            Token name=*peek(p);
            if(name.kind!=T_NAME&&name.kind!=T_QUOTED) om_fail("E_SYNTAX","점 뒤에 읽을 칸 이름이 필요합니다.");
            ++p->pos;
            Expr *field=new_expr(EX_FIELD,name.line); field->name=name.s;
            field->ref=reference(p,name); field->left=left; left=field; continue;
        }
        if(take(p,"[")) {
            Expr *index=new_expr(EX_AT,left->line); index->left=left;
            index->right=expression(p,1,depth+1); expect(p,"]"); left=index; continue;
        }
        if(peek(p)->kind!=T_PUNCT && peek(p)->kind!=T_NAME) break;
        const char *op=canonical(peek(p)->s); int prec=precedence(op);
        if(!prec || prec<min) break;
        if(prec==30 && comparison_seen++) om_fail("E_SYNTAX","비교 연산을 이어 쓰지 말고 괄호로 구분하세요.");
        if(prec==10||prec==20) {
            if(logic_seen && logic_seen!=prec) om_fail("E_SYNTAX","그리고와 또는을 함께 쓰면 괄호로 묶어 주세요.");
            logic_seen=prec;
        }
        if(peek(p)->kind==T_NAME) syntax_word(p); else ++p->pos;
        Expr *e=new_expr(EX_BINARY,left->line); e->name=op; e->left=left;
        e->right=expression(p,prec+(prec==70?0:1),depth+1);
        if(prec==10||prec==20) {
            Expr *sides[]={e->left,e->right};
            for(int i=0;i<2;++i) if(!sides[i]->grouped && sides[i]->kind==EX_BINARY) {
                int child_prec=precedence(sides[i]->name);
                if((child_prec==10||child_prec==20)&&child_prec!=prec)
                    om_fail("E_SYNTAX","그리고와 또는을 함께 쓰면 괄호로 묶어 주세요.");
            }
        }
        left=e;
    }
    return left;
}
typedef enum { K_FUNCTION,K_INPUT,K_OUTPUT,K_CONST,K_VAR,K_SET,K_RETURN,K_IF,K_THEN,K_ELSE,K_CALL,K_MATCH,K_CASE,K_UNKNOWN,K_LOOP,K_BREAK,K_CONTINUE,K_RECORD,K_FIELD } Kind;
typedef enum { LOOP_EACH, LOOP_TIMES, LOOP_WHILE, LOOP_FOREVER } LoopMode;
static const char *const loop_modes[]={"each","times","while","forever"};
typedef struct CaseTree CaseTree;
struct CaseTree { Node *branch; CaseTree *side[2]; };
typedef struct Pattern Pattern;
struct Pattern { Variant tag; Pattern *inner; };
typedef struct SourceField SourceField;
struct SourceField { const char *key; size_t start,end; SourceField *next; };
static int track_edit_fields;
enum { S_MODULE, S_PACKAGE, S_PUBLIC };
static const char *const visibility_names[]={"module","package","public"};
static Node *reading_owner;
static int same_module(const char *a,const char *b) { return a==b || (a&&b&&equal(a,b)); }
struct Node {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    OmScan *scan;
    Type *type_steps;
    InlineType *annotations;
#endif
    size_t source_start,source_end;
    int document_index;
    Parser fields;
    SourceField *source_fields;
    Type record_type;
    int flow_slot,field_offset;
    int path[OM_PATH_DEPTH],depth,line; const char *path_text; Kind kind;
    const char *name,*target; Type declared; Expr *expr; int slot;
    const char *module,*alias;
    int visibility,unit;
    Node *parent,*child,*next;
    const char *id;
    const char *filename;
    size_t kind_end;
    size_t tag_start,tag_end;
    Reference name_site,target_site;
    Pattern *pattern; CaseTree *cases; Type binding_type; LoopMode mode;
    int has_break,has_continue,first_iteration;
};
static Node *nodes[MAX_NODES],*roots; static int node_count;
typedef struct { Node *node; const char *name; int params,slots,flow_slots; Node *inputs[MAX_PARAMS]; Type result; } Function;
static Function functions[MAX_NODES]; static int function_count;
static void location(Node *n) {
    source_name=located_file=n->filename; current_line=n->line; current_path=located_path=n->path_text;
    located_id=n->id;
}
static const char *kind_names[]={"function","input","output","const","var","set","return","if","then","else","call","match","case","unknown","loop","break","continue","record","field"};
static Kind kind_of(const char *s) {
    for(size_t i=0;i<sizeof(kind_names)/sizeof(*kind_names);++i) if(equal(s,kind_names[i])) return (Kind)i;
    om_fail("E_UNSUPPORTED","이 문장 종류는 아직 지원하지 않습니다: %s",s);
}
static const char *name_field(Parser *p) {
    if(p->pos>=p->n || (peek(p)->kind!=T_NAME && peek(p)->kind!=T_STRING && peek(p)->kind!=T_QUOTED))
        om_fail("E_NAME","이름 또는 인용한 이름이 필요합니다.");
    return identifier(p->t[p->pos++].s);
}
static Pattern *read_pattern(Parser *p,Node *n,int depth) {
    if(depth>32) om_fail("E_RESOURCE","패턴 중첩 한도를 넘었습니다.");
    Pattern *pattern=om_alloc(sizeof(*pattern));
    pattern->tag=variant_word(syntax_word(p));
    if(!pattern->tag) om_fail("E_PATTERN","지원하는 갈래 이름이 필요합니다.");
    if(pattern->tag!=V_NONE) {
        expect(p,"(");
        if(peek(p)->kind==T_NAME && variant_word(canonical(peek(p)->s)))
            pattern->inner=read_pattern(p,n,depth+1);
        else {
            n->name_site.start=peek(p)->start; n->name_site.end=peek(p)->end;
            n->name=name_field(p);
        }
        expect(p,")");
    }
    return pattern;
}
static void parse_statement(Node *n,const char *s,size_t offset) {
    current_line=n->line; current_path=n->path_text;
    if(!space(*s)) om_fail("E_PATH","번호 다음에는 공백이 필요합니다.");
    Parser p=lex(s,n->line,offset); n->kind=kind_of(syntax_word(&p));
    n->kind_end=p.t[p.pos-1].end;
    n->fields=p;
    n->document_index=node_count;
    nodes[node_count++]=n;
}
static void parse_line(const char *s,int line,size_t offset) {
    const char *origin=s;
    while(space(*s)) { if(*s=='\n') ++line; ++s; } if(!*s) return;
    current_line=line; current_path="-";
    if(node_count==MAX_NODES) om_fail("E_RESOURCE","문장 수 한도를 넘었습니다.");
    Node *n=om_alloc(sizeof(*n)); n->line=line; n->filename=source_name; const char *start=s;
    n->source_start=offset; n->source_end=offset+strlen(origin);
    for(;;) {
        if(n->depth==OM_PATH_DEPTH) om_fail("E_RESOURCE","번호 깊이 한도를 넘었습니다.");
        if(!digit(*s)||*s=='0') om_fail("E_PATH","구조번호는 0으로 시작하지 않는 양의 정수여야 합니다.");
        int v=0;
        while(digit(*s)) { if(v>100000) om_fail("E_PATH","번호 한 칸의 한도는 1,000,000입니다."); v=v*10+(*s++-'0'); }
        if(v>1000000) om_fail("E_PATH","번호 한 칸의 한도는 1,000,000입니다.");
        n->path[n->depth++]=v;
        if(*s!='-') break; ++s;
    }
    n->path_text=om_copy(start,(size_t)(s-start));
    parse_statement(n,s,offset+(size_t)(s-origin));
}
#ifdef OMNIS_BOOTSTRAP_NATIVE
#ifdef OMNIS_HOST_REPLAY
#include "../bootstrap/portable/readback_words.inc"
#else
#include "../bootstrap/lower/statement_words.inc"
#endif
#include "../bootstrap/lower/declared_type.inc"
#endif
static const char *primary_attribute(Kind kind) {
    switch(kind) {
        case K_FUNCTION: case K_RECORD: case K_INPUT: case K_FIELD:
        case K_CONST: case K_VAR: return "name";
        case K_OUTPUT: return "type";
        case K_RETURN: case K_IF: case K_CALL: case K_MATCH: return "value";
        case K_CASE: return "pattern";
        default: return NULL;
    }
}
static const char *field_key(Parser *p,const char *primary) {
    int start=p->pos;
    const char *key=NULL;
    if(!primary||peek(p)->kind==T_NAME) key=word(p);
    if(primary&&(!key||!punctuation(peek(p),":"))) {
        p->pos=start;
        peek(p)->implicit=1;
        return primary;
    }
    mark_word(p,start); expect(p,":");
    p->t[start].primary_label=primary&&equal(primary,key);
    return key;
}
static void parse_fields(Node *n) {
    location(n);
    Parser p=n->fields; unsigned fields=0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    const OmScan *scan=n->scan && n->scan->has_fields?n->scan:NULL;
    InlineTypes annotations={.scan=scan};
    if(scan && om_annotations_available()) {
        if(scan->annotation_count)
            n->annotations=om_alloc((size_t)scan->annotation_count*sizeof(*n->annotations));
        annotations.items=n->annotations;
        p.inline_types=&annotations;
    }
    int index=0,mismatch=0;
#endif
    while(p.pos<p.n) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
        const OmField *slot=scan && index<scan->field_count?scan->fields+index++:NULL;
        if(scan && (!slot || slot->label!=p.pos)) mismatch=1;
#endif
        if(take(&p,"@")) {
            n->tag_start=p.t[p.pos-1].start;
            if(peek(&p)->kind!=T_NAME || !equal(peek(&p)->s,"id"))
                om_fail("E_UNSUPPORTED","문장에는 @id 자리만 쓸 수 있습니다.");
            ++p.pos; expect(&p,":");
            if(n->id) om_fail("E_ID","한 문장에 고정 번호가 두 개입니다.");
            n->id=read_id(&p); n->tag_end=p.t[p.pos-1].end;
#ifdef OMNIS_BOOTSTRAP_NATIVE
            if(slot && (!equal(slot->key,"id") || slot->first!=p.pos-1 || slot->after!=p.pos)) mismatch=1;
#endif
            continue;
        }
        const char *field=field_key(&p,fields?NULL:primary_attribute(n->kind)); unsigned bit=0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        /* Keep the original spelling marks and diagnostics. Consume the
           Omnis key only after the independent source check agrees. */
        if(slot) {
            if(slot->first!=p.pos || !equal(slot->key,field)) mismatch=1;
            else {
                field=slot->key;
                if(slot->part_count && !equal(field,"type")) mismatch=1;
            }
        }
#endif
        size_t start=peek(&p)->start;
        if(equal(field,"name")) bit=1;
        else if(equal(field,"type")) bit=2;
        else if(equal(field,"value")) bit=4;
        else if(equal(field,"target")) bit=8;
        else if(equal(field,"pattern")) bit=16;
        else if(equal(field,"mode")) bit=32;
        else if(equal(field,"items")) bit=64;
        else if(equal(field,"count")) bit=128;
        else if(equal(field,"test")) bit=256;
        else if(equal(field,"module")) bit=512;
        else if(equal(field,"visibility")) bit=1024;
        else om_fail("E_FIELD","알 수 없는 자리입니다: %s",field);
        if(fields&bit) om_fail("E_FIELD","같은 자리를 두 번 썼습니다: %s",field);
        fields|=bit;
        if(bit==1) {
            n->name_site.start=peek(&p)->start; n->name_site.end=peek(&p)->end;
            n->name=name_field(&p);
        }
        else if(bit==2) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
            if(scan && om_types_available() && !mismatch) n->declared=read_declared_type(n,&p,slot);
            else
#endif
                n->declared=read_type(&p,0);
        }
        else if(bit==512) {
            n->module=name_field(&p);
            if(strchr(n->module,':')) om_fail("E_NAME","모듈 이름에는 콜론을 사용할 수 없습니다.");
        } else if(bit==1024) {
            const char *v=syntax_word(&p);
            int i=0;
            while(i<=S_PUBLIC&&!equal(v,visibility_names[i])) ++i;
            if(i>S_PUBLIC) om_fail("E_VISIBILITY","범위는 모듈·패키지·공개 중 하나입니다.");
            n->visibility=i;
        }
        else if(bit==16) n->pattern=read_pattern(&p,n,0);
        else if(bit==32) {
            const char *mode=syntax_word(&p); int i=0;
            while(i<=LOOP_FOREVER&&!equal(mode,loop_modes[i])) ++i;
            if(i>LOOP_FOREVER) om_fail("E_FIELD","반복 방식은 각각·정해진횟수·동안·계속 중 하나입니다.");
            n->mode=(LoopMode)i;
        }
        else if(bit==8 && (n->kind==K_BREAK||n->kind==K_CONTINUE)) {
            n->target_site.start=peek(&p)->start;
            if(take(&p,"@")) n->target_site.id=read_id(&p);
            else {
                if(peek(&p)->kind!=T_STRING) om_fail("E_PATH","대상 반복의 구조번호를 따옴표로 감싸 주세요.");
                n->target=p.t[p.pos++].s;
            }
            n->target_site.end=p.t[p.pos-1].end;
        } else if(bit==8) {
            Token target=*peek(&p); n->target=name_field(&p);
            n->target_site=reference(&p,target);
            if(n->kind==K_SET&&punctuation(peek(&p),"."))
                om_fail("E_IMMUTABLE","묶음의 칸은 직접 바꿀 수 없습니다. 묶음.복사로 바뀐 값을 만드세요.");
        }
        else n->expr=expression(&p,1,0);
#ifdef OMNIS_BOOTSTRAP_NATIVE
        if(slot && p.pos!=slot->after) mismatch=1;
#endif
        if(track_edit_fields) {
            SourceField *span=om_alloc(sizeof(*span));
            *span=(SourceField){field,start,p.t[p.pos-1].end,n->source_fields};
            n->source_fields=span;
        }
    }
    unsigned required=0,allowed=0;
    switch(n->kind) {
        case K_FUNCTION: case K_RECORD: required=1; allowed=1|512|1024; break;
        case K_INPUT: case K_FIELD: required=allowed=3; break;
        case K_OUTPUT: required=allowed=2; break;
        case K_CONST: required=5; allowed=7; break;
        case K_VAR: required=allowed=7; break;
        case K_SET: required=allowed=12; break;
        case K_RETURN: case K_IF: case K_CALL: case K_MATCH: required=allowed=4; break;
        case K_CASE: required=allowed=16; break;
        case K_BREAK: case K_CONTINUE: allowed=8; break;
        case K_LOOP:
            required=allowed=32u|(n->mode==LOOP_EACH?65u:n->mode==LOOP_TIMES?128u:n->mode==LOOP_WHILE?256u:0u);
            break;
        case K_THEN: case K_ELSE: case K_UNKNOWN: break;
    }
    if((fields&required)!=required || (fields&~allowed)) om_fail("E_FIELD","문장 종류에 필요한 자리가 없거나 허용되지 않은 자리가 있습니다.");
    if((fields&1024)&&!n->module) om_fail("E_VISIBILITY","공개 범위를 정할 때는 소속 모듈도 적어 주세요.");
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(scan && (mismatch || index!=scan->field_count))
        om_fail("E_FIELD_PROFILE","문장 속성의 이름 또는 범위가 원문과 일치하지 않습니다.");
    if(p.inline_types) require_type_plan(annotations.used==scan->annotation_count);
    if(n->scan) apply_declared_name(n);
#endif
}
static int path_compare(const void *a,const void *b) {
    const Node *x=*(Node*const*)a,*y=*(Node*const*)b;
    int k=x->depth<y->depth?x->depth:y->depth;
    for(int i=0;i<k;++i) if(x->path[i]!=y->path[i]) return x->path[i]<y->path[i]?-1:1;
    return x->depth-y->depth;
}
static const char *package_id,*package_extensions;
static char *read_package_header(char *s,int *line);
static void parse_seed_rows(char *s,char *start,int line) {
    int start_line=line,parens=0; char quote=0; int escape=0;
    for(char *p=start;;++p) {
        char c=*p; current_line=line;
        if(!c || (c=='\n'&&!quote&&!parens)) {
            if(!c && (quote||parens)) om_fail("E_SYNTAX","닫히지 않은 인용 또는 괄호가 있습니다.");
            parse_line(om_copy(start,(size_t)(p-start)),start_line,(size_t)(start-s));
            if(!c) break;
            start=p+1; start_line=line+1;
        } else if(quote) {
            if(escape) escape=0;
            else if(c=='\\') escape=1;
            else if(c==quote) quote=0;
        } else if(c=='"'||c=='`') quote=c;
        else if(c=='('||c=='[') { if(++parens>128) om_fail("E_RESOURCE","괄호 깊이 한도를 넘었습니다."); }
        else if(c==')'||c==']') { if(--parens<0) om_fail("E_SYNTAX","여는 괄호가 없습니다."); }
        if(c=='\n') ++line;
    }
}
#ifdef OMNIS_BOOTSTRAP_NATIVE
#include "../bootstrap/lower/source_rows.inc"
#endif
static void parse_document(char *s) {
    int first=node_count,line=1;
    Node **root_link=&roots;
    while(*root_link) root_link=&(*root_link)->next;
    char *start=read_package_header(s,&line);
#ifdef OMNIS_BOOTSTRAP_NATIVE
    OmSourceError failure={0};
    int mapped=use_source_reader && parse_source_rows(s,(int)(start-s),&failure);
    /* Replay rejected text only to preserve the seed's first diagnostic.
       A replay can never turn a refusal by the reader into an accepted build. */
    if(!mapped)
#endif
        parse_seed_rows(s,start,line);
    qsort(nodes+first,(size_t)(node_count-first),sizeof(*nodes),path_compare);
    Node *stack[OM_PATH_DEPTH]={0},*last[OM_PATH_DEPTH]={0};
    for(int i=first;i<node_count;++i) {
        Node *n=nodes[i]; location(n);
        if(i>first && !path_compare(&nodes[i-1],&nodes[i])) om_fail("E_PATH","구조번호가 중복됩니다.");
        int d=n->depth-1;
        if(d) {
            Node *parent=stack[d-1];
            if(!parent || memcmp(parent->path,n->path,(size_t)d*sizeof(int))) om_fail("E_PATH","직접 부모 번호가 없습니다.");
#ifdef OMNIS_BOOTSTRAP_NATIVE
            if(mapped) {
                require_row(n->parent==parent);
                parent=n->parent;
            } else
#endif
                n->parent=parent;
            if(!parent->child) parent->child=n;
            else {
                if(!last[d]) om_fail("E_INTERNAL","형제 연결 상태가 올바르지 않습니다.");
                last[d]->next=n;
            }
        } else { *root_link=n; root_link=&n->next; }
        stack[d]=last[d]=n;
        for(int j=d+1;j<OM_PATH_DEPTH;++j) stack[j]=last[j]=NULL;
    }
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(use_source_reader && !mapped && !rejected_source) {
        rejected_source=source_name;
        rejected_layout=failure;
    }
#endif
}

typedef struct { Node *node; Type type; int slot,mutable; } Binding;
typedef struct {
    Binding bindings[MAX_LOCALS]; int count; Function *fn; int data_only;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    /* Unlike the active storage slots, this table keeps earlier branches. */
    Node *declared[MAX_LOCALS],*site;
    int words[MAX_LOCALS],first_possible[MAX_LOCALS],known;
#endif
} Environment;
static int numeric(Type t) { return t==TY_INTEGER||t==TY_RATIONAL; }
static int compatible(Type want,Type got) {
    return want==got||(want==TY_RATIONAL&&got==TY_INTEGER)||(want==TY_LOGIC&&got==TY_BOOLEAN);
}
#ifdef OMNIS_BOOTSTRAP_BIND
static unsigned local_queries,local_writes,local_layouts,local_types;
static int call_contracts;
static int context_contracts;
static int operator_contracts;
static int width_contracts;
static unsigned bit_checks,conversion_checks,literal_checks;
static unsigned operator_checks,operator_width_checks;
static unsigned context_searches,context_sources,element_joins;
static unsigned call_candidates,call_accesses,call_positions;
static void report_local_use(Reference *ref,const Binding *binding,int writing);
static int source_compatible(Type want,Type got) {
    ++local_types;
    return om_local_compatible(want==got,want<FIRST_COMPOUND?types[want].spelling:"",
                               got<FIRST_COMPOUND?types[got].spelling:"");
}
#else
#define source_compatible compatible
#endif
static int truth_type(Type t) { return t==TY_BOOLEAN||t==TY_LOGIC; }
static int equality_may_be_unknown(Type type) {
    return traits[type].unknown;
}
static const char *type_name(Type t) {
    static const char *names[]={"없음","정수","분수","판정","글자","논리"}; return t<FIRST_COMPOUND?names[t]:types[t].spelling;
}
static void require_type(Type want,Type got) {
    if(!source_compatible(want,got)) om_fail("E_TYPE","%s 값이 필요한데 %s 값입니다.",type_name(want),type_name(got));
}
static int matches_reference(Node *n,const char *name,const char *id) {
    return id ? n->id && equal(id,n->id) : equal(name,n->name);
}
static const char *qualified_spelling(Node *n,const char *name);
static void attach_import(Node *n);
static int matches_scope(int unit,const char *scope,Node *to) {
    if(unit==to->unit) return same_module(scope,to->module);
    return !unit && to->alias && same_module(scope,to->alias);
}
#ifdef OMNIS_BOOTSTRAP_NATIVE
#include "../bootstrap/lower/root_names.inc"
#include "../bootstrap/lower/member_names.inc"
#include "../bootstrap/lower/fill_plans.inc"
#endif
static int scoped_reference(Node *node,const char *name,const char *id,const char *scope,int unit) {
    if(!matches_reference(node,name,id)) return 0;
#ifdef OMNIS_BOOTSTRAP_BIND
    if(call_contracts) {
        ++call_candidates;
        return om_call_candidate(id!=NULL,unit,node->unit,scope,node->module,node->alias);
    }
#endif
    return id || matches_scope(unit,scope,node);
}
static void check_access(Node *from,Node *to) {
    int unit=from?from->unit:0;
#ifdef OMNIS_BOOTSTRAP_BIND
    if(call_contracts) {
        ++call_accesses;
        int decision=om_call_access(unit,to->unit,from?from->module:NULL,to->module,to->alias,
                                    visibility_names[to->visibility]);
        if(decision==OM_ACCESS_IMPORT) om_fail("E_VISIBILITY","가져온 모듈의 공개 선언만 사용할 수 있습니다: %s",to->name);
        if(decision==OM_ACCESS_MODULE) om_fail("E_VISIBILITY","다른 모듈에서 내부 선언을 사용할 수 없습니다: %s",to->name);
#ifdef OMNIS_BOOTSTRAP_NATIVE
        if(indexed_roots && ((unit!=to->unit && (unit || !to->alias || to->visibility!=S_PUBLIC)) ||
            (unit==to->unit && !same_module(from?from->module:NULL,to->module) && to->visibility==S_MODULE)))
            om_fail("E_BIND_PROFILE","검사기가 허용한 접근과 선언의 공개 범위가 다릅니다.");
#endif
        return;
    }
#endif
    if(unit!=to->unit) {
        if(unit || !to->alias || to->visibility!=S_PUBLIC)
            om_fail("E_VISIBILITY","가져온 모듈의 공개 선언만 사용할 수 있습니다: %s",to->name);
        return;
    }
    if(!same_module(from?from->module:NULL,to->module) && to->visibility==S_MODULE)
        om_fail("E_VISIBILITY","다른 모듈에서 내부 선언을 사용할 수 없습니다: %s",to->name);
}
/* Check nominal leaves only. Each record's own fields are checked once,
   so mutually recursive types need no recursive expansion here. */
static void check_type_access(Node *owner,Type t,int exposed) {
    if(t<FIRST_COMPOUND) return;
    if(types[t].family==F_RECORD) {
        Node *to=record_decls[t];
        check_access(owner,to);
        if(exposed && owner->alias && owner->visibility==S_PUBLIC && !to->alias)
            om_fail("E_IMPORT","공개 자료형 '%s'의 모듈도 잠금 파일에 지정하세요.",to->name);
        if(exposed && owner->visibility>to->visibility)
            om_fail("E_VISIBILITY","'%s'의 공개 범위가 자료형 '%s'보다 넓습니다.",owner->name,to->name);
    } else {
        check_type_access(owner,types[t].first,exposed);
        check_type_access(owner,types[t].second,exposed);
    }
}
static int has_modules(void) {
    for(Node *n=roots;n;n=n->next) if(n->module) return 1;
    return 0;
}
#include "records.inc"
static int local_index(Environment *env,const char *name,const char *id,int writing) {
#ifdef OMNIS_BOOTSTRAP_BIND
    const char *keys[MAX_LOCALS]; int writable[MAX_LOCALS];
    for(int i=0;i<env->count;++i) {
        Node *decl=env->bindings[i].node;
        keys[i]=id?(decl->id?decl->id:""):decl->name;
        writable[i]=env->bindings[i].mutable;
    }
    ++local_queries; local_writes+=(unsigned)writing;
    int index=om_local_find(keys,writable,env->count,id?id:name,writing);
    if(index==OM_LOCAL_IMMUTABLE) om_fail("E_IMMUTABLE","상수나 입력은 바꿀 수 없습니다: %s",name);
    return index;
#else
    for(int i=env->count;i--;) if(matches_reference(env->bindings[i].node,name,id)) {
        if(writing && !env->bindings[i].mutable) om_fail("E_IMMUTABLE","상수나 입력은 바꿀 수 없습니다: %s",name);
        return i;
    }
    return -1;
#endif
}
#ifdef OMNIS_BOOTSTRAP_NATIVE
#include "../bootstrap/lower/local_names.inc"
#endif
static Binding *lookup(Environment *env,const char *name,Reference *ref,int writing) {
    int i;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(env->site && om_names_available()) i=resolved_local(env,name,ref->id,writing);
    else
#endif
    i=local_index(env,name,ref->id,writing);
    if(i>=0) {
        Binding *b=&env->bindings[i]; ref->declaration=b->node;
#ifdef OMNIS_BOOTSTRAP_BIND
        report_local_use(ref,b,writing);
#endif
        return b;
    }
    if(ref->id) om_fail("E_ID","이 위치에서 접근할 수 없는 고정 번호입니다: %s",ref->id);
    om_fail("E_NAME","선언되지 않은 이름입니다: %s",name);
}
static void bind(Environment *env,Node *n,Type type,int mutable) {
    if(local_index(env,n->name,NULL,0)>=0) om_fail("E_NAME","같은 이름을 다시 선언하거나 가릴 수 없습니다: %s",n->name);
#ifdef OMNIS_BOOTSTRAP_BIND
    OmLocalLayout layout;
    ++local_layouts;
    int state=om_local_layout(env->count,env->fn->slots,env->fn->flow_slots,traits[type].width,MAX_LOCALS,&layout);
    if(state==OM_LAYOUT_LOCALS) om_fail("E_RESOURCE","함수의 지역 이름 한도를 넘었습니다.");
    if(state==OM_LAYOUT_FLOW) om_fail("E_RESOURCE","함수에서 추적할 결과 칸 수가 한도를 넘습니다.");
    if(env->count>=MAX_LOCALS) om_fail("E_BIND_PROFILE","지역 선언 공간의 한도를 넘었습니다.");
    n->slot=layout.slot; n->flow_slot=layout.flow;
    env->fn->slots=layout.next_slot; env->fn->flow_slots=layout.next_flow;
#else
    if(env->count==MAX_LOCALS||env->fn->slots==MAX_LOCALS) om_fail("E_RESOURCE","함수의 지역 이름 한도를 넘었습니다.");
    n->slot=env->fn->slots++;
    n->flow_slot=env->fn->flow_slots;
    env->fn->flow_slots+=traits[type].width;
    if(env->fn->flow_slots>MAX_LOCALS) om_fail("E_RESOURCE","함수에서 추적할 결과 칸 수가 한도를 넘습니다.");
#endif
    n->binding_type=type;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(om_names_available()) remember_local(env,n);
#endif
    env->bindings[env->count++]=(Binding){n,type,n->slot,mutable};
}
static int function_index(const char *name,const char *id,const char *scope,int unit) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_roots) {
        int k=resolve_root(&function_roots,name,id,scope,unit,0);
        if(k>=0) return k;
    } else
#endif
    for(int i=0;i<function_count;++i) if(scoped_reference(functions[i].node,name,id,scope,unit)) return i;
    if(id) om_fail("E_ID","함수 고정 번호를 찾을 수 없습니다: %s",id);
    om_fail("E_NAME","선언되지 않은 함수입니다: %s",name);
}
static int has_own_function(Node *owner,const char *name) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_roots) return resolve_root(&function_roots,name,NULL,owner->module,owner->unit,1)>=0;
#endif
    for(int i=0;i<function_count;++i) if(functions[i].node->unit==owner->unit &&
        same_module(functions[i].node->module,owner->module) && equal(functions[i].name,name)) return 1;
    return 0;
}
static int argument_slot(Function *f,Argument *arg) {
    int dest=-1;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_members) dest=member_slot(f->node,arg->name,&arg->site,f->params);
    else
#endif
#ifdef OMNIS_BOOTSTRAP_BIND
    if(call_contracts) {
        const char *keys[MAX_PARAMS];
        for(int j=0;j<f->params;++j) keys[j]=arg->site.id?f->inputs[j]->id:f->inputs[j]->name;
        ++call_positions;
        dest=om_call_slot(keys,f->params,arg->site.id?arg->site.id:arg->name);
    } else
#endif
    if(arg->name) {
        for(int j=0;j<f->params;++j) if(matches_reference(f->inputs[j],arg->name,arg->site.id)) dest=j;
    } else if(f->params==1) dest=0;
    if(dest>=0) return dest;
    if(arg->site.id) om_fail("E_ID","이 함수의 입력 번호가 아닙니다.");
    if(arg->name) om_fail("E_ARGUMENT","알 수 없는 입력 이름입니다: %s",arg->name);
    om_fail("E_ARGUMENT","입력이 여러 개면 인자마다 이름을 써 주세요.");
}
static Type check_expr_as(Expr *e,Environment *env,int depth,Type expected);
static Type check_expr(Expr *e,Environment *env,int depth) { return check_expr_as(e,env,depth,TY_NONE); }
/* Preserve older programs that explicitly declared a function or variable
   with a built-in spelling. Identity-bound references always stay references. */
static void resolve_short_form(Expr *e,Environment *env) {
    if(e->kind==EX_CALL) {
        Node *owner=env->fn->node;
        Node *record=find_record(e->name,e->ref.id,e->qualifier?e->qualifier:owner->module,owner->unit);
        if(record) { check_access(owner,record); e->kind=EX_RECORD; e->ref.declaration=record; return; }
    }
    if(!e->keyword_candidate||e->ref.id) return;
    const char *spelling=canonical(e->name);
    Variant tag=variant_word(spelling);
    if(!tag && !equal(spelling,"propagate")) return;
    if(e->kind==EX_REF) {
        if(tag!=V_NONE && tag!=V_UNCONFIRMED) return;
        if(local_index(env,e->name,NULL,0)>=0) return;
        if(tag==V_UNCONFIRMED) {
            e->kind=EX_VALUE; e->value.type=TY_LOGIC; e->value.boolean=LOGIC_UNKNOWN; return;
        }
        e->no_parentheses=1;
    } else {
        if(!env->data_only && has_own_function(env->fn->node,e->name)) return;
        int arity=tag==V_NONE?0:1;
        if(e->argc!=arity || (arity && e->arguments[0].name)) om_fail("E_ARGUMENT","%s 값의 인자는 %d개입니다.",e->name,arity);
        if(arity) e->left=e->arguments[0].value;
        e->argc=0;
    }
    e->kind=tag?EX_VARIANT:EX_PROPAGATE;
    e->tag=tag;
}
#ifdef OMNIS_BOOTSTRAP_BIND
static const char *context_form(Expr *e) {
    switch(e->kind) {
        case EX_LIST:return "list"; case EX_VARIANT:return "variant"; case EX_AT:return "at";
        case EX_APPEND:return "append"; case EX_REPLACE:return "replace"; default:return "other";
    }
}
static const char *context_tag(Expr *e) { return e->kind==EX_VARIANT?variants[e->tag].word:""; }
static void note_context(Expr *e,Type expected,const char *basis) {
    if(context_contracts) { e->context_basis=basis; e->context_expected=expected; }
}
#else
#define note_context(e,expected,basis) ((void)0)
#endif
static enum OmContextSearch context_search(Expr *e) {
#ifdef OMNIS_BOOTSTRAP_BIND
    if(context_contracts) {
        ++context_searches;
        return om_context_search(context_form(e),context_tag(e),e->annotation!=0);
    }
#endif
    if(e->annotation) return OM_KNOWN;
    switch(e->kind) {
        case EX_VARIANT: return (e->tag==V_SOME||e->tag==V_CONFIRMED)?OM_LEFT:OM_NEEDS;
        case EX_AT: return OM_LEFT;
        case EX_LIST: return OM_ELEMENTS;
        case EX_REPLACE: case EX_APPEND: return OM_PAIR;
        default: return OM_KNOWN;
    }
}
static enum OmContextSource context_source(Expr *e,Type expected) {
    Family family=types[expected].family;
#ifdef OMNIS_BOOTSTRAP_BIND
    if(context_contracts) {
        ++context_sources;
        return om_context_source(context_form(e),context_tag(e),e->annotation!=0,family_words[family],
                                 family_words[types[types[expected].first].family],
                                 e->kind==EX_VARIANT?family_words[variants[e->tag].family]:"");
    }
#endif
    if(e->annotation) return OM_ANNOTATION;
    if(e->kind==EX_LIST) return family==F_LIST?OM_EXPECTED:OM_SIBLINGS;
    if(e->kind==EX_VARIANT) {
        if(family==variants[e->tag].family) return OM_EXPECTED;
        return e->tag==V_SOME||e->tag==V_CONFIRMED?OM_PAYLOAD:OM_MISSING;
    }
    if(e->kind==EX_AT && family==F_OPTION) return OM_OPTION_ELEMENT;
    if(e->kind==EX_APPEND && family==F_LIST) return OM_EXPECTED;
    if(e->kind==EX_REPLACE && family==F_OPTION && types[types[expected].first].family==F_LIST) return OM_OPTION_LIST;
    return e->kind==EX_APPEND||e->kind==EX_REPLACE?OM_ITEM_OR_COLLECTION:OM_COLLECTION;
}
static void invalid_context(void) { om_fail("E_BIND_PROFILE","이 식에 적용할 수 없는 문맥 규칙입니다."); }
/* Resolve names before classifying a spelling as a constructor. */
static int needs_context(Expr *e,Environment *env,int depth) {
    if(depth>128) om_fail("E_RESOURCE","식의 검사 깊이 한도를 넘었습니다.");
    if(e->kind==EX_REF||e->kind==EX_CALL) resolve_short_form(e,env);
    switch(context_search(e)) {
        case OM_KNOWN: return 0;
        case OM_NEEDS: return 1;
        case OM_LEFT: if(e->left) return needs_context(e->left,env,depth+1); break;
        case OM_PAIR:
            if(e->kind==EX_REPLACE||e->kind==EX_APPEND)
                return needs_context(e->left,env,depth+1)&&needs_context(e->kind==EX_REPLACE?e->elements:e->right,env,depth+1);
            break;
        case OM_ELEMENTS:
            if(e->kind!=EX_LIST) break;
            for(Expr *v=e->elements;v;v=v->next_element) if(!needs_context(v,env,depth+1)) return 0;
            return 1;
    }
    invalid_context(); return 0;
}
static Type common_element(Type prior,Type next) {
#ifdef OMNIS_BOOTSTRAP_BIND
    if(context_contracts) {
        ++element_joins;
        switch(om_context_join(!prior,prior==next,prior<FIRST_COMPOUND?types[prior].spelling:"",
                               next<FIRST_COMPOUND?types[next].spelling:"")) {
            case OM_NEXT:return next;
            case OM_PRIOR:if(!prior) invalid_context(); return prior;
            case OM_CONFLICT:om_fail("E_TYPE","%s 값이 필요한데 %s 값입니다.",type_name(prior),type_name(next));
        }
    }
#endif
    if(!prior||source_compatible(next,prior)) return next;
    require_type(prior,next); return prior;
}
static Type check_list(Expr *e,Environment *env,int depth,Type expected) {
    enum OmContextSource basis=context_source(e,expected);
    Type list=TY_NONE;
    switch(basis) {
        case OM_ANNOTATION:
            if(!sequence_type(e->annotation)) invalid_context();
            list=e->annotation; note_context(e,expected,"annotation"); break;
        case OM_EXPECTED:
            if(types[expected].family!=F_LIST) invalid_context();
            list=expected; note_context(e,expected,"expected"); break;
        case OM_SIBLINGS: note_context(e,expected,"siblings"); break;
        default: invalid_context();
    }
    if(types[list].family==F_ARRAY) {
        Type item=types[e->annotation].first;
        if(e->length!=array_lengths[e->annotation])
            om_fail("E_ARRAY_SIZE","배열 길이 %u와 적은 원소 수 %u가 다릅니다.",array_lengths[e->annotation],(unsigned)e->length);
        for(Expr *v=e->elements;v;v=v->next_element)
            require_type(item,check_expr_as(v,env,depth+1,item));
        return e->annotation;
    }
    Type element=types[list].family==F_LIST?types[list].first:TY_NONE;
    if(!element) {
        for(Expr *item=e->elements;item;item=item->next_element) if(!needs_context(item,env,depth+1)) {
            Type found=check_expr(item,env,depth+1);
            element=common_element(element,found);
        }
        if(!element) om_fail("E_TYPE","목록의 항목 종류를 알 수 없습니다. 선언에 목록<정수>처럼 종류를 써 주세요.");
    }
    for(Expr *item=e->elements;item;item=item->next_element) {
        Type found=item->type?item->type:check_expr_as(item,env,depth+1,element);
        require_type(element,found);
    }
    return compound_type(F_LIST,element,TY_NONE);
}
#ifdef OMNIS_BOOTSTRAP_BIND
#include "../bootstrap/bind/operator_types.inc"
#endif
static Type check_expr_as(Expr *e,Environment *env,int depth,Type expected) {
    if(depth>128) om_fail("E_RESOURCE","식의 검사 깊이 한도를 넘었습니다.");
    if(e->kind==EX_ARRAY_OP) {
        if(e->slot==ARR_FROM) {
            Type list=compound_type(F_LIST,types[e->annotation].first,TY_NONE);
            require_type(list,check_expr_as(e->left,env,depth+1,list));
            return e->type=compound_type(F_OPTION,e->annotation,TY_NONE);
        }
        Type a=check_expr(e->left,env,depth+1);
        if(types[a].family!=F_ARRAY) om_fail("E_TYPE","0부터 세는 배열 연산에는 고정 배열이 필요합니다.");
        Type item=types[a].first;
        if(e->slot==ARR_TO) return e->type=compound_type(F_LIST,item,TY_NONE);
        if(e->slot==ARR_LENGTH) return e->type=TY_INTEGER;
        require_type(TY_INTEGER,check_expr(e->right,env,depth+1));
        if(e->slot==ARR_AT) return e->type=compound_type(F_OPTION,item,TY_NONE);
        unsigned count=array_lengths[a],offset;
        if(e->right->kind!=EX_VALUE||!count||!num_bounded_unsigned(e->right->value.number,count-1,&offset))
            om_fail("E_ARRAY_OFFSET","고정조회에는 배열 안의 0기반 정수 리터럴이 필요합니다. 계산한 위치는 배열.조회를 쓰세요.");
        e->length=offset;
        return e->type=item;
    }
    if(e->kind==EX_CHANNEL) {
        int op=e->slot;
        Type a=e->left?check_expr_as(e->left,env,depth+1,0):e->annotation;
        Family family=types[a].family;
        Type item=types[a].first, value=TY_BOOLEAN;
        if(op==CH_CODE) {
            if(family!=F_CHANNEL_ERROR) om_fail("E_CHANNEL_TYPE","연결 오류값이 필요합니다.");
            return e->type=TY_TEXT;
        }
        if(op<=CH_DIRECT) {
            if(!channel_element(a)) om_fail("E_CHANNEL_TYPE","항목의 최대 크기가 정해진 자료형을 사용하세요.");
            value=compound_type(F_CHANNEL_RX,a,0);
        } else {
            if(op==CH_CLOSE?!channel_end(family):family!=(op==CH_SEND?F_CHANNEL_TX:F_CHANNEL_RX))
                om_fail("E_CHANNEL_TYPE","이 연산에 맞는 송신끝 또는 수신끝을 사용하세요.");
            if(op==CH_SENDER) return e->type=compound_type(F_CHANNEL_TX,item,0);
            if(op==CH_SEND&&check_expr_as(e->right,env,depth+1,item)!=item)
                om_fail("E_CHANNEL_TYPE","보내는 값의 종류가 연결 항목과 다릅니다.");
            if(op==CH_RECEIVE||op==CH_RECOVER) value=item;
        }
        return e->type=compound_type(F_RESULT,value,compound_type(F_CHANNEL_ERROR,0,0));
    }
    if(e->kind==EX_FILE_RECEIVE||e->kind==EX_FILE_MOVE) {
        Type receiver=compound_type(F_FILE_RECEIVER,0,0),error=compound_type(F_FILE_ERROR,0,0);
        Type result=receiver;
        if(e->kind==EX_FILE_MOVE) {
            result=compound_type(F_FILE_READER,0,0);
            require_type(result,check_expr_as(e->left,env,depth+1,0));
            require_type(receiver,check_expr_as(e->right,env,depth+1,0));
        }
        return e->type=compound_type(F_RESULT,result,error);
    }
    if(e->kind==EX_FILE_CODE||e->kind==EX_FILE_OS_CODE) {
        Type err=check_expr_as(e->left,env,depth+1,0);
        if(types[err].family!=F_FILE_ERROR) om_fail("E_FILE_TYPE","파일 오류값이 필요합니다.");
        return e->type=e->kind==EX_FILE_CODE?TY_TEXT:compound_type(F_OPTION,TY_INTEGER,0);
    }
    if(e->kind==EX_TEXT_JOIN||e->kind==EX_TEXT_DECODE) {
        Type list=compound_type(F_LIST,e->kind==EX_TEXT_JOIN?TY_TEXT:TY_INTEGER,0);
        require_type(list,check_expr_as(e->left,env,depth+1,list));
        return e->type=e->kind==EX_TEXT_JOIN?TY_TEXT:compound_type(F_RESULT,TY_TEXT,TY_TEXT);
    }
    if(e->kind==EX_TEXT_LENGTH||e->kind==EX_TEXT_AT) {
        require_type(TY_TEXT,check_expr_as(e->left,env,depth+1,0));
        if(e->kind==EX_TEXT_LENGTH) return e->type=TY_INTEGER;
        require_type(TY_INTEGER,check_expr_as(e->right,env,depth+1,0));
        return e->type=compound_type(F_OPTION,TY_INTEGER,0);
    }
    if(e->kind==EX_CHUNK_LENGTH||e->kind==EX_CHUNK_AT) {
        require_type(compound_type(F_FILE_CHUNK,0,0),check_expr_as(e->left,env,depth+1,0));
        if(e->kind==EX_CHUNK_LENGTH) return e->type=TY_INTEGER;
        require_type(TY_INTEGER,check_expr_as(e->right,env,depth+1,0));
        return e->type=compound_type(F_OPTION,TY_INTEGER,0);
    }
    if(e->kind==EX_FILE_OPEN||e->kind==EX_FILE_BYTE||e->kind==EX_FILE_CHUNK) {
        Type input=check_expr_as(e->left,env,depth+1,0);
        int opening=e->kind==EX_FILE_OPEN;
        if(types[input].family!=(opening?F_FILE_SOURCE:F_FILE_READER))
            om_fail("E_FILE_TYPE","읽기열기에는 파일 읽기권한, 바이트읽기에는 열린 읽기표가 필요합니다.");
        Type err=compound_type(F_FILE_ERROR,0,0);
        if(opening) {
            Type reason=compound_type(F_TASK_REASON,err,0);
            (void)compound_type(F_RESULT,TY_BOOLEAN,reason);
            return e->type=compound_type(F_RESULT,compound_type(F_FILE_READER,0,0),err);
        }
        require_type(TY_INTEGER,check_expr_as(e->right,env,depth+1,0));
        Type item=e->kind==EX_FILE_CHUNK?compound_type(F_FILE_CHUNK,0,0):TY_INTEGER;
        return e->type=compound_type(F_RESULT,compound_type(F_OPTION,item,0),err);
    }
    if(e->kind>=EX_START&&e->kind<=EX_IS_CLEANUP) {
        Type argument=check_expr_as(e->left,env,depth+1,0);
        if(e->kind==EX_START||e->kind==EX_SCOPE||e->kind==EX_CLEANUP) {
            if(e->left->kind!=EX_CALL||types[argument].family!=F_RESULT)
                om_fail("E_TASK_TYPE","시작에는 결과를 반환하는 함수 호출이 필요합니다.");
            if(e->right) require_type(TY_INTEGER,check_expr_as(e->right,env,depth+1,0));
            Type ticket=compound_type(F_TASK,types[argument].first,types[argument].second);
            Type reason=compound_type(F_TASK_REASON,types[argument].second,0);
            (void)compound_type(F_RESULT,types[argument].first,reason);
            if(e->kind==EX_CLEANUP&&carries_result(types[argument].first))
                om_fail("E_UNHANDLED","정리 함수의 성공값에 처리할 결과를 남길 수 없습니다.");
            Type accepted=e->kind==EX_CLEANUP?TY_BOOLEAN:ticket;
            return e->type=compound_type(F_RESULT,accepted,compound_type(F_START_ERROR,0,0));
        }
        if(e->kind==EX_ISSUES) {
            if(types[argument].family!=F_TASK&&types[argument].family!=F_ISSUE)
                om_fail("E_TASK_TYPE","문제목록에는 작업표나 하위 작업문제가 필요합니다.");
            Type list=compound_type(F_LIST,compound_type(F_ISSUE,0,0),0);
            return e->type=compound_type(F_OPTION,list,0);
        }
        if(e->kind==EX_ISSUE_ID||e->kind==EX_REASON||e->kind==EX_IS_CLEANUP) {
            if(types[argument].family!=F_ISSUE) om_fail("E_TASK_TYPE","작업문제가 필요합니다.");
            if(e->kind==EX_ISSUE_ID) return e->type=TY_INTEGER;
            if(e->kind==EX_IS_CLEANUP) return e->type=TY_BOOLEAN;
            return e->type=compound_type(F_OPTION,compound_type(F_TASK_REASON,e->annotation,0),0);
        }
        if(e->kind==EX_CANCELLED||e->kind==EX_CHILD_FAILED) {
            if(types[argument].family!=F_STOP_REASON) om_fail("E_TASK_TYPE","중단의 종류를 확인할 때는 작업 중단사유를 넣으세요.");
            return e->type=TY_BOOLEAN;
        }
        if(types[argument].family!=F_TASK) om_fail("E_TASK_TYPE","기다림과 취소요청에는 작업표가 필요합니다.");
        if(e->kind==EX_CANCEL) return e->type=TY_BOOLEAN;
        return e->type=compound_type(F_RESULT,types[argument].first,compound_type(F_TASK_REASON,types[argument].second,0));
    }
    current_line=e->line;
    if(e->kind==EX_REF||e->kind==EX_CALL) resolve_short_form(e,env);
    contextual_fixed(e,expected);
    if(e->kind==EX_FIXED) {
        if(bit_arity(e->name)) {
            Type a=check_expr(e->left,env,depth+1);
            Type b=e->right?check_expr(e->right,env,depth+1):TY_NONE;
#ifdef OMNIS_BOOTSTRAP_BIND
            if(width_contracts) return e->type=checked_bits(e,a,b);
#endif
            return e->type=bit_type(e,a,b);
        }
        Type dst=e->annotation;
        enum { CONVERSION_PLAIN, CONVERSION_LITERAL, CONVERSION_CHECKED } form=CONVERSION_PLAIN;
        if(e->right) {
            require_type(dst,check_expr_as(e->left,env,depth+1,dst));
            require_type(dst,check_expr_as(e->right,env,depth+1,dst));
        } else {
            Type input=check_expr(e->left,env,depth+1);
#ifdef OMNIS_BOOTSTRAP_BIND
            if(width_contracts) {
                ++conversion_checks;
                switch(om_fixed_conversion(e->name,width_family(input))) {
                    case OM_CONVERT_INVALID: om_fail("E_TYPE","정수 사이에서만 폭을 바꿀 수 있습니다.");
                    case OM_CONVERT_LITERAL: form=CONVERSION_LITERAL; break;
                    case OM_CONVERT_CHECKED: form=CONVERSION_CHECKED; break;
                    case OM_CONVERT_TARGET: break;
                }
            } else
#endif
            {
                if(!fixed(input)&&(input!=TY_INTEGER||equal(e->name,"widen")))
                    om_fail("E_TYPE","정수 사이에서만 폭을 바꿀 수 있습니다.");
                if(equal(e->name,"of")) form=CONVERSION_LITERAL;
                else if(equal(e->name,"checked")) form=CONVERSION_CHECKED;
            }
            if(form==CONVERSION_LITERAL) {
#ifdef OMNIS_BOOTSTRAP_BIND
                if(width_contracts) checked_fixed_literal(e->left,dst); else
#endif
                fixed_literal(e->left,dst);
                if(dst==expected&&e->literal_head) {
                    Token *tokens=e->literal_head; int k=e->slot;
                    for(int j=0;j<k;j++) tokens[j].inferable=1;
                    /* Leave grouping around a sign or nested expression. */
                    if(tokens[k+1].kind==T_NUMBER&&punctuation(tokens+k+2,")"))
                        tokens[k].inferable=tokens[k+2].inferable=1;
                }
            }
        }
        return e->type=form==CONVERSION_CHECKED?compound_type(F_RESULT,dst,TY_TEXT):dst;
    }
    if(e->kind==EX_VALUE) return e->type=e->value.type;
    if(e->kind==EX_LIST) return e->type=check_list(e,env,depth,expected);
    if(e->kind==EX_RECORD||e->kind==EX_COPY) {
        Node *record=e->ref.declaration;
        if(e->kind==EX_COPY) {
            Type base=check_expr(e->left,env,depth+1);
            if(types[base].family!=F_RECORD) om_fail("E_TYPE","묶음.복사의 첫 인자는 묶음 값이어야 합니다.");
            record=record_decls[base];
        }
        unsigned char *seen=om_alloc((size_t)record->slot+1);
        for(int i=0;i<e->argc;++i) {
            if(!e->arguments[i].name) require_assignment(0,NULL,0,0);
            Node *f=record_field(record,e->arguments[i].name,&e->arguments[i].site);
            require_assignment(0,f,1,seen[f->slot]);
            seen[f->slot]=1; e->arguments[i].slot=f->slot;
            require_type(f->declared,check_expr_as(e->arguments[i].value,env,depth+1,f->declared));
        }
        require_completion(record,e->kind==EX_COPY,seen);
        return e->type=record->record_type;
    }
    if(e->kind==EX_FIELD) {
        Type subject=check_expr(e->left,env,depth+1);
        if(types[subject].family!=F_RECORD) om_fail("E_TYPE","칸을 읽으려면 묶음 값이 필요합니다.");
        Node *f=record_field(record_decls[subject],e->name,&e->ref);
        e->slot=f->slot; return e->type=f->declared;
    }
    if(e->kind==EX_LENGTH||e->kind==EX_AT||e->kind==EX_APPEND||e->kind==EX_REPLACE) {
        Type hint=TY_NONE;
        Expr *item=e->kind==EX_REPLACE?e->elements:e->right;
        if(e->kind!=EX_LENGTH) switch(context_source(e,expected)) {
            case OM_OPTION_ELEMENT:
                if(e->kind!=EX_AT||types[expected].family!=F_OPTION) invalid_context();
                hint=compound_type(F_LIST,types[expected].first,TY_NONE);
                note_context(e,expected,"option-element"); break;
            case OM_OPTION_LIST:
                if(e->kind!=EX_REPLACE||types[expected].family!=F_OPTION||types[types[expected].first].family!=F_LIST) invalid_context();
                hint=types[expected].first; note_context(e,expected,"option-list"); break;
            case OM_EXPECTED:
                if(e->kind!=EX_APPEND||types[expected].family!=F_LIST) invalid_context();
                hint=expected; note_context(e,expected,"expected"); break;
            case OM_ITEM_OR_COLLECTION:
                if(e->kind!=EX_APPEND && e->kind!=EX_REPLACE) invalid_context();
                if(needs_context(e->left,env,depth+1)) {
                    hint=compound_type(F_LIST,check_expr(item,env,depth+1),TY_NONE);
                    note_context(e,expected,"item");
                } else { note_context(e,expected,"collection"); }
                break;
            case OM_COLLECTION: note_context(e,expected,"collection"); break;
            default: invalid_context();
        }
        Type list=check_expr_as(e->left,env,depth+1,hint);
        if(types[list].family!=F_LIST) om_fail("E_TYPE","목록 값이 필요합니다.");
        if(e->kind==EX_LENGTH) return e->type=TY_INTEGER;
        Type element=types[list].first;
        if(e->kind==EX_AT) {
            require_type(TY_INTEGER,check_expr(e->right,env,depth+1));
            return e->type=compound_type(F_OPTION,element,TY_NONE);
        }
        if(e->kind==EX_REPLACE) require_type(TY_INTEGER,check_expr(e->right,env,depth+1));
        require_type(element,item->type?item->type:check_expr_as(item,env,depth+1,element));
        return e->type=e->kind==EX_REPLACE?compound_type(F_OPTION,list,TY_NONE):list;
    }
    if(e->kind==EX_VARIANT) {
        Family family=variants[e->tag].family;
        Type type=TY_NONE;
        switch(context_source(e,expected)) {
            case OM_ANNOTATION:
                if(!e->annotation||types[e->annotation].family!=family) invalid_context();
                type=e->annotation; note_context(e,expected,"annotation"); break;
            case OM_EXPECTED:
                if(!expected||types[expected].family!=family) invalid_context();
                type=expected; note_context(e,expected,"expected"); break;
            case OM_PAYLOAD:
                if((e->tag!=V_SOME&&e->tag!=V_CONFIRMED)||!e->left) invalid_context();
                note_context(e,expected,"payload"); break;
            case OM_MISSING: om_fail("E_TYPE","갈래의 전체 자료형이 필요합니다. 선언에 종류를 쓰거나 값 앞에 종류를 붙이세요.");
            default: invalid_context();
        }
        if(type) {
            Type payload=payload_type(type,e->tag);
            if(payload) require_type(payload,check_expr_as(e->left,env,depth+1,payload));
        } else {
            type=compound_type(family,check_expr(e->left,env,depth+1),TY_NONE);
        }
        return e->type=type;
    }
    if(e->kind==EX_REF) { Binding *b=lookup(env,e->name,&e->ref,0); e->slot=b->slot; return e->type=b->type; }
    if(e->kind==EX_PROPAGATE) {
        Type enclosing=env->fn->result;
        if(types[enclosing].family!=F_RESULT) om_fail("E_TYPE","전파를 사용하는 함수는 결과를 반환해야 합니다.");
        Type hint=expected?compound_type(F_RESULT,expected,types[enclosing].second):TY_NONE;
        Type operand=check_expr_as(e->left,env,depth+1,hint);
        if(types[operand].family!=F_RESULT||types[operand].second!=types[enclosing].second)
            om_fail("E_TYPE","전파할 결과의 실패 종류가 함수의 실패 종류와 일치해야 합니다.");
        return e->type=types[operand].first;
    }
    if(e->kind==EX_CALL) {
        Node *owner=env->fn->node;
        e->fn=function_index(e->name,e->ref.id,e->qualifier?e->qualifier:owner->module,owner->unit);
        Function *f=&functions[e->fn];
        check_access(owner,f->node);
        e->ref.declaration=f->node;
        require_arity(f,e->argc);
        unsigned seen=0;
        for(int i=0;i<e->argc;++i) {
            int dest=argument_slot(f,&e->arguments[i]);
            require_assignment(1,f->inputs[dest],e->arguments[i].name!=NULL,!!(seen&(1u<<dest)));
            seen|=1u<<dest; e->arguments[i].slot=dest; e->arguments[i].site.declaration=f->inputs[dest];
            Type input=f->inputs[dest]->declared;
            require_type(input,check_expr_as(e->arguments[i].value,env,depth+1,input));
        }
        return e->type=f->result;
    }
    Type a=check_expr(e->left,env,depth+1); current_line=e->line;
#ifdef OMNIS_BOOTSTRAP_BIND
    if(operator_contracts) return e->type=checked_operator(e,env,depth,a);
#endif
    if(e->kind==EX_UNARY) {
        if(equal(e->name,"not")) { require_type(TY_LOGIC,a); return e->type=a; }
        if(fixed(a)) return e->type=equal(e->name,"-")?compound_type(F_RESULT,a,TY_TEXT):a;
        if(!numeric(a)) om_fail("E_TYPE","부호는 수에 붙입니다.");
        return e->type=a;
    }
    Type b=check_expr_as(e->right,env,depth+1,fixed(a)?a:TY_NONE); current_line=e->line;
    if(fixed(b)&&a==TY_INTEGER) a=check_expr_as(e->left,env,depth+1,b);
    if(fixed(a)||fixed(b)) {
        if(a!=b) om_fail("E_TYPE","폭과 부호를 맞추거나 정수.넓히기로 변환하세요.");
        if(e->kind==EX_BINARY&&fixed_math(e->name)) return e->type=compound_type(F_RESULT,a,TY_TEXT);
        if(e->kind==EX_BINARY&&precedence(e->name)==30) return e->type=TY_BOOLEAN;
        om_fail("E_TYPE","고정 폭 정수에는 합·차·곱과 비교를 사용할 수 있습니다.");
    }
    if(e->kind==EX_STRUCTURE_EQUAL) {
        if(types[a].family!=F_OBSERVATION||a!=b) om_fail("E_TYPE","구조같음에는 같은 종류의 관측 값 두 개가 필요합니다.");
        return e->type=TY_BOOLEAN;
    }
    int prec=precedence(e->name);
    if(prec==10||prec==20) { require_type(TY_LOGIC,a); require_type(TY_LOGIC,b); return e->type=(a==TY_LOGIC||b==TY_LOGIC)?TY_LOGIC:TY_BOOLEAN; }
    if(prec==30) {
        if(!(numeric(a)&&numeric(b)) && !((a==b||(truth_type(a)&&truth_type(b)))&&(equal(e->name,"=")||equal(e->name,"!="))))
            om_fail("E_TYPE","이 두 종류는 해당 방식으로 비교할 수 없습니다.");
        return e->type=(equality_may_be_unknown(a)||equality_may_be_unknown(b))?TY_LOGIC:TY_BOOLEAN;
    }
    if(!numeric(a)||!numeric(b)) om_fail("E_TYPE","산술 연산에는 수가 필요합니다.");
    if(equal(e->name,"%")) { require_type(TY_INTEGER,a); require_type(TY_INTEGER,b); return e->type=TY_INTEGER; }
    if(equal(e->name,"^")) {
        require_type(TY_INTEGER,b);
        /* A runtime exponent may be negative, so its result type is rational. */
        if(a==TY_INTEGER && e->right->kind==EX_VALUE && e->right->value.number.sign>=0) return e->type=TY_INTEGER;
        return e->type=TY_RATIONAL;
    }
    return e->type=(equal(e->name,"/")||a==TY_RATIONAL||b==TY_RATIONAL)?TY_RATIONAL:TY_INTEGER;
}
static int check_body(Node *n,Environment *env);
/* An opt-in editor query snapshots the same lexical bindings the type checker
   will use in this statement, before an initializer introduces its own name. */
static const char *context_selector;
static Binding *context_bindings;
static int context_count;
#include "case_plans.inc"
static int check_match(Node *n,Environment *env) {
    Type subject=check_expr(n->expr,env,0);
    if((types[subject].family<F_OPTION||types[subject].family>F_RESULT)&&types[subject].family!=F_TASK_REASON) om_fail("E_TYPE","대조할 선택·관측·결과 값이 필요합니다.");
    n->cases=om_alloc(sizeof(*n->cases));
    int saved=env->count,all_return=1;
    for(Node *b=n->child;b;b=b->next) {
        location(b);
        if(b->kind!=K_CASE) om_fail("E_PATTERN","대조의 자식은 경우여야 합니다.");
        register_pattern(b,n->cases,subject,env);
        if(!check_body(b->child,env)) all_return=0;
        env->count=saved;
    }
    location(n);
    require_coverage(n->cases,subject);
    return all_return;
}
#include "control_paths.inc"
static Node *enclosing_loop(Node *node) {
    for(Node *p=node->parent;p;p=p->parent) if(p->kind==K_LOOP) return p;
    return NULL;
}
static void resolve_jump(Node *n) {
    Node *target=enclosing_loop(n);
    while(target) {
        if(n->target_site.id ? target->id && equal(target->id,n->target_site.id) :
           !n->target || equal(n->target,target->path_text)) break;
        target=enclosing_loop(target);
    }
    if(!target) om_fail("E_LOOP","중단·건너뜀 대상은 이 문장을 감싸는 반복이어야 합니다.");
    n->target_site.declaration=target;
    if(n->kind==K_BREAK) target->has_break=1; else target->has_continue=1;
}
static int check_body(Node *n,Environment *env) {
    int ended=0;
    for(;n;n=n->next) {
        location(n);
#ifdef OMNIS_BOOTSTRAP_NATIVE
        env->site=n;
#endif
        if(context_selector&&!n->unit&&(equal(context_selector,n->path_text)||(n->id&&!_stricmp(context_selector,n->id)))) {
            context_count=env->count;
            context_bindings=om_alloc(sizeof(Binding)*(size_t)(context_count+1));
            memcpy(context_bindings,env->bindings,sizeof(Binding)*(size_t)context_count);
        }
        if(ended) (void)closes_statement(n,1,0);
        int open=0;
        if(n->kind!=K_IF && n->kind!=K_MATCH && n->kind!=K_LOOP && n->child) om_fail("E_STRUCTURE","이 문장은 자식을 가질 수 없습니다.");
        switch(n->kind) {
            case K_CONST: case K_VAR: {
                Type t=check_expr_as(n->expr,env,0,n->declared);
                if(n->declared) { require_type(n->declared,t); t=n->declared; }
                bind(env,n,t,n->kind==K_VAR); break;
            }
            case K_SET: {
                Binding *b=lookup(env,n->target,&n->target_site,1);
                n->slot=b->slot; n->declared=b->type;
                require_type(b->type,check_expr_as(n->expr,env,0,b->type)); break;
            }
            case K_RETURN: require_type(env->fn->result,check_expr_as(n->expr,env,0,env->fn->result)); break;
            case K_MATCH: open=!check_match(n,env); break;
            case K_BREAK: case K_CONTINUE: resolve_jump(n); break;
            case K_LOOP: {
                int saved=env->count;
                n->has_break=n->has_continue=0;
                if(n->mode==LOOP_EACH) {
                    Type list=check_expr(n->expr,env,0);
                    if(!sequence_type(list)) om_fail("E_TYPE","각각 반복에는 목록 또는 배열이 필요합니다.");
                    bind(env,n,types[list].first,0);
                } else if(n->mode!=LOOP_FOREVER) {
                    require_type(n->mode==LOOP_TIMES?TY_INTEGER:TY_BOOLEAN,check_expr(n->expr,env,0));
                }
                int body_returns=check_body(n->child,env); env->count=saved;
                open=!closes_loop(n,body_returns);
                break;
            }
            case K_CALL: {
                if(n->expr->kind!=EX_CALL) om_fail("E_STRUCTURE","호출 문장에는 함수 호출식이 필요합니다.");
                Type output=check_expr(n->expr,env,0);
                if(n->expr->kind!=EX_CALL) om_fail("E_STRUCTURE","전파한 성공값의 사용 위치를 지정하세요.");
                if(carries_result(output))
                    om_fail("E_UNHANDLED","성공·실패 결과를 반환하거나 대조에서 처리하세요.");
                break;
            }
            case K_IF: {
                Type condition=check_expr(n->expr,env,0); require_type(TY_LOGIC,condition);
                require_arms(n,condition==TY_LOGIC);
                int saved=env->count;
                for(Node *b=n->child;b;b=b->next) {
                    if(!check_body(b->child,env)) open=1;
                    env->count=saved;
                }
                break;
            }
            default: om_fail("E_STRUCTURE","함수 본문에서 사용할 수 없는 문장입니다.");
        }
        ended=closes_statement(n,0,open);
    }
    return ended;
}
static Node *body_start(Function *f) {
    Node *n=f->node->child;
    while(n&&(n->kind==K_INPUT||n->kind==K_OUTPUT)) n=n->next;
    return n;
}
#include "result_flow.inc"
static void check_document(void) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    begin_root_check();
#endif
    prepare_record_types();
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(rejected_source) {
        source_name=rejected_source; current_path="-"; current_line=rejected_layout.line;
        om_fail(rejected_layout.code,"원문 판독기가 바이트 %d에서 문장 구조를 거부했습니다.",rejected_layout.offset);
    }
    if(rejected_word) {
        location(rejected_word);
        current_line+=word_failure.error_line-1;
        om_fail(word_failure.error,"옴니스가 문장의 낱말, 선언 이름 또는 속성을 거부했습니다.");
    }
#endif
    for(int i=0;i<node_count;++i) if(nodes[i]->id) {
        location(nodes[i]);
        for(int j=0;j<i;++j) if(nodes[j]->id && equal(nodes[i]->id,nodes[j]->id))
            om_fail("E_ID","문장 고정 번호가 중복됩니다: %s",nodes[i]->id);
    }
    for(Node *n=roots;n;n=n->next) {
        location(n);
        if(n->kind==K_RECORD) continue;
        if(n->kind!=K_FUNCTION) om_fail("E_STRUCTURE","최상위 문장은 함수 또는 묶음이어야 합니다.");
        if(find_record(n->name,NULL,n->module,n->unit)) om_fail("E_NAME","함수와 묶음의 이름이 겹칩니다: %s",n->name);
        if(has_own_function(n,n->name)) om_fail("E_NAME","함수 이름이 중복됩니다: %s",n->name);
        Function *f=&functions[function_count++]; f->node=n; f->name=n->name;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        if(indexed_roots) index_root(&function_roots,n,function_count-1);
#endif
        int stage=0;
        for(Node *c=n->child;c;c=c->next) {
            location(c);
            if(c->kind==K_INPUT||c->kind==K_OUTPUT) check_type_access(n,c->declared,1);
            if(c->kind==K_INPUT) {
                if(stage) om_fail("E_STRUCTURE","입력 선언은 출력과 본문보다 앞에 있어야 합니다.");
                if(c->child) om_fail("E_STRUCTURE","입력에 자식을 둘 수 없습니다.");
                if(f->params==MAX_PARAMS) om_fail("E_RESOURCE","함수 입력 한도를 넘었습니다.");
                f->inputs[f->params++]=c;
            } else if(c->kind==K_OUTPUT) {
                if(stage||c->child) om_fail("E_STRUCTURE","출력은 본문 앞에 한 번 선언합니다.");
                stage=1; f->result=c->declared;
            } else {
                if(!stage) om_fail("E_STRUCTURE","본문 앞에 출력 종류가 필요합니다."); stage=2;
            }
        }
        location(n); if(!f->result) om_fail("E_STRUCTURE","함수의 출력 종류가 필요합니다.");
    }
    if(!roots) om_fail("E_STRUCTURE","문서에 선언이 없습니다.");
#ifdef OMNIS_BOOTSTRAP_NATIVE
    begin_member_check();
    begin_fill_check();
    begin_path_check();
    begin_case_check();
    begin_result_check();
    begin_collection_check();
    begin_record_results();
    begin_stages();
#endif
    for(int i=0;i<function_count;++i) {
        Function *f=&functions[i]; Environment env={0}; env.fn=f;
        for(int j=0;j<f->params;++j) { location(f->inputs[j]); bind(&env,f->inputs[j],f->inputs[j]->declared,0); }
        if(!check_body(body_start(f),&env)) { location(f->node); om_fail("E_RETURN","모든 경로에서 값을 반환해야 합니다."); }
        check_result_flow(f);
    }
#ifdef OMNIS_BOOTSTRAP_NATIVE
    stage_enabled=split_enabled=collections_enabled=results_enabled=cases_enabled=path_enabled=planned_fills=indexed_members=indexed_roots=0;
#endif
}
#include "gc.inc"
typedef struct { Value *slots; int depth; Type result_type; int propagating; Value failure; Node *jump; } Frame;
static Value eval(Expr *e,Frame *frame,int depth);
static Value run_function(int index,Value *arguments,int depth);
static int run_body(Node *n,Frame *frame,Value *result) {
    for(;n;n=n->next) {
        location(n); om_tick();
        gc_safe();
        switch(n->kind) {
            case K_CONST: case K_VAR: case K_SET: {
                Value next=eval(n->expr,frame,0);
                if(frame->propagating) return 1;
                frame->slots[n->slot]=next; break;
            }
            case K_RETURN:
                *result=eval(n->expr,frame,0);
                if(!frame->propagating) current_line=n->expr->line;
                return 1;
            case K_CALL: (void)eval(n->expr,frame,0); if(frame->propagating) return 1; break;
            case K_BREAK: case K_CONTINUE: frame->jump=n; return 1;
            case K_LOOP: {
                Value header={0}; unsigned remaining=0;
                if(n->mode==LOOP_EACH||n->mode==LOOP_TIMES) {
                    header=eval(n->expr,frame,0); if(frame->propagating) return 1;
                    if(n->mode==LOOP_EACH) remaining=header.length;
                    else {
                        if(header.number.sign<0) om_fail("E_DOMAIN","반복 횟수는 0 이상이어야 합니다.");
                        if(!num_bounded_unsigned(header.number,UINT_MAX,&remaining)) remaining=UINT_MAX;
                    }
                }
                GcRoot loop;
                gc_push(&loop,&header,1);
                for(unsigned index=0;;++index) {
                    location(n); om_tick(); gc_safe();
                    if(n->mode==LOOP_EACH||n->mode==LOOP_TIMES) {
                        if(index==remaining) break;
                        if(n->mode==LOOP_EACH) frame->slots[n->slot]=SEED_LIST_ITEM(header,index);
                    } else if(n->mode==LOOP_WHILE) {
                        Value test=eval(n->expr,frame,0);
                        if(frame->propagating) { gc_pop(&loop); return 1; }
                        if(!test.boolean) break;
                    }
                    if(run_body(n->child,frame,result)) {
                        Node *jump=frame->jump;
                        if(!jump||jump->target_site.declaration!=n) { gc_pop(&loop); return 1; }
                        frame->jump=NULL;
                        if(jump->kind==K_BREAK) break;
                    }
                }
                gc_pop(&loop);
                break;
            }
            case K_MATCH: {
                Value subject=eval(n->expr,frame,0);
                if(frame->propagating) return 1;
                Value *part=&subject;
                CaseTree *tree=n->cases;
                while(!tree->branch) {
                    if(!part||!part->tag) om_fail("E_INTERNAL","대조 대상의 갈래가 없습니다.");
                    tree=tree->side[variants[part->tag].side];
                    if(part->inline_type) { subject=unwrap(*part); part=&subject; }
                    else part=part->payload;
                }
                if(tree->branch->name) {
                    if(!part) om_fail("E_INTERNAL","경우에 연결할 값이 없습니다.");
                    frame->slots[tree->branch->slot]=*part;
                }
                if(run_body(tree->branch->child,frame,result)) return 1;
                break;
            }
            case K_IF: {
                Value condition=eval(n->expr,frame,0);
                if(frame->propagating) return 1;
                Kind selected=condition.boolean==LOGIC_UNKNOWN?K_UNKNOWN:condition.boolean?K_THEN:K_ELSE;
                for(Node *b=n->child;b;b=b->next) if(b->kind==selected)
                    if(run_body(b->child,frame,result)) return 1;
                break;
            }
            default: om_fail("E_INTERNAL","검사되지 않은 본문입니다.");
        }
    }
    return 0;
}
static Value run_function(int index,Value *arguments,int depth) {
    if(depth>MAX_DEPTH) om_fail("E_RESOURCE","함수 호출 깊이 한도(64)를 넘었습니다.");
    Function *f=&functions[index];
    Frame frame={.slots=om_alloc((size_t)(f->slots?f->slots:1)*sizeof(Value)),.depth=depth,.result_type=f->result};
    for(int i=0;i<f->params;++i) frame.slots[f->inputs[i]->slot]=arguments[i];
    GcRoot locals;
    gc_push(&locals,frame.slots,f->slots);
    Value result={0};
    if(!run_body(body_start(f),&frame,&result)) om_fail("E_INTERNAL","반환 경로 검사에 실패했습니다.");
    gc_pop(&locals);
    if(frame.propagating) return frame.failure;
    result.type=f->result; return result;
}
static int compare_values(Value a,Value b,int depth) {
    if(depth>128) om_fail("E_RESOURCE","값 비교의 중첩 한도를 넘었습니다.");
    if(sequence_type(a.type)||types[a.type].family==F_RECORD) {
        if(a.length!=b.length) return 1;
        for(unsigned i=0;i<a.length;++i) { om_tick(); if(compare_values(SEED_LIST_ITEM(a,i),SEED_LIST_ITEM(b,i),depth+1)) return 1; }
        return 0;
    }
    if(types[a.type].family) {
        if(types[a.type].family==F_FILE_CHUNK) return a.length!=b.length||memcmp(a.text,b.text,a.length)!=0;
        if(channel_end(types[a.type].family)) return a.payload!=b.payload;
        if(file_family(types[a.type].family)||types[a.type].family==F_CHANNEL_ERROR) return a.boolean!=b.boolean||a.length!=b.length;
        if(types[a.type].family==F_TASK||types[a.type].family==F_ISSUE) return a.payload!=b.payload;
        if(types[a.type].family==F_START_ERROR||types[a.type].family==F_STOP_REASON) return a.boolean-b.boolean;
        if(a.tag!=b.tag) return 1;
        if(a.tag==V_NONE) return 0;
        return compare_values(unwrap(a),unwrap(b),depth+1);
    }
    if(numeric(a.type)||machine_scalar(a.type)) return num_compare(a.number,b.number);
    if(a.type==TY_TEXT) {
        if(!a.text||!b.text) om_fail("E_INTERNAL","글자 값의 내부 상태가 올바르지 않습니다.");
        return strcmp(a.text,b.text);
    }
    return a.boolean-b.boolean;
}
static int target_equality(Value a,Value b,int depth) {
    if(depth>128) om_fail("E_RESOURCE","값 비교의 중첩 한도를 넘었습니다.");
    if(sequence_type(a.type)||types[a.type].family==F_RECORD) {
        if(a.length!=b.length) return LOGIC_FALSE;
        int result=LOGIC_TRUE;
        for(unsigned i=0;i<a.length;++i) {
            om_tick(); int same=target_equality(SEED_LIST_ITEM(a,i),SEED_LIST_ITEM(b,i),depth+1);
            if(same==LOGIC_FALSE) return LOGIC_FALSE;
            if(same==LOGIC_UNKNOWN) result=LOGIC_UNKNOWN;
        }
        return result;
    }
    if(types[a.type].family==F_OBSERVATION && (a.tag==V_UNCONFIRMED||b.tag==V_UNCONFIRMED))
        return LOGIC_UNKNOWN;
    if(types[a.type].family) {
        if(types[a.type].family>=F_CHANNEL_RX||file_family(types[a.type].family)||types[a.type].family==F_TASK||types[a.type].family==F_ISSUE||types[a.type].family==F_START_ERROR||types[a.type].family==F_STOP_REASON)
            return compare_values(a,b,depth)==0;
        if(a.tag!=b.tag) return LOGIC_FALSE;
        if(a.tag==V_NONE) return LOGIC_TRUE;
        return target_equality(unwrap(a),unwrap(b),depth+1);
    }
    if(truth_type(a.type) && (a.boolean==LOGIC_UNKNOWN||b.boolean==LOGIC_UNKNOWN)) return LOGIC_UNKNOWN;
    return compare_values(a,b,depth)==0;
}
/* Callers root all operands across allocation. Copy precisely the visible
   prefix: another list may have subsequently appended to the same storage. */
static Value replace_list(Type option,Value list,unsigned position,Value item) {
    if(!position) return (Value){.type=option,.tag=V_NONE};
#ifdef OMNIS_SEED_PAGES
    if(uses_pages(list)) {
        if(page_reserve(list)>available_bytes()) {
            GcRoot keep,add;
            gc_push(&keep,&list,1); gc_push(&add,&item,1);
            gc_collect(); gc_pop(&add); gc_pop(&keep);
        }
        Value next=page_change(list,position-1,item);
        return (Value){.type=option,.inline_type=list.type,.tag=V_SOME,
                       .storage=next.storage,.length=next.length};
    }
#endif
#ifdef OMNIS_SEED_PACKED
    int32_t n;
    item.type=types[list.type].first;
    int pack=list.storage->packed&&dense_value(item,&n);
    size_t bytes=(size_t)list.length*(pack?sizeof(int32_t):sizeof(Value));
#else
    size_t bytes=(size_t)list.length*sizeof(Value);
#endif
    if(bytes+sizeof(Allocation)+sizeof(ListStorage)>available_bytes()) gc_collect();
#ifdef OMNIS_SEED_PACKED
    ListStorage *copy=list_clone(list,list.length,list.length,pack);
    if(pack) dense_put(copy,position-1,n);
    else copy->items[position-1]=item;
#else
    ListStorage *copy=list_storage(list.length,list.length);
    memcpy(copy->items,list.storage->items,bytes);
    copy->used=list.length;
    item.type=types[list.type].first;
    copy->items[position-1]=item;
#endif
    return (Value){.type=option,.inline_type=list.type,.tag=V_SOME,.storage=copy,.length=list.length};
}
static unsigned list_position(Value list,Value index) {
    unsigned position=0;
    return num_bounded_unsigned(index.number,list.length,&position)?position:0;
}
static Value some_item(Type option,Value item) {
    /* Never borrow an interior pointer into storage that can later be freed. */
    if(!item.tag) {
        item.inline_type=item.type; item.type=option; item.tag=V_SOME; return item;
    }
    Value result={.type=option,.tag=V_SOME,.payload=om_alloc(sizeof(Value))};
    *result.payload=item; return result;
}
static Value array_value(ArrayOp op,Type t,Value a,unsigned offset) {
    if(op==ARR_LENGTH) return (Value){.type=t,.number={.word=1,.sign=a.length!=0,.n=a.length,.d=1}};
    if(op==ARR_GET) return a.storage->items[offset];
    if(op==ARR_TO) { a.type=t; return a; }
    if(op==ARR_FROM&&a.length==array_lengths[types[t].first]) {
        a.type=types[t].first; return some_item(t,a);
    }
    if(op==ARR_AT&&offset<a.length) return some_item(t,a.storage->items[offset]);
    return (Value){.type=t,.tag=V_NONE};
}
static unsigned array_offset(Value source,Value index) {
    unsigned offset;
    return source.length&&num_bounded_unsigned(index.number,source.length-1,&offset)?offset:source.length;
}
/* Text has no embedded NUL. Literals, input rows and OBC constants cache
   their byte size; small host-created messages can omit the cache. */
static unsigned text_bytes(Value text) {
    return text.length?text.length:(unsigned)strlen(text.text);
}
/* Join immutable values once. The sum cannot silently wrap or be truncated.
   A decoded byte list must meet the same NUL-free UTF-8 invariant as literals. */
static Value text_join(Value list) {
    size_t total=0;
    for(unsigned i=0;i<list.length;++i) {
        unsigned n=text_bytes(SEED_LIST_ITEM(list,i));
        if(n>=MEMORY_LIMIT-total) om_fail("E_RESOURCE","합친 글자가 실행기 메모리 한도를 넘습니다.");
        total+=n;
    }
    if(!total) return (Value){.type=TY_TEXT,.text=""};
    if(list.length==1) return SEED_LIST_ITEM(list,0);
    char *s=om_alloc(total+1),*dst=s;
    for(unsigned i=0;i<list.length;++i) {
        Value v=SEED_LIST_ITEM(list,i); unsigned n=text_bytes(v);
        memcpy(dst,v.text,n); dst+=n;
    }
    return (Value){.type=TY_TEXT,.text=s,.length=(unsigned)total};
}
static Value text_decode(Type result,Value list) {
    char *s=om_alloc((size_t)list.length+1);
    for(unsigned i=0;i<list.length;++i) {
        unsigned part;
        if(!num_bounded_unsigned(SEED_LIST_ITEM(list,i).number,255,&part))
            return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_BYTE_RANGE"};
        if(!part) return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_TEXT_NUL"};
        s[i]=(char)part;
    }
    if(list.length&&!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,(int)list.length,NULL,0))
        return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_UTF8"};
    return (Value){.type=result,.tag=V_OK,.inline_type=TY_TEXT,.text=s,.length=list.length};
}
static Value binary_value(ExprKind kind,const char *op,Type type,Value a,Value b) {
    if(kind==EX_TEXT_AT) {
        unsigned size=text_bytes(a),offset;
        if(!size||!num_bounded_unsigned(b.number,size-1,&offset))
            return (Value){.type=type,.tag=V_NONE};
        unsigned byte=(unsigned char)a.text[offset];
        return some_item(type,(Value){.type=TY_INTEGER,.number={.word=1,.sign=byte!=0,.n=byte,.d=1}});
    }
    Value result={.type=type};
    if(kind==EX_FIXED&&bit_width(a.type)) return bit_binary(op,type,a,b);
    if(kind==EX_FIXED||(kind==EX_BINARY&&fixed(a.type)&&fixed_math(op)))
        return fixed_binary(op,type,a.number,b.number);
    if(kind==EX_STRUCTURE_EQUAL) { result.boolean=compare_values(a,b,0)==0; return result; }
    if(kind==EX_AT) {
        unsigned index=list_position(a,b);
        return index?some_item(type,SEED_LIST_ITEM(a,index-1)):(Value){.type=type,.tag=V_NONE};
    }
    if(kind==EX_APPEND) {
        /* A large copy may exhaust headroom before the next scheduled
           collection. Both operands, including a freshly computed element,
           must survive the retry. No other primitive collects mid-step. */
#ifdef OMNIS_SEED_PACKED
        int32_t n;
        int packed=a.storage&&a.storage->packed;
        int fits=packed&&dense_value(b,&n);
        size_t need=sizeof(Allocation)+sizeof(ListStorage)+((size_t)a.length+1)*(fits?sizeof(int32_t):sizeof(Value));
        if(
#ifdef OMNIS_SEED_PAGES
            uses_pages(a)?page_reserve(a)>available_bytes():
#endif
            (need>available_bytes()&&(!a.storage||a.storage->used!=a.length||
             a.storage->capacity==a.length||(packed&&!fits)))) {
#else
        size_t need=sizeof(Allocation)+sizeof(ListStorage)+((size_t)a.length+1)*sizeof(Value);
        if(need>available_bytes()&&(!a.storage||a.storage->used!=a.length||a.storage->capacity==a.length)) {
#endif
            GcRoot list,item;
            gc_push(&list,&a,1); gc_push(&item,&b,1);
            gc_collect();
            gc_pop(&item); gc_pop(&list);
        }
        return append_list(a,b);
    }
    int prec=precedence(op);
    if(prec==10||prec==20) {
        int decisive=prec==10?LOGIC_TRUE:LOGIC_FALSE;
        if(b.boolean==decisive) result.boolean=decisive;
        else result.boolean=a.boolean==LOGIC_UNKNOWN?LOGIC_UNKNOWN:b.boolean;
    }
    else if(prec==30) {
        if(equal(op,"=")||equal(op,"!=")) {
            int same=target_equality(a,b,0);
            result.boolean=equal(op,"=")||same==LOGIC_UNKNOWN?same:!same;
        } else {
            int c=compare_values(a,b,0);
            result.boolean=equal(op,"<")?c<0:equal(op,">")?c>0:equal(op,"<=")?c<=0:c>=0;
        }
    } else result.number=num_binary(op,a.number,b.number);
    return result;
}
static Value unary_value(ExprKind kind,const char *op,Type type,Value a) {
    if(kind==EX_FIXED&&(bit_width(type)||bit_width(a.type))) return bit_unary(op,type,a);
    if(kind==EX_FIXED) return fixed_convert(op,type,a.number);
    if(fixed(a.type)&&equal(op,"-")) return fixed_convert(op,type,num_neg(a.number));
    Value result={.type=type};
    if(kind==EX_TEXT_JOIN) return text_join(a);
    if(kind==EX_TEXT_DECODE) return text_decode(type,a);
    if(kind==EX_TEXT_LENGTH) {
        unsigned n=text_bytes(a);
        return (Value){.type=type,.number={.word=1,.sign=n!=0,.n=n,.d=1}};
    }
    if(kind==EX_LENGTH) {
        char length[24]; snprintf(length,sizeof(length),"%u",a.length);
        result.number=num_literal(length); return result;
    }
    if(kind==EX_UNARY) {
        if(equal(op,"not")) result.boolean=a.boolean==LOGIC_UNKNOWN?LOGIC_UNKNOWN:!a.boolean;
        else result.number=equal(op,"-")?num_neg(a.number):a.number;
        return result;
    }
    om_fail("E_INTERNAL","검사되지 않은 단항 연산입니다.");
}
static Value eval(Expr *e,Frame *frame,int depth) {
    if(depth>128) om_fail("E_RESOURCE","식 실행 깊이 한도를 넘었습니다.");
    current_line=e->line; om_tick(); gc_safe();
    if(e->kind==EX_VALUE) return e->value;
    if(e->kind==EX_RECORD||e->kind==EX_COPY) {
        Node *record=record_decls[e->type];
        Value value={.type=e->type,.length=(unsigned)record->slot};
        Value base={0};
        if(e->kind==EX_COPY) {
            base=eval(e->left,frame,depth+1);
            if(frame->propagating) return (Value){0};
            if(!e->argc) return base;
        }
        if(value.length) {
            value.storage=list_storage(value.length,value.length); value.storage->used=value.length;
            if(e->kind==EX_COPY) memcpy(value.storage->items,base.storage->items,value.length*sizeof(Value));
            else for(Node *f=record->child;f;f=f->next) if(types[f->declared].family==F_OPTION)
                value.storage->items[f->slot]=(Value){.type=f->declared,.tag=V_NONE};
            GcRoot building;
            gc_push(&building,&value,1);
            for(int i=0;i<e->argc;++i) {
                Value item=eval(e->arguments[i].value,frame,depth+1);
                if(frame->propagating) { gc_pop(&building); return (Value){0}; }
                item.type=e->arguments[i].site.declaration->declared; value.storage->items[e->arguments[i].slot]=item;
            }
            gc_pop(&building);
        }
        return value;
    }
    if(e->kind==EX_LIST) {
        Value list={.type=e->type,.length=e->length};
        if(list.length) {
            list.storage=list_storage(list.length,list.length);
            list.storage->used=list.length;
        }
        GcRoot building;
        gc_push(&building,&list,1);
        Expr *item=e->elements;
        for(unsigned index=0;index<list.length;++index) {
            if(!item) om_fail("E_INTERNAL","목록의 항목 수가 선언과 다릅니다.");
            Value value=eval(item,frame,depth+1);
            if(frame->propagating) { gc_pop(&building); return (Value){0}; }
            value.type=types[e->type].first; list.storage->items[index]=value;
            item=item->next_element;
        }
        if(item) om_fail("E_INTERNAL","목록의 항목 수가 선언과 다릅니다.");
        gc_pop(&building);
        return list;
    }
    if(e->kind==EX_PROPAGATE) {
        Value result=eval(e->left,frame,depth+1);
        if(frame->propagating) return (Value){0};
        if(!result.inline_type&&!result.payload) om_fail("E_INTERNAL","성공이나 실패에 담긴 값이 없습니다.");
        if(result.tag==V_OK) return unwrap(result);
        if(result.tag!=V_ERR) om_fail("E_INTERNAL","전파할 결과 갈래가 잘못됐습니다.");
        result.type=frame->result_type; frame->failure=result; frame->propagating=1;
        return (Value){0};
    }
    if(e->kind==EX_REPLACE) {
        Value args[3]={0};
        GcRoot root;
        gc_push(&root,args,3);
        args[0]=eval(e->left,frame,depth+1);
        if(!frame->propagating) args[1]=eval(e->right,frame,depth+1);
        if(!frame->propagating) args[2]=eval(e->elements,frame,depth+1);
        current_line=e->line;
        Value value=frame->propagating?(Value){0}:replace_list(e->type,args[0],list_position(args[0],args[1]),args[2]);
        gc_pop(&root);
        return value;
    }
    if(e->kind==EX_VARIANT) {
        Value value={.type=e->type,.tag=e->tag};
        if(e->left) {
            value.payload=om_alloc(sizeof(*value.payload));
            GcRoot building;
            gc_push(&building,&value,1);
            *value.payload=eval(e->left,frame,depth+1);
            gc_pop(&building);
            if(frame->propagating) return (Value){0};
            value.payload->type=payload_type(e->type,e->tag);
        }
        return value;
    }
    if(e->kind==EX_REF) { Value r=frame->slots[e->slot]; r.type=e->type; return r; }
    if(e->kind==EX_CALL) {
        Value args[MAX_PARAMS];
        memset(args,0,(size_t)e->argc*sizeof(Value));
        GcRoot pending;
        gc_push(&pending,args,e->argc);
        const char *caller_path=current_path;
        const char *caller_file=source_name,*caller_id=located_id,*caller_id_path=located_path,*caller_id_file=located_file;
        for(int i=0;i<e->argc;++i) {
            args[e->arguments[i].slot]=eval(e->arguments[i].value,frame,depth+1);
            if(frame->propagating) { gc_pop(&pending); return (Value){0}; }
            current_path=caller_path;
        }
        current_line=e->line;
        gc_pop(&pending);
        Value result=run_function(e->fn,args,frame->depth+1);
        current_path=caller_path; current_line=e->line; source_name=caller_file;
        located_id=caller_id; located_path=caller_id_path; located_file=caller_id_file;
        return result;
    }
    Value a=eval(e->left,frame,depth+1),result={0}; result.type=e->type; current_line=e->line;
    if(frame->propagating) return (Value){0};
    if(e->kind==EX_ARRAY_OP) {
        unsigned offset=e->length;
        if(e->right) {
            GcRoot root; gc_push(&root,&a,1);
            Value index=eval(e->right,frame,depth+1); gc_pop(&root);
            if(frame->propagating) return (Value){0};
            if(e->slot==ARR_AT) offset=array_offset(a,index);
        }
        return array_value((ArrayOp)e->slot,e->type,a,offset);
    }
    if(e->kind==EX_FIELD) return a.storage->items[e->slot];
    if(e->kind==EX_TEXT_JOIN||e->kind==EX_TEXT_DECODE||e->kind==EX_TEXT_LENGTH||e->kind==EX_LENGTH||e->kind==EX_UNARY||(e->kind==EX_FIXED&&!e->right))
        return unary_value(e->kind,e->name,e->type,a);
    if(e->kind==EX_BINARY && equal(e->name,"and")&&a.boolean==LOGIC_FALSE) { result.boolean=0; return result; }
    if(e->kind==EX_BINARY && equal(e->name,"or")&&a.boolean==LOGIC_TRUE) { result.boolean=1; return result; }
    GcRoot left;
    gc_push(&left,&a,1);
    Value b=eval(e->right,frame,depth+1); current_line=e->line;
    gc_pop(&left);
    if(frame->propagating) return (Value){0};
    return binary_value(e->kind,e->name,e->type,a,b);
}
static int source_has_bom;
static char *read_file_bytes(const char *path,long limit,size_t *size) {
    FILE *file=_wfopen(wide(path),L"rb");
    if(!file) om_fail("E_IO","소스 파일을 열 수 없습니다.");
    if(fseek(file,0,SEEK_END)) { fclose(file); om_fail("E_IO","파일 크기를 읽을 수 없습니다."); }
    long length=ftell(file);
    if(length<0) { fclose(file); om_fail("E_IO","파일 크기를 읽을 수 없습니다."); }
    if(length>limit) { fclose(file); om_fail("E_RESOURCE","파일 크기 한도를 넘었습니다."); }
    if(fseek(file,0,SEEK_SET)) { fclose(file); om_fail("E_IO","파일 시작으로 이동할 수 없습니다."); }
    char *s=om_alloc((size_t)length+1);
    size_t got=fread(s,1,(size_t)length,file); int failed=ferror(file); fclose(file);
    if(got!=(size_t)length||failed) om_fail("E_IO","소스 파일을 끝까지 읽지 못했습니다.");
    *size=got; return s;
}
static char *source_text(char *s,size_t got) {
    if(memchr(s,0,got)) om_fail("E_UTF8","소스 파일에 NUL 문자가 있습니다.");
    source_has_bom=got>=3 && (unsigned char)s[0]==0xef && (unsigned char)s[1]==0xbb && (unsigned char)s[2]==0xbf;
    if(source_has_bom) s+=3;
    (void)wide(s); return s;
}
static char *read_limited(const char *path,long limit) {
    size_t bytes; char *data=read_file_bytes(path,limit,&bytes);
    return source_text(data,bytes);
}
static char *read_source(const char *path) { return read_limited(path,1024*1024); }
static char *load_checked(const char *path,int *is_package);
static void reset_document(void);
static void save_checked_package(const char *destination);
#include "document_edit.inc"
#include "ons_json.inc"
#include "package.inc"
#include "structure_tools.inc"
#include "value_flow.inc"
#include "tree_edit.inc"
#include "core_ir.inc"
#include "core_execute.inc"
#include "core_dump.inc"
#ifdef OMNIS_HOST_REPLAY
#include "../bootstrap/portable/readback_imports.inc"
#else
#include "imports.inc"
#endif
#include "upgrade_review.inc"
#include "bytecode.inc"
/* Entry data uses the normal literal grammar and type checker. Reject names,
   executable calls and effects before checking call signatures (a bytecode
   image need not retain its source parameter names). */
static void require_entry_data(Expr *e,Environment *env,int depth) {
    if(depth>128) om_fail("E_RESOURCE","입력값 중첩 한도를 넘었습니다.");
    if(e->kind==EX_REF||e->kind==EX_CALL) resolve_short_form(e,env);
    if(e->kind==EX_VALUE) return;
    int sign=e->kind==EX_UNARY&&(equal(e->name,"+")||equal(e->name,"-"));
    int fraction=e->kind==EX_BINARY&&equal(e->name,"/");
    if(!(sign||fraction||e->kind==EX_LIST||e->kind==EX_VARIANT||e->kind==EX_RECORD||
         (e->kind==EX_FIXED&&equal(e->name,"of"))))
        om_fail("E_ENTRY_DATA","시작 입력에는 값과 자료 생성자만 쓸 수 있습니다.");
    if(e->left) require_entry_data(e->left,env,depth+1);
    if(e->right) require_entry_data(e->right,env,depth+1);
    for(int i=0;i<e->argc;++i) require_entry_data(e->arguments[i].value,env,depth+1);
    for(Expr *v=e->elements;v;v=v->next_element) require_entry_data(v,env,depth+1);
}
static Expr *entry_data(const char *text,Type expected) {
    static Node external;
    Function scope={.node=&external};
    Environment env={.fn=&scope,.data_only=1};
    Node *prior=reading_owner;
    TypeUse *prior_uses=type_uses;
    reading_owner=&external;
    Parser p=lex(text,1,0);
    Expr *e=expression(&p,1,0);
    if(peek(&p)->kind!=T_END) om_fail("E_ENTRY_DATA","시작 입력 하나에는 값 하나를 지정하세요.");
    require_entry_data(e,&env,0);
    require_type(expected,check_expr_as(e,&env,0,expected));
    reading_owner=prior; type_uses=prior_uses;
    return e;
}
static int prepare_entry(int fn,int use_core,Value *args,Expr **literals) {
    if(!use_core&&task_types_present()) { compile_core(fn); use_core=1; }
    if(use_core&&!loaded_obc&&channel_needs_liveness()) {
        obc_proof_work=0;
        for(int j=0;j<function_count;++j)
            if(core_functions[j].source) verify_obc_flow(&core_functions[j],1);
    }
    if(chunk_pool.enabled) for(Type t=FIRST_COMPOUND;t<type_count;++t) if(types[t].family==F_FILE_CHUNK) {
        obc_proof_work=0;
        for(int j=0;j<function_count;++j)
            if(core_functions[j].source) prepare_chunk_liveness(&core_functions[j]);
        break;
    }
    gc_begin();
    if(literals) {
        Frame frame={0};
        GcRoot pending;
        gc_push(&pending,args,functions[fn].params);
        for(int k=0;k<functions[fn].params;++k) if(literals[k]) {
            args[k]=eval(literals[k],&frame,0);
            args[k].type=functions[fn].inputs[k]->declared;
        }
        gc_pop(&pending);
    }
    return use_core;
}
static Value run_prepared_entry(int fn,int use_core,Value *args,const int *slots) {
    Value result=use_core?run_core_args(fn,args,slots):run_function(fn,args,1);
    if(gc_roots) om_fail("E_INTERNAL","계산이 끝난 뒤 임시 값의 참조가 남았습니다.");
    gc_peak();
    if(gc_stats.cycles || gc_due()) {
        GcRoot returned;
        gc_push(&returned,&result,1); gc_collect(); gc_pop(&returned);
    }
    return result;
}
static Value execute_entry(int fn,int use_core) {
    return run_prepared_entry(fn,prepare_entry(fn,use_core,NULL,NULL),NULL,NULL);
}
static void render_value(Buffer *out,Value value,int nested) {
    if(nested>128) om_fail("E_RESOURCE","값 출력의 중첩 한도를 넘었습니다.");
    om_tick();
    if(sequence_type(value.type)) {
        append(out,types[value.type].family==F_ARRAY?"배열[":"[");
        for(unsigned i=0;i<value.length;++i) {
            if(i) append(out,", ");
            render_value(out,SEED_LIST_ITEM(value,i),nested+1);
        }
        append(out,"]");
    } else if(types[value.type].family==F_RECORD) {
        Node *record=record_decls[value.type];
        append(out,qualified_spelling(record,record->name)); append(out,"(");
        for(Node *f=record->child;f;f=f->next) {
            if(f!=record->child) append(out,", ");
            append(out,display_name(f->name)); append(out,": ");
            render_value(out,value.storage->items[f->slot],nested+1);
        }
        append(out,")");
    } else if(types[value.type].family==F_FILE_CHUNK) {
        static const char hex[]="0123456789abcdef";
        append(out,"0x");
        for(unsigned i=0;i<value.length;++i) {
            unsigned byte=(unsigned char)value.text[i];
            char pair[]={hex[byte>>4],hex[byte&15]};
            append_bytes(out,pair,2);
        }
    } else if(types[value.type].family==F_CHANNEL_RX) append(out,"수신끝");
    else if(types[value.type].family==F_CHANNEL_TX) append(out,"송신끝");
    else if(types[value.type].family==F_CHANNEL_ERROR) append(out,channel_errors[value.boolean]);
    else if(types[value.type].family==F_FILE_SOURCE) append(out,"파일읽기권한");
    else if(types[value.type].family==F_FILE_READER) append(out,"파일읽기표");
    else if(types[value.type].family==F_FILE_RECEIVER) append(out,"파일인수권");
    else if(types[value.type].family==F_FILE_ERROR) {
        append(out,file_error_text(value.boolean));
        if(value.length) {
            char detail[36]; snprintf(detail,sizeof(detail),"(Win32 %u)",value.length); append(out,detail);
        }
    } else if(types[value.type].family==F_ISSUE) {
        TaskReceipt *receipt=(TaskReceipt *)value.payload;
        char id[24]; snprintf(id,sizeof(id),"%u",receipt->serial);
        append(out,receipt->is_cleanup?"정리문제(":"작업문제("); append(out,id); append(out,", ");
        render_value(out,unwrap(receipt->result),nested+1); append(out,")");
    } else if(types[value.type].family==F_TASK) append(out,"작업표");
    else if(types[value.type].family==F_START_ERROR) append(out,value.boolean==2?"정리구역없음":value.boolean?"잘못된예산":"시작공간부족");
    else if(types[value.type].family==F_STOP_REASON) append(out,value.boolean==STOP_CHILD?"하위작업실패":value.boolean==STOP_CANCELLED?"취소":"자원중단");
    else if(types[value.type].family) {
        append(out,variants[value.tag].korean);
        if(value.inline_type||value.payload) { append(out,"("); render_value(out,unwrap(value),nested+1); append(out,")"); }
    } else if(bit_width(value.type)) {
        char digits[67]; append(out,bit_string(digits,bit_width(value.type),value.number.n));
    } else if(numeric(value.type)||fixed(value.type)) append(out,num_text(value.number));
    else if(truth_type(value.type)) append(out,value.boolean==LOGIC_UNKNOWN?"모름":value.boolean?"참":"거짓");
    else append(out,nested?quote_name(value.text,'"'):value.text);
}
#undef SEED_LIST_ITEM
#include "result_at.inc"
static int find_callable(const char *name) {
    int index=-1;
    current_line=1; current_path="-";
    if(name) {
        name=identifier(name);
        const char *sep=strstr(name,"::");
        const char *scope=sep?om_copy(name,(size_t)(sep-name)):NULL;
        for(int i=0;i<function_count;++i) {
            Node *n=functions[i].node;
            if(n->unit) continue;
            if(n->module ? !(sep&&same_module(n->module,scope)&&equal(n->name,sep+2)) : !equal(n->name,name)) continue;
            if(index>=0) om_fail("E_ENTRY","시작 이름이 모듈 이름과 겹칩니다.");
            index=i;
        }
        if(index<0) om_fail("E_NAME","선언되지 않은 시작 함수입니다: %s",name);
        check_access(NULL,functions[index].node);
    }
    else for(int i=0;i<function_count;++i) if(!functions[i].node->unit && !functions[i].node->module && (equal(functions[i].name,"main")||equal(functions[i].name,"주함수"))) {
        if(index>=0) om_fail("E_ENTRY","main과 주함수가 모두 있습니다. 시작 함수 이름을 지정하세요."); index=i;
    }
    if(index<0) om_fail("E_ENTRY","main 또는 주함수가 필요합니다. 다른 이름은 실행할 때 지정하세요.");
    return index;
}
static int find_entry(const char *name) {
    int index=find_callable(name);
    if(functions[index].params) om_fail("E_ENTRY","시작 함수에는 입력이 없어야 합니다.");
    return index;
}
#include "ticket_flow.inc"
#include "fold_file.inc"
/* The standalone shell forwards row jobs to the image runtime. Do not
   compile a second and third CSV adapter into the shell and checker. */
#if !defined(OMNIS_BOOTSTRAP_NATIVE) && !defined(OMNIS_LOCAL_VM_EXPORT)
#define OMNIS_ROWS_DRIVER
#include "fold_rows.inc"
#include "fold_files.inc"
#endif
#ifdef OMNIS_ASSEMBLY_HOST
#include "../targets/current/rv64.inc"
#include "../targets/current/rv_board.inc"
#else
#include "rv64.inc"
#include "rv_board.inc"
#endif
#include "circuit.inc"
#include "clock.inc"
static int run_revisions(int argc,char **argv,int reuse) {
    if(reuse && argc>4) {
        revision_cache=om_alloc(sizeof(*revision_cache)); atexit(release_core_memos);
    }
    Allocation *base=allocations; size_t base_bytes=allocated;
    for(int arg=3;arg<argc;++arg) {
        reset_document(); tool_document_location(argv[arg]); steps=0;
        core_machines=NULL;
        int packed=0; const char *source=load_checked(argv[arg],&packed);
        int entry=find_entry(argv[2]);
        if(revision_cache) start_core_revision(revision_cache,source,arg+1<argc);
        compile_core(entry);
        Value result=execute_entry(entry,1);
        Buffer value={0},row={0}; render_value(&value,result,0);
        append(&row,"{\"file\":"); json_string(&row,argv[arg]);
        append(&row,",\"value\":"); json_string(&row,value.data);
        int hits=revision_cache?revision_cache->hits:0;
        printf("%s,\"lowered\":%d,\"reused\":%d}\n",row.data,core_function_count-hits,hits);
        if(revision_cache) for(int j=0;j<revision_cache->count;++j) {
            CoreMemo *memo=revision_cache->items[j];
            if(memo) memo->in_use=0;
        }
        release_since(base,base_bytes);
    }
    return 0;
}
static Node *locate_instruction(const char *selector,const char *pc) {
    unsigned long position=strtoul(pc,NULL,10);
    if(!*pc||strspn(pc,"0123456789")!=strlen(pc)||position>INT_MAX)
        om_fail("E_VIEW","명령 위치에는 0부터 세는 정수를 지정하세요.");
    Node *n=read_site_statement(selector),*owner=n;
    while(owner->parent) owner=owner->parent;
    int f=0; while(f<function_count&&functions[f].node!=owner) ++f;
    if(f==function_count) om_fail("E_VIEW","함수 안에서 읽은 문장을 선택하세요.");
    read_location.statement=n; read_location.pc=(int)position;
    compile_core(f);
    return n;
}
/* A PC is local to one compilation. Bind both source and callee identities
   after re-lowering the exact package, including calls nested in arguments. */
static int replace_task_integer(char **argv) {
    (void)edit_base(argv[2],argv[3]);
    portable_core=1;
    Node *n=locate_instruction(argv[5],argv[6]);
    Expr *call=read_location.launch;
    if(!n->id||!equal(n->id,argv[5])||!call)
        om_fail("E_PATCH","작업 시작 문장의 고정 번호와 명령 위치를 확인하세요.");
    Node *target=call->ref.declaration;
    if(!target||!target->id||!equal(target->id,argv[7]))
        om_fail("E_PATCH","검토한 작업 함수와 실행 대상이 다릅니다.");
    for(int k=0;k<call->argc;++k) {
        Argument arg=call->arguments[k];
        Node *input=arg.site.declaration;
        if(input&&input->kind==K_INPUT&&input->id&&equal(input->id,argv[8]))
            return change_argument_literal(arg.value,argv[9],argv[10],argv[2],argv[4]);
    }
    om_fail("E_PATCH","선택한 작업의 입력과 고정 번호가 다릅니다.");
    return 2;
}
static int read_at_pc(const char *file,const char *selector,const char *pc) {
    int packed=0; (void)load_checked(file,&packed);
    if(!packed) om_fail("E_VIEW","실행 위치를 편집 주소로 연결하려면 정규 패키지가 필요합니다.");
    Node *n=locate_instruction(selector,pc);
    if(!read_location.read) om_fail("E_VIEW","이 문장에 해당하는 값 읽기 명령이 없습니다.");
    ReadSites sites={.index=-1,.needle=read_location.read}; value_reads(&sites,n->expr);
    if(sites.index<0) om_fail("E_VIEW","이 명령은 문장의 편집 가능한 읽기에 대응하지 않습니다.");
    Buffer out={0}; write_location(&out,read_location.read->ref.declaration,0);
    printf("{\"revision\":\"%s\",\"statement\":\"%s\",\"pc\":%d,\"index\":%d,\"target\":%s,\"type\":",
           loaded_revision,n->id,read_location.pc,sites.index,out.data);
    Buffer type={0}; write_type(&type,read_location.read->type); fputs(type.data,stdout); puts("}"); return 0;
}
static int call_at_pc(const char *file,const char *selector,const char *pc,int with_bindings) {
    if(with_bindings) context_selector=selector;
    int packed=0; (void)load_checked(file,&packed);
    if(!packed) om_fail("E_VIEW","호출을 조회하려면 정규 패키지가 필요합니다.");
    Node *n=locate_instruction(selector,pc);
    Expr *call=read_location.call;
    if(!call) om_fail("E_VIEW","이 문장과 명령 위치에 일반 함수 호출이 없습니다.");
    Buffer out={0};
    append(&out,"{\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"statement\":"); json_string(&out,n->id);
    write_flow_index(&out,"pc",read_location.pc);
    append(&out,",\"target\":"); write_location(&out,call->ref.declaration,0);
    append(&out,",\"type\":"); write_type(&out,call->type);
    append(&out,",\"expression\":"); write_expression(&out,call);
    if(with_bindings) {
        append(&out,",\"bindings\":[");
        for(int k=0;k<context_count;++k) {
            Binding b=context_bindings[k];
            if(k) append(&out,",");
            append(&out,"{\"id\":"); json_string(&out,b.node->id);
            append(&out,",\"name\":"); json_string(&out,b.node->name);
            append(&out,",\"type\":"); write_type(&out,b.type); append(&out,"}");
        }
        append(&out,"]");
    }
    append(&out,"}");
    puts(out.data); return 0;
}
/* Wrap one ordinary call, leaving its argument order, callee and evaluation
   intact. The old program counter is scoped to the checked source revision. */
static int wrap_call(int argc,char **argv) {
    (void)edit_base(argv[2],argv[3]);
    (void)locate_instruction(argv[5],argv[6]);
    Expr *call=read_location.call;
    Node *expected=selected_declaration(argv[7]),*adapter=selected_declaration(argv[8]);
    if(!call||!expected||call->ref.declaration!=expected)
        om_fail("E_PATCH","확인한 문장·명령 위치·호출 대상이 일치하지 않습니다.");
    int fn=0; while(fn<function_count&&functions[fn].node!=adapter) ++fn;
    if(fn==function_count) om_fail("E_ID","결과에 적용할 함수의 고정 번호를 확인하세요.");
    Function *wrapper=&functions[fn];
    if(wrapper->params!=argc-8||wrapper->inputs[0]->declared!=call->type||wrapper->result!=call->type)
        om_fail("E_TYPE","첫 입력과 출력은 원래 반환 자료형이어야 하고, 나머지 입력마다 연결할 값 선언이 필요합니다.");
    Expr *inner=new_expr(EX_CALL,call->line);
    *inner=*call; inner->next_element=NULL;
    Argument *args=om_alloc(sizeof(*args)*(size_t)wrapper->params);
    args[0]=(Argument){.value=inner,.site={.declaration=wrapper->inputs[0]}};
    for(int k=1;k<wrapper->params;++k) {
        Node *source=selected_declaration(argv[8+k]);
        if(!source||!source->binding_type) om_fail("E_ID","더 전달할 값의 선언을 확인하세요.");
        if(source->binding_type!=wrapper->inputs[k]->declared)
            om_fail("E_TYPE","전달할 값과 입력의 자료형이 다릅니다.");
        Expr *ref=new_expr(EX_REF,inner->line);
        ref->type=source->binding_type; ref->ref.declaration=source;
        args[k]=(Argument){.value=ref,.site={.declaration=wrapper->inputs[k]},.slot=k};
    }
    /* Reloading the candidate checks lexical scope, result ownership and
       visibility for every ID, including names in sibling or later blocks. */
    *call=(Expr){.kind=EX_CALL,.line=inner->line,.ref={.declaration=adapter},.fn=fn,
                 .type=inner->type,.arguments=args,.argc=wrapper->params,.next_element=call->next_element};
    return commit_edit(argv[4]);
}
static Node *select_watch(const char *label,const char *slot_label) {
    if(slot_label) {
        for(int k=0;k<function_count;++k) {
            Node *fn=functions[k].node;
            if(!equal(fn->path_text,label)&&(!fn->id||!equal(fn->id,label))) continue;
            if(watch_function>=0) om_fail("E_VIEW","함수 번호가 여러 단위에 있습니다. 고정 주소로 선택하세요.");
            watch_function=k;
        }
        if(watch_function<0) om_fail("E_VIEW","지정한 함수가 없습니다.");
        int limit=loaded_obc?core_functions[watch_function].slots:functions[watch_function].slots;
        unsigned long slot=strtoul(slot_label,NULL,10);
        if(!*slot_label||strspn(slot_label,"0123456789")!=strlen(slot_label)||slot>=(unsigned long)limit)
            om_fail("E_VIEW","이 함수에 있는 저장 칸 번호를 지정하세요.");
        watch_slot=(int)slot;
        return NULL;
    }
    if(loaded_obc) om_fail("E_VIEW","실행 파일은 --slot 함수번호 칸번호로 조회하세요.");
    Node *binding=selected_declaration(label);
    if(!binding||!binding->binding_type) om_fail("E_VIEW","관찰할 입력·지역 변수·상수·패턴·반복 원소 선언을 지정하세요.");
    Node *fn=binding;
    while(fn->parent) fn=fn->parent;
    for(int k=0;k<function_count;++k) if(functions[k].node==fn) {
        watch_function=k; watch_slot=binding->slot; return binding;
    }
    om_fail("E_VIEW","함수 안의 선언을 지정하세요.");
}
static void usage(void) {
    puts("Omnis seed 0.23.0-dev\n"
         "  omnis run|run-ir|trace-tasks <프로그램> [시작 함수] [--arg <값> | --read-file <파일>]... [--channel-bytes <예산>] [--chunk-bytes <예산>]\n"
         "  omnis check-tasks <실행파일.obc> [시작 함수]  (실행 전 작업표 경로)\n"
         "  omnis audit-tasks <프로그램> [--events] [--responsibility] [--require-read] [시작 함수] [실행 옵션]\n"
         "  omnis trace-waits <프로그램> [시작 함수] [--channel-bytes <칸 예산>] [--chunk-bytes <조각 보관 예산>] [--read-file <읽을 파일>]...  (기다림과 원문 위치)\n"
         "  omnis trace-files <프로그램> [시작 함수] [--chunk-bytes <예산>] [--read-file <읽을 파일>]...  (읽기 결과와 원문 위치)\n"
         "  omnis trace-files <프로그램> --effects [시작 함수] [입력 옵션]  (열기·읽기·인계·닫기 순서와 반환값)\n"
         "  omnis trace-value <프로그램> <선언번호/UUID 또는 --slot 함수번호/UUID 칸번호> [시작 함수] [실행 옵션]  (실제 대입과 읽기)\n"
         "  omnis trace-operands <프로그램> [--members [--call-sites]] [시작 함수] [실행 옵션]  (계산·칸·호출 위치)\n"
         "  omnis result-at <프로그램> [시작 함수] --member <목록 순번/배열 오프셋/칸 이름> [--member ...] [실행 옵션]\n"
         "  omnis result-tree <프로그램> [시작 함수] [실행 옵션]  (자료형과 갈래를 포함한 반환값)\n"
         "  omnis build-clock <원본 또는 패키지> <클록 설정> <새 파일.v>\n"
         "  omnis verify-clock <원본 또는 패키지> <클록 설정> <파일.v>\n"
         "  omnis sim-clock <원본 또는 패키지> <클록 설정> <파형 파일>\n"
         "  omnis map-clock <원본 또는 패키지> <클록 설정>\n"
         "  omnis build-circuit <원본 또는 패키지> <함수> <새 파일.v>\n"
         "  omnis verify-circuit <원본 또는 패키지> <함수> <파일.v>\n"
         "  omnis netlist <원본 또는 패키지> <함수>\n"
         "  omnis sim-circuit <원본 또는 패키지> <함수> [0b입력 ...]\n"
         "  omnis build-rv64 <원본 또는 패키지> <새 파일.elf 또는 .bin> [시작 함수] [--exact | --exact-small | --exact-opt]\n"
         "  omnis map-rv64 <원본 또는 패키지> [시작 함수] [--exact | --exact-small | --exact-opt]\n"
         "  omnis run-rv64 <파일.elf 또는 .bin> [--stats]\n"
         "  omnis verify-rv64 <파일.elf 또는 .bin> <원본 또는 패키지> [시작 함수] [--exact | --exact-small | --exact-opt]\n"
         "  omnis lock <새 잠금파일> <라이브러리.ons> <모듈> <별명> [파일 모듈 별명 ...]\n"
         "  omnis link <새 실행파일.obc> <잠금파일> <소스.omni> <라이브러리.ons> [파일 ...]\n"
         "  omnis verify-link <실행파일.obc> <잠금파일> <소스.omni> <라이브러리.ons> [파일 ...]\n"
         "  omnis bind <새 소스.omni> <잠금파일> <소스.omni> <라이브러리.ons> [파일 ...]\n"
         "  omnis imports <실행파일.obc>  (확인 후 포함된 의존 판본 표시)\n"
         "  omnis exports <라이브러리.ons> [모듈] [--ids]  (공개 함수·자료형)\n"
         "  omnis show-linked <잠금파일> <소스.omni> <라이브러리.ons> [파일 ...] [보기 옵션]\n"
         "  omnis impact-linked <고정 ID 또는 소비자 구조번호> <잠금파일> <소비자.omni> <라이브러리.ons> [파일 ...] [--consumer-only]\n"
         "  omnis review-upgrade <후보.ons> <선언 ID> --consumer <이름> <잠금파일> <소비자.omni> <라이브러리.ons> [파일 ...] [--consumer ...]");
    puts("  omnis effects <원본.omni 또는 패키지.ons> <함수 구조번호 또는 ID> [--summary | --route/--sites <연산> <맥락>]\n"
         "  omnis review-readers <원본.omni 또는 패키지.ons> [함수 구조번호 또는 ID]\n"
         "  omnis review-readers-linked <함수 ID 또는 소비자 구조번호> <잠금파일> <소비자.omni> <라이브러리.ons> [파일 ...]\n"
         "  omnis effects-linked <함수 ID 또는 소비자 구조번호> <잠금파일> <소비자.omni> <라이브러리.ons> [파일 ...] [--summary | --route/--sites <연산> <맥락>]\n"
         "  omnis run <파일.omni, .ons 또는 .obc> [함수 이름]\n"
#ifdef OMNIS_ROWS_DRIVER
         "  omnis fold-files <프로그램> <시작> <누적> <완료> --read-file <파일> ... --write-text <새파일>\n"
         "  omnis fold-rows <프로그램> <시작> <누적> <완료> --read-file <표> [--arg 값 ...] [--tsv] [--row-bytes 수] [--require-ok]\n"
#endif
         "  omnis fold-file <프로그램> <시작 함수> <누적 함수> <완료 함수> --read-file <파일> [--require-ok]  (실패값이면 선택적으로 종료값 1)\n"
         "  omnis build <파일.omni 또는 .ons> <새 파일.obc>  (자체 바이트코드 제작)\n"
         "  omnis run-ir <파일.omni 또는 .ons> [함수 이름]  (공통 중간 명령으로 실행)\n"
         "  omnis run-revisions <함수 이름> <판본 파일> [다음 판본 ...]  (판본별 결과와 함수 재사용 수)\n"
         "  omnis ir <파일.omni 또는 .ons>  (검사한 중간 명령을 JSON으로 표시)\n"
         "  omnis check <파일.omni, .ons 또는 .obc>\n"
         "  omnis pack <새 패키지.ons> <원본.omni> [추가 원본...]\n"
         "  omnis unpack <패키지.ons> <새 원본.omni>\n"
         "  omnis stamp <원본> <새 파일>");
    puts("  omnis rename <원본> <선언 줄번호 또는 UUID> <새 이름> <새 파일>\n"
         "  omnis rename-module <패키지> <기준 판본> <새 패키지> <소속> <새 이름>\n"
         "  omnis show <파일> [구조번호 또는 UUID]  (선택한 문장과 자식 읽기)\n"
         "  omnis show <파일> <구조번호 또는 UUID> --deps  (소속 선언과 필요한 선언 함께 읽기)\n"
         "  omnis find <파일> [--name 이름 | --prefix 접두어] [--module 모듈] [--kind 종류] [--within 구조번호또는UUID] [--dense]\n"
         "  omnis replace-int <패키지> <기준판본> <새패키지> <범위번호또는UUID> <기존정수> <새정수>\n"
         "  omnis read-refs <패키지> <문장번호또는UUID>  (문장 안의 값 읽기와 선언)\n"
         "  omnis read-at-pc <패키지> <문장번호또는UUID> <명령위치>  (실제로 실행한 값 읽기의 편집 주소)\n"
         "  omnis call-at-pc <패키지> <문장번호또는UUID> <명령위치> [--bindings]  (호출 대상·인자·접근 가능한 값)\n"
         "  omnis value-flow <패키지> [--file-offset|--downstream] <번호또는UUID>  (값의 출처와 사용처)\n"
         "  omnis replace-read-int <패키지> <기준판본> <새패키지> <문장> <읽기순번> <기존선언> <새정수>\n"
         "  omnis wrap-call <패키지> <기준판본> <새패키지> <호출문장> <명령위치> <원래함수> <적용할함수> [값선언 ...]\n"
         "  omnis guard-function <패키지> <기준판본> <새패키지> <정정함수번호또는UUID> <새함수이름>\n"
         "  omnis replace-task-int <패키지> <기준판본> <새패키지> <문장ID> <명령위치> <함수ID> <입력ID> <기존정수> <새정수>\n"
         "  omnis replace-arg-int <패키지> <기준판본> <새패키지> <문장> <호출순번> <입력선언> <기존정수> <새정수>\n"
         "  omnis replace-ref <패키지> <기준판본> <새패키지> <문장> <읽기순번> <기존선언> <새선언>\n"
         "  omnis impact <파일> <구조번호 또는 UUID>  (직접 참조와 영향 범위)\n"
         "  omnis patch <패키지> <기준 판본> <새 패키지> <UUID> <속성> <새 값> [UUID 속성 값 ...]\n"
         "  omnis edit <패키지> <기준 판본> <새 패키지> <변경> [변경 ...]\n"
         "    move 문장 위치 기준문장 | insert 조각.omni 위치 기준문장 | remove 문장\n"
         "    위치는 before(앞), after(뒤), first(첫 자식), last(마지막 자식)\n"
         "    wrap 첫문장 끝문장 반복머리.omni  (선택 구간을 반복 본문으로 묶기)\n"
         "    최상위 선언 추가는 insert 조각.omni last roots\n"
         "  show, impact, edit 끝에 --dense를 붙이면 빈칸 없이 매긴 구조번호를 사용합니다.\n"
         "  show, unpack에 --lang ko|en|both 및 --compact 또는 --explicit을 붙일 수 있습니다.\n"
         "  omnis --version\n"
         "기본 시작 함수: main 또는 주함수 (둘 다 있으면 이름을 지정하세요).\n"
         "지원 범위와 임시 제한은 README.md를 확인하세요.");
}
int wmain(int argc,wchar_t **wargv) {
    atexit(cleanup);
    SetConsoleOutputCP(CP_UTF8);
    if(argc<2) { usage(); return 0; }
    char **argv=om_alloc((size_t)argc*sizeof(char*));
    for(int i=0;i<argc;++i) argv[i]=utf8(wargv[i]);
    if(argc==2 && equal(argv[1],"--version")) { puts("omnis seed 0.23.0-dev"); return 0; }
#ifdef OMNIS_ROWS_DRIVER
    if(equal(argv[1],"fold-files")) return fold_files(argc,argv,wargv);
    if(equal(argv[1],"fold-rows")) return fold_rows(argc,argv,wargv);
#endif
    if(equal(argv[1],"fold-file")) {
        int require_ok=argc==9&&equal(argv[8],"--require-ok");
        if((argc!=8&&!require_ok)||!equal(argv[6],"--read-file")) { usage(); return 2; }
        return fold_file(argv,wargv[7],require_ok);
    }
    if((argc==4&&equal(argv[1],"map-clock"))||
       (argc==5&&(equal(argv[1],"sim-clock")||equal(argv[1],"build-clock")||equal(argv[1],"verify-clock"))))
        return clock_cli(argv);
    if((argc==4&&equal(argv[1],"netlist"))||(argc>=4&&equal(argv[1],"sim-circuit"))||
       (argc==5&&(equal(argv[1],"build-circuit")||equal(argv[1],"verify-circuit"))))
        return net_cli(argc,argv);
    if(argc>=3&&(equal(argv[1],"build-rv64")||equal(argv[1],"map-rv64")||equal(argv[1],"verify-rv64"))) {
        int map=equal(argv[1],"map-rv64"),verify=equal(argv[1],"verify-rv64");
        int first=map?3:4,exact=argc>first&&equal(argv[argc-1],"--exact");
        if(argc>first&&equal(argv[argc-1],"--exact-small")) exact=2;
        if(argc>first&&equal(argv[argc-1],"--exact-opt")) exact=3;
        int n=argc-(exact!=0);
        if(n<first||n>first+1||(n==first+1&&strncmp(argv[first],"--",2)==0))
            om_fail("E_ARGUMENT","기계어 파일과 시작 함수, 정확 연산 옵션을 확인하세요.");
        const char *entry=n==first+1?argv[first]:NULL;
        if(verify) return rv_run(argv[2],0,argv[3],entry,exact);
        return rv_compile(argv[2],map?NULL:argv[3],entry,exact);
    }
    if((argc==3||(argc==4&&equal(argv[3],"--stats")))&&equal(argv[1],"run-rv64"))
        return rv_run(argv[2],argc==4,NULL,NULL,0);
    if(argc>=6 && argc%3==0 && equal(argv[1],"lock")) return create_lock(argc,argv);
    if(argc>=3 && equal(argv[1],"exports")) return show_exports(argc,argv);
    if(argc>=3 && equal(argv[1],"find")) return find_declarations(argc,argv);
    if(argc>=4 && equal(argv[1],"review-upgrade")) return review_upgrade(argc,argv);
    if(argc>=4 && equal(argv[1],"effects")) return document_effects(argv[2],argv[3],effect_view(argc-4,argv+4));
    if((argc==3||argc==4)&&equal(argv[1],"review-readers")) {
        Buffer out=checked_query_header(argv[2]);
        Node *which=argc==4?selected_declaration(argv[3]):NULL;
        if(argc==4&&!which) om_fail("E_ID","검토할 함수의 구조번호 또는 고정 번호를 확인하세요.");
        return write_reader_review(&out,which);
    }
    if((argc>=5 && (equal(argv[1],"link")||equal(argv[1],"bind")||equal(argv[1],"verify-link")||equal(argv[1],"impact-linked")||equal(argv[1],"effects-linked")||equal(argv[1],"review-readers-linked"))) ||
       (argc>=4 && equal(argv[1],"show-linked"))) return link_local(argc,argv);
    if((argc==3||argc==4)&&equal(argv[1],"check-tasks")) return check_tickets(argv[2],argc==4?argv[3]:NULL);
    if(argc==3 && equal(argv[1],"imports")) {
        tool_document_location(argv[2]);
        size_t bytes; char *data=read_file_bytes(argv[2],ONS_LIMIT,&bytes);
        load_obc(data,bytes);
        puts(active_lock?active_lock->text:"{\"formatVersion\":1,\"imports\":[]}");
        return 0;
    }
    if(argc==2 && (equal(argv[1],"--help")||equal(argv[1],"help"))) { usage(); return 0; }
    if(argc==7 && equal(argv[1],"rename-module")) return rename_module(argv);
    if((argc>=3&&equal(argv[1],"show"))||(argc>=4&&equal(argv[1],"unpack")))
        return projection_command(argc,argv);
    int dense=argc>3&&equal(argv[argc-1],"--dense")&&(equal(argv[1],"impact")||equal(argv[1],"edit"));
    if(dense) --argc;
    if((argc==4 && equal(argv[1],"stamp"))||(argc==6 && equal(argv[1],"rename")))
        return edit_document(argc,argv,0,(Projection){0});
    if(argc==4 && equal(argv[1],"impact")) return report_impact(argv[2],argv[3],dense);
    if(argc>=7 && equal(argv[1],"edit")) return edit_tree(argc,argv,dense);
    if(argc==7 && equal(argv[1],"guard-function")) return edit_tree(argc,argv,0);
    if(argc==8 && equal(argv[1],"replace-int")) return replace_integer(argv);
    if(argc==4 && equal(argv[1],"read-refs")) return list_value_reads(argv[2],argv[3]);
    if(argc==5 && equal(argv[1],"read-at-pc")) return read_at_pc(argv[2],argv[3],argv[4]);
    if((argc==5||(argc==6&&equal(argv[5],"--bindings")))&&equal(argv[1],"call-at-pc"))
        return call_at_pc(argv[2],argv[3],argv[4],argc==6);
    if(equal(argv[1],"value-flow")&&(argc==4||(argc==5&&(equal(argv[3],"--file-offset")||equal(argv[3],"--downstream")))))
        return report_value_flow(argv[2],argv[argc-1],argc==5&&equal(argv[3],"--file-offset"),argc==5&&equal(argv[3],"--downstream"));
    if(argc==9 && equal(argv[1],"replace-read-int")) return replace_integer_read(argv);
    if(argc>=9 && equal(argv[1],"wrap-call")) return wrap_call(argc,argv);
    if(argc==11 && equal(argv[1],"replace-task-int")) return replace_task_integer(argv);
    if(argc==10 && equal(argv[1],"replace-arg-int")) return replace_argument_integer(argv);
    if(argc==9 && equal(argv[1],"replace-ref")) return replace_reference(argv);
    if(argc>=8 && (argc-5)%3==0 && equal(argv[1],"patch")) return patch_package(argc,argv);
    if(argc>=4 && equal(argv[1],"pack")) return pack_sources(argc,argv);
    if(argc==4 && equal(argv[1],"build")) {
        build_obc(argv[2],argv[3]); puts("바이트코드를 저장했습니다."); return 0;
    }
    if(argc>=4 && equal(argv[1],"run-revisions")) return run_revisions(argc,argv,1);
    task_audit=equal(argv[1],"audit-tasks");
    task_trace=equal(argv[1],"trace-tasks");
    wait_trace=equal(argv[1],"trace-waits");
    file_trace=equal(argv[1],"trace-files");
    int watching=equal(argv[1],"trace-value");
    int result_tree=equal(argv[1],"result-tree"),project_result=equal(argv[1],"result-at");
    operand_trace=equal(argv[1],"trace-operands");
    int tracing=task_audit||task_trace||wait_trace||file_trace||watching||operand_trace;
    int use_core=equal(argv[1],"run-ir")||tracing, dump=equal(argv[1],"ir"), check=equal(argv[1],"check");
    if(argc<3||(!equal(argv[1],"run")&&!project_result&&!result_tree&&!use_core&&!dump&&!check)||((check||dump)&&argc!=3)) { usage(); return 2; }
    int at=3;
    while(task_audit && at<argc) {
        int *flag=equal(argv[at],"--events")?&audit_events:
                  equal(argv[at],"--responsibility")?&audit_responsibility:
                  equal(argv[at],"--require-read")?&audit_require_read:NULL;
        if(!flag) break;
        if(*flag) { usage(); return 2; }
        *flag=1; ++at;
    }
    if(audit_require_read) audit_responsibility=1;
    audit_passes=audit_responsibility&&audit_events;
    if(file_trace&&at<argc&&equal(argv[at],"--effects")) { file_effect_trace=1; ++at; }
    if(operand_trace&&at<argc&&equal(argv[at],"--members")) { member_trace=1; ++at; }
    if(member_trace&&at<argc&&equal(argv[at],"--call-sites")) { caller_trace=1; ++at; }
    const char *watch_label=NULL,*slot_label=NULL;
    if(watching) {
        if(at>=argc) { usage(); return 2; }
        if(equal(argv[at],"--slot")) {
            if(argc-at<3) { usage(); return 2; }
            ++at; watch_label=argv[at++]; slot_label=argv[at++];
        } else watch_label=argv[at++];
    }
    const char *entry=NULL;
    if(at<argc && !equal(argv[at],"--arg")&&!equal(argv[at],"--read-file")&&!equal(argv[at],"--channel-bytes")&&!equal(argv[at],"--chunk-bytes")
       &&!(project_result&&equal(argv[at],"--member"))) entry=argv[at++];
    int options_start=at,selectors=0;
    int input_args[MAX_PARAMS],count=0,budget_set=0,has_grant=0,has_data=0;
    while(at<argc) {
        if(at+1==argc) { usage(); return 2; }
        if(equal(argv[at],"--read-file")||equal(argv[at],"--arg")) {
            if(count==MAX_PARAMS) om_fail("E_ENTRY","시작 함수의 입력 수 한도를 넘었습니다.");
            input_args[count++]=at;
            if(equal(argv[at],"--arg")) has_data=1; else has_grant=1;
        }
        else if(project_result&&equal(argv[at],"--member")) ++selectors;
        else if((equal(argv[at],"--channel-bytes")&&!budget_set)||(equal(argv[at],"--chunk-bytes")&&!chunk_pool.enabled)) {
            int chunks=equal(argv[at],"--chunk-bytes");
            const char *p=argv[at+1]; size_t bytes=0;
            if(!*p) { usage(); return 2; }
            for(;*p;++p) {
                if(!digit(*p)||bytes>(MEMORY_LIMIT-(unsigned)(*p-'0'))/10)
                    om_fail(chunks?"E_CHUNK_BUDGET":"E_CHANNEL_BUDGET","예산은 0~134217728 사이의 바이트 수입니다.");
                bytes=10*bytes+(unsigned)(*p-'0');
            }
            if(chunks) { chunk_pool.enabled=1; chunk_pool.limit=bytes; }
            else { channel_budget=bytes; budget_set=1; }
        } else { usage(); return 2; }
        at+=2;
    }
    if(project_result&&!selectors) { usage(); return 2; }
    int is_package=0; tool_document_location(argv[2]);
    size_t bytes; char *data=read_file_bytes(argv[2],ONS_LIMIT,&bytes);
    const char *artifact_hash=task_audit||wait_trace||file_trace||watching||operand_trace||project_result||result_tree?revision_hash(data,bytes):NULL;
    if(obc_input(argv[2],data,bytes)) {
        if(dump||(use_core&&!tracing)) { usage(); return 2; }
        load_obc(data,bytes); tool_document_location(argv[2]);
        if(check) { puts("바이트코드 형식·명령 검사 통과"); return 0; }
    } else (void)check_text_document(source_text(data,bytes),&is_package);
    Node *watched=watching?select_watch(watch_label,slot_label):NULL;
    if(check) { puts("구조·자료형 검사 통과 (실행 시 오류까지 보장하지 않음)"); return 0; }
    if(dump) { compile_core(-1); print_core(); return 0; }
    int index=count?find_callable(entry):find_entry(entry);
    if(functions[index].params!=count) om_fail("E_ENTRY","시작 함수의 입력 수와 지정한 인자 수가 다릅니다.");
    Expr *literals[MAX_PARAMS]={0};
    for(int k=0;k<count;++k) {
        Type type=functions[index].inputs[k]->declared;
        if(equal(argv[input_args[k]],"--arg")) literals[k]=entry_data(argv[input_args[k]+1],type);
        else if(types[type].family!=F_FILE_SOURCE)
            om_fail("E_ENTRY","--read-file은 파일.읽기권한 입력에만 전달할 수 있습니다.");
    }
    if(has_grant) use_core=1;
    if(use_core&&!loaded_obc) compile_core(index);
    if(watching) watch_file_offsets();
    Value args[MAX_PARAMS]={0}; int slots[MAX_PARAMS];
    if(has_grant&&atexit(file_exit_grants)) om_fail("E_FILE_GRANT","파일 권한의 종료 처리를 준비할 수 없습니다.");
    for(int k=0;k<count;++k) {
        slots[k]=k;
        if(!literals[k]) args[k]=file_grant(functions[index].inputs[k]->declared,k,wargv[input_args[k]+1]);
    }
    use_core=prepare_entry(index,use_core||loaded_obc,args,has_data?literals:NULL);
    char audit_hash[65]={0},audit_inputs[65]={0};
    if(task_audit) {
        audit_prepare();
        memcpy(audit_hash,artifact_hash,65);
    }
    if(task_audit||wait_trace||file_trace||watching||operand_trace) {
        const char *format=caller_trace?"omnis-operands/3":member_trace?"omnis-operands/2":operand_trace?"omnis-operands/1":watching?"omnis-value-watch/1":file_effect_trace?"omnis-file-effects/1":file_trace?"omnis-file-reads/1":"omnis-waits/1";
        if(!task_audit) {
            printf("{\"event\":\"capture\",\"format\":\"%s\",\"artifactSha256\":\"%s\"",format,artifact_hash);
            if(is_package) printf(",\"packageRevision\":\"%s\"",loaded_revision);
        }
        if(has_data) {
            /* Bind even unused data arguments. A file grant is represented
               only by its position; frozen file content is bound by review. */
            Buffer values={0},scalar={0}; append(&values,"[");
            for(int k=0;k<count;++k) {
                if(k) append(&values,",");
                if(literals[k]) result_tree_node(&values,&scalar,args[k],is_package,0); else append(&values,"null");
            }
            append(&values,"]");
            const char *hash=revision_hash(values.data,values.length);
            if(task_audit) memcpy(audit_inputs,hash,65);
            else printf(",\"entryDataSha256\":\"%s\"",hash);
        }
        if(watching) {
            Node *fn=functions[watch_function].node;
            printf(",\"function\":\"%s\",\"unit\":%d,\"slot\":%d,\"parameter\":%s",fn->path_text,fn->unit,watch_slot,
                   watch_slot<functions[watch_function].params?"true":"false");
            if(fn->id) printf(",\"functionId\":\"%s\"",fn->id);
            if(watched) {
                printf(",\"declaration\":\"%s\"",watched->path_text);
                if(watched->id) printf(",\"declarationId\":\"%s\"",watched->id);
            }
        }
        if(audit_events) audit_header(functions[index].node,audit_hash,is_package?loaded_revision:NULL,audit_inputs,has_grant);
        if(!task_audit||audit_events) puts("}");
    }
    Value result=run_prepared_entry(index,use_core,count?args:NULL,count?slots:NULL);
    free(watch_offsets); watch_offsets=NULL;
    DWORD release_error=file_release_grants();
    if(file_effect_trace) {
        if(release_error) om_fail("E_FILE_GRANT_CLOSE","입력 권한을 닫지 못했습니다 (Win32 %lu).",release_error);
        Buffer tree={0},scalar={0}; result_tree_node(&tree,&scalar,result,is_package,0);
        printf("{\"event\":\"result\",\"fileEffects\":%u,\"fileObservations\":%u,\"root\":%s}\n",
               file_cap_events+file_observations,file_observations,tree.data);
        return 0;
    }
    if(project_result||result_tree) {
        if(release_error) om_fail("E_FILE_GRANT_CLOSE","입력 권한을 닫지 못했습니다 (Win32 %lu).",release_error);
        if(result_tree) print_result_tree(result,artifact_hash,is_package);
        else print_result_member(result,argv,options_start,argc,artifact_hash,is_package);
        return 0;
    }
    if(task_audit && release_error) om_fail("E_FILE_GRANT_CLOSE","입력 권한을 닫지 못했습니다 (Win32 %lu).",release_error);
    Buffer out={0}; render_value(&out,result,0);
    if(tracing) {
        if(task_audit&&!audit_events) audit_header(functions[index].node,audit_hash,is_package?loaded_revision:NULL,audit_inputs,has_grant);
        if(!task_audit||audit_events) fputs("{\"event\":\"result\"",stdout);
        printf(",\"started\":%u,\"peak\":%u,\"waits\":%u,\"turns\":%u",
               task_stats.started,task_stats.peak,task_stats.waits,task_stats.turns);
        if(task_audit) audit_counts();
        if(channel_serial) printf(",\"channelParks\":%u",channel_parks);
        if(file_trace||watching||operand_trace) printf(",\"fileObservations\":%u",file_observations);
        if(operand_trace) printf(",\"operandDefinitions\":%u",operand_count);
        if(watching) printf(",\"valueReads\":%u,\"valueWrites\":%u",watch_reads,watch_writes);
        if(chunk_pool.enabled) printf(",\"chunkLimitBytes\":%zu,\"chunkPeakBytes\":%zu,\"chunkParks\":%u,\"chunkRefusals\":%u",
                                     chunk_pool.limit,chunk_pool.peak,chunk_pool.parks,chunk_pool.refusals);
        fputs(",\"value\":",stdout);
        print_core_string(out.data); puts("}");
    } else puts(out.data);
    if(release_error) om_fail("E_FILE_GRANT_CLOSE","입력 권한을 닫지 못했습니다 (Win32 %lu).",release_error);
    if(task_audit && (fflush(stdout)==EOF || ferror(stdout))) om_fail("E_IO","작업 기록을 출력할 수 없습니다.");
    /* This status belongs to the explicit audit command, never to run. */
    return audit_require_read && audit.unread_errors ? 3 : 0;
}
