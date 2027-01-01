/* Type handles are local to a checked document. Stored programs use the
   canonical spelling, so declaration order cannot affect a package revision. */
typedef int Type;
enum { TY_NONE, TY_INTEGER, TY_RATIONAL, TY_BOOLEAN, TY_TEXT, TY_LOGIC, FIRST_COMPOUND };
enum { LOGIC_FALSE, LOGIC_TRUE, LOGIC_UNKNOWN };
typedef enum { F_PLAIN, F_OPTION, F_OBSERVATION, F_RESULT, F_LIST, F_RECORD, F_TASK, F_TASK_REASON, F_START_ERROR, F_STOP_REASON, F_ISSUE, F_FILE_SOURCE, F_FILE_READER, F_FILE_ERROR, F_FILE_RECEIVER, F_CHANNEL_RX, F_CHANNEL_TX, F_CHANNEL_ERROR, F_FILE_CHUNK, F_ARRAY } Family;
enum { ARRAY_LIMIT=1024*1024 };
enum { FILE_CHUNK_LIMIT=4096 };
typedef enum { V_INVALID, V_SOME, V_NONE, V_CONFIRMED, V_UNCONFIRMED, V_OK, V_ERR, V_EXEC_FAILED, V_STOPPED } Variant;
typedef struct {
    Family family;
    Type first,second;
    /* Disjoint by family. Keep both child handles separate: callers
       can walk them even when this type has no children. */
    union {
        unsigned array_length; /* F_ARRAY, including zero. */
        int scalar_key;        /* Machine F_PLAIN only. */
    };
    const char *spelling;
    int depth;
    /* Derived during verification. Excludes the slot's own Value and
       never participates in type identity or the stored program. */
    unsigned channel_bytes:31,channel_arrays:1;
} TypeInfo;
static TypeInfo types[MAX_NODES]={
    [TY_NONE]={.family=F_PLAIN,.spelling=""}, [TY_INTEGER]={.family=F_PLAIN,.spelling="integer"},
    [TY_RATIONAL]={.family=F_PLAIN,.spelling="rational"}, [TY_BOOLEAN]={.family=F_PLAIN,.spelling="boolean"},
    [TY_TEXT]={.family=F_PLAIN,.spelling="text"}, [TY_LOGIC]={.family=F_PLAIN,.spelling="logic"}
};
/* The mutable document is never rebound to a suspended program. Readers
   shared by checking and execution use the selected program, if present.
   Type and function numbers have meaning only inside that program. */
typedef struct { int finite,unknown,width; } TypeTraits;
typedef struct VerifiedProgram {
    struct Function *decls;
    struct CoreFunction *code;
    struct CoreRecord *records;
    const TypeInfo *info;
    const TypeTraits *properties;
    Node *const *names;
    int functions,types,multiple;
} VerifiedProgram;
static int type_count=FIRST_COMPOUND;
enum { type_capacity=MAX_NODES };
static inline const TypeInfo *program_types(const VerifiedProgram *p) { return p?p->info:types; }
static inline int program_type_count(const VerifiedProgram *p) { return p?p->types:type_count; }
static inline const TypeInfo *run_types(void) { return program_types(run_program()); }
static inline int run_type_count(void) { return program_type_count(run_program()); }
static inline int sequence_type_in(const TypeInfo *info,Type t) { return info[t].family==F_LIST||info[t].family==F_ARRAY; }
static inline int sequence_type(Type t) { return sequence_type_in(run_types(),t); }
/* Iteration grants no construction, indexing or mutation operations. */
static inline Type each_element_type_in(const TypeInfo *info,Type t) {
    if(info[t].family==F_FILE_CHUNK) return TY_INTEGER;
    return sequence_type_in(info,t)?info[t].first:TY_NONE;
}
static inline Type each_element_type(Type t) { return each_element_type_in(run_types(),t); }
/* Only zero-based sequences support array.to_list. A chunk contributes
   unsigned bytes, never a file capability or its backing allocation. */
static inline Type to_list_element_in(const TypeInfo *info,Type t) {
    Family f=info[t].family;
    return f==F_ARRAY||f==F_FILE_CHUNK?each_element_type_in(info,t):TY_NONE;
}
static inline Type to_list_element(Type t) { return to_list_element_in(run_types(),t); }
static Type require_each_element(Type t) {
    Type item=each_element_type(t);
    if(!item) om_fail("E_TYPE","각각 반복에는 목록, 배열 또는 파일의 바이트조각이 필요합니다.");
    return item;
}
/* Codes -64..-1 denote signed integers, 1..64 unsigned, 65..128 bit
   strings. These are type keys, independent of the data's bit pattern. */
/* A backend can outlive the document that assigned a type number.
   Keep the rules shared, but let it name the table it is reading. */
static inline int machine_scalar_in(const TypeInfo *info,Type t) { return t>=FIRST_COMPOUND&&info[t].family==F_PLAIN; }
static int machine_scalar(Type t) { return machine_scalar_in(run_types(),t); }
static inline int scalar_key_in(const TypeInfo *info,Type t) { return machine_scalar_in(info,t)?info[t].scalar_key:0; }
static int scalar_key(Type t) { return scalar_key_in(run_types(),t); }
static inline int fixed_in(const TypeInfo *info,Type t) { int k=scalar_key_in(info,t); return k!=0&&k<=64; }
static int fixed(Type t) { return fixed_in(run_types(),t); }
static inline int fixed_signed_in(const TypeInfo *info,Type t) { return scalar_key_in(info,t)<0; }
static int fixed_signed(Type t) { return fixed_signed_in(run_types(),t); }
static inline int fixed_unsigned_in(const TypeInfo *info,Type t) { return fixed_in(info,t)&&!fixed_signed_in(info,t); }
static int fixed_unsigned(Type t) { return fixed_unsigned_in(run_types(),t); }
static inline int bit_width_in(const TypeInfo *info,Type t) { int k=scalar_key_in(info,t); return k>64?k-64:0; }
static int bit_width(Type t) { return bit_width_in(run_types(),t); }
static inline int scalar_width_in(const TypeInfo *info,Type t) { int k=scalar_key_in(info,t); return k>64?k-64:abs(k); }
static int scalar_width(Type t) { return scalar_width_in(run_types(),t); }

static inline int fixed_byte(Type t) { return scalar_key(t)==8; }
static int fixed_head(const char *s) { return equal(s,"signed")||equal(s,"unsigned"); }
static TypeTraits traits[MAX_NODES] = {
    [TY_INTEGER]={1,0,0},[TY_RATIONAL]={1,0,0},[TY_BOOLEAN]={1,0,0},
    [TY_TEXT]={1,0,0},[TY_LOGIC]={1,1,0}
};
static Node *record_decls[MAX_NODES];
static inline Node *const *run_names(void) {
    const VerifiedProgram *p=run_program();
    return p?p->names:record_decls;
}
static inline const TypeTraits *program_traits(const VerifiedProgram *p) { return p?p->properties:traits; }
static inline const TypeTraits *run_traits(void) { return program_traits(run_program()); }
typedef struct TypeUse TypeUse;
struct TypeUse { Reference ref; const char *name; Node *from; const char *qualifier; TypeUse *next; };
static TypeUse *type_uses;
static int stored_type_only;
static Type read_named_type(Parser *p);
static int file_family(Family family) { return family>=F_FILE_SOURCE&&family<=F_FILE_RECEIVER; }
static int channel_end(Family family) { return family==F_CHANNEL_RX||family==F_CHANNEL_TX; }
static inline int channel_scalar_in(const TypeInfo *info,Type t) {
    return t==TY_BOOLEAN||t==TY_LOGIC||machine_scalar_in(info,t);
}
static int channel_scalar(Type t) { return channel_scalar_in(run_types(),t); }
static inline Type option_leaf(const TypeInfo *info,Type t) {
    while(info[t].family==F_OPTION) t=info[t].first;
    return t;
}
/* Classify only the storage required by an endpoint. Keep the full
   item type for matching, ownership, bytecode and nominal identity. */
#ifdef OMNIS_CHANNEL_CHOICES
static int channel_choice(Type t) { return run_types()[t].family==F_OPTION; }
static int channel_array(Type t) { return run_types()[t].family==F_ARRAY; }
static Type channel_leaf(Type t) { return option_leaf(run_types(),t); }
/* An endpoint can name an array of a forward-declared record. Check
   every wrapper here, then the actual fields once declarations exist.
   The wire profile still distinguishes an array from a bare record. */
static Type channel_content(Type t) {
    while(run_types()[t].family==F_OPTION||channel_array(t)) t=run_types()[t].first;
    return t;
}
static int channel_shape(Type t) {
    Type leaf=channel_content(t);
    return channel_scalar(leaf)||run_types()[leaf].family==F_RECORD||run_types()[leaf].family==F_FILE_CHUNK;
}
#else
/* Keep the bootstrap's original membership checks in place. */
#define channel_choice(t) 0
#define channel_array(t) 0
#define channel_leaf(t) (t)
#define channel_content(t) (t)
#define channel_shape(t) (channel_scalar(t)||types[t].family==F_RECORD||types[t].family==F_FILE_CHUNK)
#endif
static int channel_element(Type t);
static inline int carries_result_in(const VerifiedProgram *p,Type type) { return program_traits(p)[type].width!=0; }
static inline int carries_result(Type type) { return carries_result_in(run_program(),type); }
static TypeTraits compound_traits(Family family,Type a,Type b) {
    if(family>=F_CHANNEL_RX||file_family(family)||family==F_TASK||family==F_START_ERROR||family==F_STOP_REASON||family==F_ISSUE) return (TypeTraits){1,0,0};
    return (TypeTraits){
        family!=F_RESULT||run_traits()[a].finite||run_traits()[b].finite,
        family==F_OBSERVATION||run_traits()[a].unknown||run_traits()[b].unknown,
        family==F_RESULT||carries_result(a)||carries_result(b)
    };
}
static const char *const family_words[]={"","option","observation","result","list","record","task","task_reason","task.start_error","task.stop_reason","task.issue","file.source","file.reader","file.error","file.receiver","channel.receive_end","channel.send_end","channel.error","file.chunk","array"};
static const struct { const char *word,*korean; Family family; int side; } variants[]={
    {"","",F_PLAIN,0},{"some","있음",F_OPTION,0},{"none","없음",F_OPTION,1},
    {"confirmed","확인",F_OBSERVATION,0},{"unknown_value","미확인",F_OBSERVATION,1},
    {"ok","성공",F_RESULT,0},{"err","실패",F_RESULT,1},
    {"execution_failed","실행실패",F_TASK_REASON,0},{"stopped","작업중단",F_TASK_REASON,1}
};
static Family family_word(const char *word) {
    for(int i=F_OPTION;i<=F_LIST;++i) if(equal(word,family_words[i])) return (Family)i;
    if(equal(word,"task")) return F_TASK;
    if(equal(word,"task_reason")) return F_TASK_REASON;
    if(equal(word,"array")) return F_ARRAY;
    return F_PLAIN;
}
static Variant variant_word(const char *word) {
    for(int i=V_SOME;i<=V_STOPPED;++i) if(equal(word,variants[i].word)) return (Variant)i;
    return V_INVALID;
}
static inline Type payload_type_in(const TypeInfo *info,Type type,Variant tag) {
    if(!type||!tag||info[type].family!=variants[tag].family)
        om_fail("E_TYPE","%s 갈래를 %s 값에서 사용할 수 없습니다.",variants[tag].korean,info[type].spelling);
    return variants[tag].side ? info[type].second : info[type].first;
}
static Type payload_type(Type type,Variant tag) { return payload_type_in(run_types(),type,tag); }
/* A literal can name additional types even on its way to a type error.
   The caller lends one bounded workspace after freezing the decoder's
   output. Never change the document count or any verified table. */
#if defined(OMNIS_GENERATOR_EXPORT) && defined(OMNIS_SOURCE_COMPILER)
typedef struct EntryTypes {
    VerifiedProgram program;
    TypeInfo *info;
    TypeTraits *properties;
    Node **names;
} EntryTypes;
#endif
static Type append_type(TypeInfo info,TypeTraits properties) {
#if defined(OMNIS_GENERATOR_EXPORT) && defined(OMNIS_SOURCE_COMPILER)
    if(run_program()) {
        EntryTypes *entry=task_run->entry_types;
        if(!entry || &entry->program!=run_program())
            om_fail("E_INTERNAL","실행 중인 프로그램의 자료형을 추가할 수 없습니다.");
        VerifiedProgram *p=&entry->program;
        int n=p->types;
        if(p->info!=entry->info) {
            memcpy(entry->info,p->info,(size_t)n*sizeof(*entry->info));
            memcpy(entry->properties,p->properties,(size_t)n*sizeof(*entry->properties));
            memcpy(entry->names,p->names,(size_t)n*sizeof(*entry->names));
            p->info=entry->info; p->properties=entry->properties; p->names=entry->names;
        }
        entry->info[n]=info;
        entry->properties[n]=properties;
        entry->names[n]=NULL;
        return p->types++;
    }
#endif
    types[type_count]=info;
    traits[type_count]=properties;
    return type_count++;
}
static Type compound_type(Family family,Type first,Type second) {
    if(family==F_OBSERVATION) second=TY_TEXT;
    if(family==F_TASK_REASON) second=compound_type(F_STOP_REASON,0,0);
    const TypeInfo *info=run_types();
    for(int i=FIRST_COMPOUND;i<run_type_count();++i)
        if(info[i].family==family && info[i].first==first && info[i].second==second) return i;
    int depth=1+(info[first].depth>info[second].depth?info[first].depth:info[second].depth);
    size_t bytes=strlen(family_words[family])+strlen(info[first].spelling)+4;
    if(family==F_RESULT||family==F_TASK) bytes+=strlen(info[second].spelling);
    if(depth>32||bytes>8192||run_type_count()>=type_capacity) om_fail("E_RESOURCE","합성 자료형의 크기 한도를 넘었습니다.");
    char *spelling=om_alloc(bytes);
    if(file_family(family)||family==F_FILE_CHUNK||family==F_CHANNEL_ERROR||family==F_START_ERROR||family==F_STOP_REASON||family==F_ISSUE) snprintf(spelling,bytes,"%s",family_words[family]);
    else if(family==F_RESULT||family==F_TASK) snprintf(spelling,bytes,"%s<%s,%s>",family_words[family],info[first].spelling,info[second].spelling);
    else snprintf(spelling,bytes,"%s<%s>",family_words[family],info[first].spelling);
    return append_type((TypeInfo){.family=family,.first=first,.second=second,.spelling=spelling,.depth=depth},
                       compound_traits(family,first,second));
}
static int task_program(void) {
    const TypeInfo *info=run_types();
    for(int k=FIRST_COMPOUND;k<run_type_count();k++) if(info[k].family==F_TASK||info[k].family==F_ISSUE||channel_end(info[k].family)) return 1;
    return 0;
}
static int task_types_present(void) {
    for(int k=FIRST_COMPOUND;k<type_count;k++) if(types[k].family>=F_TASK&&types[k].family<=F_FILE_CHUNK) return 1;
    return 0;
}
static inline int is_wait_type_in(const TypeInfo *info,Type type,Type ticket) {
    Type reason=info[type].second;
    return info[ticket].family==F_TASK&&info[type].family==F_RESULT&&info[reason].family==F_TASK_REASON&&
           info[type].first==info[ticket].first&&info[reason].first==info[ticket].second;
}
static inline int is_wait_type(Type type,Type ticket) { return is_wait_type_in(run_types(),type,ticket); }
static inline Type task_wait_type_in(const VerifiedProgram *p,Type ticket) {
    const TypeInfo *info=program_types(p);
    for(int k=FIRST_COMPOUND;k<program_type_count(p);k++) if(is_wait_type_in(info,k,ticket)) return k;
    return TY_NONE;
}
static inline Type task_wait_type(Type ticket) { return task_wait_type_in(run_program(),ticket); }
static inline int is_start_type_in(const VerifiedProgram *p,Type type,Type output) {
    const TypeInfo *info=program_types(p);
    Type ticket=info[type].first;
    return info[type].family==F_RESULT&&info[info[type].second].family==F_START_ERROR&&
        info[ticket].family==F_TASK&&info[output].family==F_RESULT&&info[ticket].first==info[output].first&&
        info[ticket].second==info[output].second&&task_wait_type_in(p,ticket);
}
static inline int is_start_type(Type type,Type output) { return is_start_type_in(NULL,type,output); }
/* Resolve the callback's private completion envelope from checked types.
   The caller receives a registration acknowledgement, never a waitable
   ticket for a callback whose owner has not started closing. */
static inline Type cleanup_wait_type_in(const VerifiedProgram *p,Type output) {
    const TypeInfo *info=program_types(p);
    if(info[output].family!=F_RESULT || carries_result_in(p,info[output].first)) return TY_NONE;
    for(Type i=FIRST_COMPOUND;i<program_type_count(p);++i) {
        Type reason=info[i].second;
        if(info[i].family==F_RESULT && info[i].first==info[output].first &&
           info[reason].family==F_TASK_REASON && info[reason].first==info[output].second) return i;
    }
    return TY_NONE;
}
static inline Type cleanup_wait_type(Type output) { return cleanup_wait_type_in(run_program(),output); }
static inline Type file_close_wait_type_in(const VerifiedProgram *p,Type error) {
    const TypeInfo *info=program_types(p);
    for(Type i=FIRST_COMPOUND;i<program_type_count(p);++i) {
        Type reason=info[i].second;
        if(info[i].family==F_RESULT&&info[i].first==TY_BOOLEAN&&
           info[reason].family==F_TASK_REASON&&info[reason].first==error) return i;
    }
    return TY_NONE;
}
static inline Type file_close_wait_type(Type error) { return file_close_wait_type_in(run_program(),error); }
static inline int is_cleanup_type_in(const VerifiedProgram *p,Type type,Type output) {
    const TypeInfo *info=program_types(p);
    return info[type].family==F_RESULT && info[type].first==TY_BOOLEAN &&
        info[info[type].second].family==F_START_ERROR && cleanup_wait_type_in(p,output);
}
static inline int is_cleanup_type(Type type,Type output) { return is_cleanup_type_in(NULL,type,output); }
static inline int matchable_in(const TypeInfo *info,Type t) {
    Family family=info[t].family;
    return (family>=F_OPTION&&family<=F_RESULT)||family==F_TASK_REASON;
}
static inline int matchable(Type t) { return matchable_in(run_types(),t); }
static Type scalar_type(int bits) {
    for(int i=FIRST_COMPOUND;i<run_type_count();++i) if(scalar_key(i)==bits) return i;
    if(run_type_count()>=type_capacity) om_fail("E_RESOURCE","자료형 수가 한도를 넘었습니다.");
    char *s=om_alloc(24);
    snprintf(s,24,"%s<%d>",bits>64?"bits":bits<0?"signed":"unsigned",bits>64?bits-64:abs(bits));
    return append_type((TypeInfo){.family=F_PLAIN,.scalar_key=bits,.spelling=s},(TypeTraits){1,0,0});
}
static Type machine_type(int bits) {
    if(bits==0||bits>64||bits< -64) om_fail("E_WIDTH","정수의 폭은 1부터 64비트까지 지원합니다.");
    return scalar_type(bits);
}
static Type bits_type(int width) {
    if(width<1||width>64) om_fail("E_WIDTH","비트열은 1부터 64칸까지 지원합니다.");
    return scalar_type(width+64);
}
static TypeTraits array_traits(Type item,unsigned length) {
    if(!length) return (TypeTraits){1,0,0};
    return (TypeTraits){run_traits()[item].finite,run_traits()[item].unknown,carries_result(item)};
}
static Type array_type(Type item,unsigned length) {
    const TypeInfo *info=run_types();
    for(Type t=FIRST_COMPOUND;t<run_type_count();++t)
        if(info[t].family==F_ARRAY&&info[t].first==item&&info[t].array_length==length) return t;
    size_t bytes=strlen(info[item].spelling)+24;
    if(length>ARRAY_LIMIT||run_type_count()>=type_capacity||info[item].depth>=32||bytes>8192)
        om_fail("E_RESOURCE","고정 배열 자료형의 크기 한도를 넘었습니다.");
    char *name=om_alloc(bytes);
    snprintf(name,bytes,"array<%s,%u>",info[item].spelling,length);
    return append_type((TypeInfo){.family=F_ARRAY,.first=item,.array_length=length,
                                  .spelling=name,.depth=info[item].depth+1},array_traits(item,length));
}
/* A packed port/register has element zero in the least significant bits.
   Zero means this type has no representation in one nonempty 64-bit word. */
static inline int packed_width_in(const TypeInfo *info,Type t) {
    if(machine_scalar_in(info,t)) return scalar_width_in(info,t);
    if(t==TY_BOOLEAN) return 1;
    if(info[t].family!=F_ARRAY) return 0;
    int part=packed_width_in(info,info[t].first);
    return part&&info[t].array_length<=64u/(unsigned)part?(int)info[t].array_length*part:0;
}
static int packed_width(Type t) { return packed_width_in(run_types(),t); }
static Type read_type(Parser *p,int depth) {
    if(depth>32) om_fail("E_RESOURCE","자료형 중첩 한도를 넘었습니다.");
    if(qualified(p)||peek(p)->kind==T_QUOTED||(p->pos+2<p->n&&punctuation(&p->t[p->pos+1],"@")&&p->t[p->pos+2].kind==T_STRING))
        return read_named_type(p);
    int start=p->pos;
    if(peek(p)->kind==T_NAME && equal(member_name(peek(p)->s),"channel")) {
        Parser probe=*p; (void)read_word(&probe,1);
        if(punctuation(peek(&probe),".")) {
            *p=probe; mark_word(p,start); ++p->pos;
            int at=p->pos; const char *part=read_word(p,1); mark_word(p,at);
            if(equal(part,"error")) return compound_type(F_CHANNEL_ERROR,0,0);
            if(!equal(part,"send_end")&&!equal(part,"receive_end")) om_fail("E_CHANNEL_TYPE","연결의 송신끝·수신끝·오류 종류를 확인하세요.");
            expect(p,"<"); Type item=read_type(p,depth+1); expect(p,">");
            /* Nominal record fields may be declared later in this document. */
            if(!channel_shape(item))
                om_fail("E_CHANNEL_TYPE","연결 항목은 크기가 정해진 값 또는 묶음이어야 합니다.");
            return compound_type(equal(part,"send_end")?F_CHANNEL_TX:F_CHANNEL_RX,item,0);
        }
    }
    if(peek(p)->kind==T_NAME && equal(member_name(peek(p)->s),"file")) {
        Parser probe=*p; (void)read_word(&probe,1);
        if(punctuation(peek(&probe),".")) {
            mark_word(&probe,start); *p=probe; ++p->pos;
            int at=p->pos; const char *part=read_word(p,1); mark_word(p,at);
            if(equal(part,"chunk")) return compound_type(F_FILE_CHUNK,0,0);
            for(int k=F_FILE_SOURCE;k<=F_FILE_RECEIVER;++k)
                if(equal(part,family_words[k]+5)) return compound_type((Family)k,0,0);
            om_fail("E_FILE_TYPE","파일의 읽기권한·읽기표·인수권·오류 자료형을 확인하세요.");
        }
    }
    const char *name=word(p);
    if((fixed_head(name)||equal(name,"bits"))&&punctuation(peek(p),"<")) {
        mark_word(p,start); ++p->pos;
        Token *w=peek(p);
        if(w->kind!=T_NUMBER||strlen(w->s)>2||!digit(w->s[0])||w->s[0]=='0'||
           (w->s[1]&&!digit(w->s[1]))) om_fail("E_WIDTH","폭은 1에서 64까지의 십진 정수로 쓰세요.");
        ++p->pos; expect(p,">");
        if(equal(name,"bits")) return bits_type(atoi(w->s));
        return machine_type((equal(name,"signed")?-1:1)*atoi(w->s));
    }
    Family family=family_word(name);
    if(family==F_TASK&&punctuation(peek(p),".")) {
        mark_word(p,start); ++p->pos; int slot=p->pos; const char *part=read_word(p,1); mark_word(p,slot);
        if(equal(part,"issue")) return compound_type(F_ISSUE,0,0);
        if(equal(part,"start_error")) return compound_type(F_START_ERROR,0,0);
        if(equal(part,"stop_reason")) return compound_type(F_STOP_REASON,0,0);
        om_fail("E_TYPE","작업의 시작실패 또는 중단사유 자료형이 필요합니다.");
    }
    if((family==F_TASK||family==F_TASK_REASON||family==F_ARRAY)&&!punctuation(peek(p),"<")) {
        p->pos=start; return read_named_type(p);
    }
    if(!family) {
        for(int i=TY_INTEGER;i<FIRST_COMPOUND;++i) if(equal(name,run_types()[i].spelling)) {
            mark_word(p,start); return i;
        }
        p->pos=start; return read_named_type(p);
    }
    mark_word(p,start);
    expect(p,"<");
    Type first=read_type(p,depth+1),second=TY_NONE;
    if(family==F_ARRAY) {
        expect(p,","); Token *size=peek(p);
        if(size->kind!=T_NUMBER||strlen(size->s)>7||!size->s[0]||(size->s[0]=='0'&&size->s[1]))
            om_fail("E_ARRAY_SIZE","배열 길이는 0부터 1048576까지의 십진 정수로 적으세요.");
        unsigned length=0;
        for(const char *s=size->s;*s;++s) {
            if(!digit(*s)) om_fail("E_ARRAY_SIZE","배열 길이는 십진 정수여야 합니다.");
            length=10*length+(unsigned)(*s-'0');
        }
        if(length>ARRAY_LIMIT) om_fail("E_ARRAY_SIZE","배열 길이가 이 실행기의 한도를 넘었습니다.");
        ++p->pos; expect(p,">"); return array_type(first,length);
    }
    if(family==F_RESULT||family==F_TASK) { expect(p,","); second=read_type(p,depth+1); }
    expect(p,">");
    return compound_type(family,first,second);
}
static Type stored_type(const char *text) {
    Parser p=lex(text,task_run->site.line,0);
    stored_type_only=1;
    Type t=read_type(&p,0);
    stored_type_only=0;
    if(p.pos!=p.n||!equal(text,types[t].spelling)) om_fail("E_PACKAGE","저장한 자료형의 정규 표기를 확인하세요.");
    return t;
}
