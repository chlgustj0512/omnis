/* OBC1 seed profile. The opcode table, UTF-8 and unsigned varints are the
   wire format. No host addresses, native structs or source text are dumped. */
static const char obc_magic[]="OBC1\r\n\032\n";
/* Duplicate numeric keys redeclare an enumerator. The bounded forward
   array rejects gaps or out-of-range numbers at compile time. */
enum {
#define OM_CODE(op, id, name, feature, fields) OBC_PRESENT_##id,
#define OM_LOCAL(op, name)
#include "../ir/instructions.inc"
#undef OM_LOCAL
#undef OM_CODE
    OBC_STORED_COUNT
};
static const CoreOp obc_ops[OBC_STORED_COUNT]={
#define OM_CODE(op, id, name, feature, fields) [id]=op,
#define OM_LOCAL(op, name)
#include "../ir/instructions.inc"
#undef OM_LOCAL
#undef OM_CODE
};
static const int obc_numbers[]={
#define OM_CODE(op, id, name, feature, fields) [op]=id,
#define OM_LOCAL(op, name) [op]=-1,
#include "../ir/instructions.inc"
#undef OM_LOCAL
#undef OM_CODE
};
static const char *const obc_primitives[]={
    "+","-","*","/","%","^","=","!=","<",">","<=",">=","and","or","not",
    "length","at","append","structural_equal",
    "of","checked","wrap","saturate","widen","wrap_add","wrap_sub","wrap_mul",
    "saturate_add","saturate_sub","saturate_mul",
    "bit_and","bit_or","bit_xor","bit_not","shift_left","shift_right","concat","slice","reinterpret",
    "byte_length","byte_at","join","from_utf8","from_number","exact_decimal","find_any"
};
#define OBC_COUNT(a) ((int)(sizeof(a)/sizeof((a)[0])))
enum { OBC_OPCODE=31, OBC_SAME_LOCATION=32, OBC_UNTYPED=64 };
#if defined(OMNIS_PORTABLE) && defined(OMNIS_BOOTSTRAP_NATIVE)
#define OM_WIRE_HOST 1
#endif
typedef struct ObcStream {
#if defined(OM_PROFILE_CLIENT) || defined(OM_WIRE_HOST)
    struct TypeTrace *trace;
#endif
#ifdef OM_WIRE_HOST
    struct WireBatch *writer;
    struct ObcStream *mirror;
#endif
    const unsigned char *cursor,*end; Buffer out;
    Node **origins; int origin_count,declarations,version,scoped,machine,tasks,groups,cleanups,files,handoff,channels,record_channels,chunks;
    int list_replace,arrays,text_ops,text_build;
#ifdef OMNIS_SOURCE_COMPILER
    int multiple;
#endif
} ObcStream;
static void obc_expect(int ok) {
    if(!ok) om_fail("E_OBC","바이트코드 파일의 형식·범위·자료형을 확인하세요.");
}
#if defined(OM_PROFILE_CLIENT) || defined(OM_WIRE_HOST)
#include "../bootstrap/portable/type_table.inc"
#else
#define table_begin(s) ((void)0)
#define headers_begin(s) ((void)0)
#define table_role(s,step) ((void)0)
#define table_end(s,count) ((void)0)
#endif
#include "obc_flow.inc"
#ifdef OM_WIRE_HOST
static int obc_uint(ObcStream *s,int value,int maximum);
#include "../bootstrap/portable/writer.inc"
#endif
static int obc_uint(ObcStream *s,int value,int maximum) {
    if(s->cursor) {
#if defined(OM_PROFILE_CLIENT) || defined(OM_WIRE_HOST)
        const unsigned char *p=s->cursor;
#endif
        unsigned result=0;
        for(unsigned shift=0;shift<=28;shift+=7) {
            obc_expect(s->cursor<s->end);
            unsigned byte=*s->cursor++;
            if(shift==28) obc_expect(byte<=7);
            result|=(byte&127u)<<shift;
            if(byte<128) {
                obc_expect((!shift||byte!=0)&&result<=(unsigned)maximum);
#if defined(OM_PROFILE_CLIENT) || defined(OM_WIRE_HOST)
                if(s->trace) return table_number(s,p,(int)result);
#endif
                return (int)result;
            }
        }
        om_fail("E_OBC","바이트코드 정수 표기가 너무 깁니다.");
    }
    obc_expect(value>=0&&value<=maximum);
#ifdef OM_WIRE_HOST
    if(s->mirror) {
        if(obc_uint(s->mirror,0,maximum)!=value)
            om_fail("E_LAYOUT","기록된 숫자나 위치가 원본과 다릅니다.");
        return value;
    }
    if(s->writer) {
        wire_put(s,(OmWireCell){.form=OM_WIRE_UINT,.value=(unsigned)value});
        return value;
    }
#endif
    unsigned v=(unsigned)value;
    do { char b=(char)((v&127u)|(v>=128?128u:0u)); append_bytes(&s->out,&b,1); v>>=7; } while(v);
    return value;
}
static const char *obc_string(ObcStream *s,const char *text) {
    int size=obc_uint(s,text?(int)strlen(text):0,1024*1024);
#ifdef OM_WIRE_HOST
    if(s->mirror) {
        if(s->mirror->end-s->mirror->cursor<size || (size&&memcmp(s->mirror->cursor,text,(size_t)size)))
            om_fail("E_LAYOUT","기록된 글자나 원본 식별자가 일치하지 않습니다.");
        s->mirror->cursor+=size;
        return text;
    }
    if(s->writer) {
        if(size) s->writer->payload[s->writer->count-1]=text;
        return text;
    }
#endif
    if(!s->cursor) { if(size) append_bytes(&s->out,text,(size_t)size); return text; }
    obc_expect(s->end-s->cursor>=size);
    const char *data=(const char *)s->cursor; s->cursor+=size;
    if(!size) return "";
    obc_expect(!memchr(data,0,(size_t)size)&&MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,data,size,NULL,0)>0);
    return om_copy(data,(size_t)size);
}
#ifdef OM_WIRE_HOST
#include "../bootstrap/portable/layout.inc"
#endif
static int wire_type(ObcStream *s,Type t) {
    Type got=obc_uint(s,t,type_count-1); obc_expect(got!=TY_NONE); return got;
}
static const char *obc_name(ObcStream *s,const char *name) {
    name=obc_string(s,name);
    obc_expect(name&&*name);
    if(s->cursor) {
        /* Only the UTF-8 name belongs to the program. */
        Allocation *base=allocations; size_t before=allocated;
        int normalized=IsNormalizedString(NormalizationC,wide(name),-1);
        release_since(base,before);
        obc_expect(normalized);
    }
    return name;
}
/* Version 1 stays byte-identical for programs without module declarations.
   Version 2 attaches a scope to each nominal and function declaration. */
static void obc_scope(ObcStream *s,Node *n,int record) {
    if(s->version==1) return;
    table_role(s,TT_SCOPE);
    int scope=obc_uint(s,n->module?declaration_scope(n)+1:0,S_PUBLIC+1+(record?MODULE_CONSTRUCT:0));
    if(scope&MODULE_CONSTRUCT) {
        obc_expect(record&&scope!=MODULE_CONSTRUCT);
        n->module_construct=1;
        scope-=MODULE_CONSTRUCT;
    }
    if(!scope) return;
    s->scoped=1;
    n->visibility=scope-1;
    table_role(s,TT_MODULE);
    n->module=obc_name(s,n->module);
    obc_expect(!strchr(n->module,':'));
}
static int obc_path(const char *p) {
    for(int depth=0;depth<OM_PATH_DEPTH;++depth) {
        if(*p<'1'||*p>'9') return 0;
        int part=0;
        while(digit(*p)) { if(part>100000) return 0; part=part*10+(*p++-'0'); }
        if(part>1000000) return 0;
        if(!*p) return 1;
        if(*p++!='-') return 0;
    }
    return 0;
}
static const char *obc_basename(const char *path) {
    const char *base=path;
    for(const char *p=path;*p;++p) if(*p=='/'||*p=='\\') base=p+1;
    return base;
}
#ifdef OMNIS_SOURCE_COMPILER
/* The first name stays in the ordinary origin section. The optional
   directory uses a reserved value outside the old entry charge range so
   readers without source boundaries reject the image before execution. */
enum { OBC_SOURCES=1000001 };
typedef struct { const char *path,*label; char *text; int first; } AppSource;
static int compare_source_labels(const void *a,const void *b) {
    return _stricmp(*(const char *const *)a,*(const char *const *)b);
}
static int unique_source_labels(AppSource *files,int count) {
    const char **labels=om_alloc((size_t)count*sizeof(*labels));
    for(int i=0;i<count;i++) {
        const char *name=files[i].label;
        if(!*name || obc_basename(name)!=name || strchr(name,':')) return 0;
        for(const char *p=name;*p;++p) if((unsigned char)*p<32) return 0;
        labels[i]=name;
    }
    qsort(labels,(size_t)count,sizeof(*labels),compare_source_labels);
    for(int i=1;i<count;i++) if(!compare_source_labels(labels+i-1,labels+i)) return 0;
    return 1;
}
static void source_directory(ObcStream *s,AppSource *files,int count) {
    for(int i=1;i<count;i++) {
        files[i].first=obc_uint(s,files[i].first,OM_ORIGIN_LIMIT);
        obc_expect(files[i].first>files[i-1].first);
        files[i].label=obc_string(s,files[i].label);
    }
}
static void source_origins(ObcStream *s,AppSource *files,int count) {
    if(s->cursor) {
        files[0].label=s->origins[0]->filename;
        obc_expect(unique_source_labels(files,count));
    }
    int part=0,linked=0;
    for(int k=0;k<s->origin_count;k++) {
        Node *n=s->origins[k];
        if(n->unit) { linked=1; continue; }
        obc_expect(!linked);
        if(part+1<count && k==files[part+1].first) part++;
        if(s->cursor) n->filename=files[part].label;
        else obc_expect(n->filename==files[part].path);
    }
    obc_expect(part+1==count);
}
#ifdef OMNIS_BOOTSTRAP_NATIVE
static AppSource *app_sources;
static int app_source_count;
#endif
#endif
static void obc_origins(ObcStream *s,const char *source) {
    const char *label=obc_string(s,source);
    obc_expect(label&&*label&&obc_basename(label)==label);
    for(const char *p=label;*p;++p) obc_expect((unsigned char)*p>=32);
#ifdef OM_GROW_DOCUMENT
    s->origin_count=obc_uint(s,node_count,OM_ORIGIN_LIMIT);
    /* Even an empty spelling needs two lengths and a line. Reject bogus
       counts before reserving the table or unpacking any source positions. */
    if(s->cursor) obc_expect(s->origin_count<=(s->end-s->cursor)/3);
    DocumentIds origin_ids={0};
#else
    s->origin_count=obc_uint(s,node_count,MAX_NODES);
#endif
    obc_expect(s->origin_count>0);
    s->origins=om_alloc((size_t)s->origin_count*sizeof(*s->origins));
    if(!s->cursor) for(int n=0;n<node_count;++n) s->origins[nodes[n]->document_index]=nodes[n];
    for(int k=0;k<s->origin_count;++k) {
        Node *n=s->cursor?om_alloc(sizeof(*n)):s->origins[k];
        const char *path=obc_string(s,n->path_text),*id=obc_string(s,n->id);
        int line=obc_uint(s,n->line,1024*1024+1); obc_expect(line>0&&obc_path(path));
        int unit=s->version>=3?obc_uint(s,n->unit,active_lock->units):0;
        if(s->cursor) {
            n->line=line; n->path_text=path; n->unit=unit; n->document_index=k;
            n->filename=unit?active_lock->libs[unit].label:label; n->id=*id?validate_id(id):NULL;
            int validate_ids=s->version>=3;
#ifdef OMNIS_SOURCE_COMPILER
            validate_ids|=s->multiple;
#endif
            if(validate_ids) {
                obc_expect(!unit || n->id);
#ifdef OM_GROW_DOCUMENT
                if(n->id) obc_expect(document_unique(&origin_ids,s->origin_count,n->id));
#else
                if(n->id) for(int j=0;j<k;++j) {
                    const char *prior=s->origins[j]->id;
                    obc_expect(!prior||!equal(n->id,prior));
                }
#endif
            }
            s->origins[k]=n;
        }
    }
}
static Node *obc_origin(ObcStream *s,Node *n) {
    int at=obc_uint(s,n?n->document_index:0,s->origin_count-1);
    return s->origins[at];
}
static void obc_types(ObcStream *s) {
    table_begin(s);
    table_role(s,TT_COUNT);
    int count=obc_uint(s,type_count,MAX_NODES);
    obc_expect(count>=FIRST_COMPOUND);
    if(s->cursor) core_records=om_alloc((size_t)count*sizeof(*core_records));
    for(Type t=FIRST_COMPOUND;t<count;++t) {
        Family max_family=s->chunks?F_FILE_CHUNK:s->channels?F_CHANNEL_ERROR:s->handoff?F_FILE_RECEIVER:s->files?F_FILE_ERROR:s->groups?F_ISSUE:s->tasks?F_STOP_REASON:F_RECORD;
        table_role(s,TT_KIND);
        Family family=(Family)obc_uint(s,s->cursor?0:types[t].family,s->arrays?F_ARRAY:max_family);
        obc_expect(family<=max_family||(s->arrays&&family==F_ARRAY));
        if(family==F_ARRAY) {
            table_role(s,TT_FIRST);
            Type item=obc_uint(s,s->cursor?0:types[t].first,t-1); obc_expect(item);
            table_role(s,TT_SECOND);
            int length=obc_uint(s,s->cursor?0:(int)types[t].array_length,ARRAY_LIMIT);
            if(s->cursor) obc_expect(array_type(item,(unsigned)length)==t);
        } else if(family==F_PLAIN) {
            obc_expect(s->machine);
            int code=s->cursor?0:bit_width(t)?127+bit_width(t):2*(scalar_width(t)-1)+(fixed_signed(t));
            table_role(s,TT_MACHINE);
            code=obc_uint(s,code,(s->machine&2)?191:127);
            if(s->cursor) {
                if(code>=128) obc_expect(bits_type(code-127)==t);
                else obc_expect((s->machine&1)&&machine_type((1+code/2)*((code&1)?-1:1))==t);
            }
        } else if(family==F_RECORD) {
            Node *r=s->cursor?om_alloc(sizeof(*r)):record_decls[t];
            table_role(s,TT_NAME);
            const char *name=obc_name(s,r->name);
            if(s->version>=3) {
                table_role(s,TT_ORIGIN);
                Node *origin=obc_origin(s,r);
                if(s->cursor) *r=*origin;
            }
            obc_scope(s,r,1);
            table_role(s,TT_FIELDS);
            int fields=obc_uint(s,r->slot,MAX_NODES);
            s->declarations+=1+fields; obc_expect(s->declarations<=s->origin_count);
            if(s->cursor) {
                obc_expect(type_count==t&&!find_record(name,NULL,r->module,r->unit));
                r->kind=K_RECORD; r->name=name; r->slot=fields;
                if(s->version<3) { r->filename=task_run->site.file; r->path_text="-"; r->line=1; }
                attach_import(r);
                r->next=roots; roots=r;
                register_record_type(r);
                core_records[t]=(CoreRecord){fields,om_alloc((size_t)fields*sizeof(Type))};
            }
            Node **next=&r->child;
            for(int p=0;p<fields;++p) {
                Node *field=s->cursor?om_alloc(sizeof(*field)):*next;
                table_role(s,TT_FIELD);
                const char *field_name=obc_name(s,field->name);
                table_role(s,TT_REFERENCE);
                Type ft=obc_uint(s,field->declared,count-1); obc_expect(ft);
                if(s->cursor) {
                    for(Node *prior=r->child;prior;prior=prior->next) obc_expect(!equal(prior->name,field_name));
                    field->name=field_name; field->slot=p; field->declared=ft; *next=field;
                    core_records[t].fields[p]=ft;
                }
                next=&field->next;
            }
        } else {
            obc_expect((family>=F_OPTION&&family<=F_LIST)||(s->tasks&&family>=F_TASK));
            table_role(s,TT_FIRST);
            int a=obc_uint(s,s->cursor?0:types[t].first,t-1);
            table_role(s,TT_SECOND);
            int b=obc_uint(s,s->cursor?0:types[t].second,t-1);
            if(channel_end(family)) {
                Type leaf=channel_leaf(a);
                obc_expect(!b&&channel_shape(a));
                if(types[leaf].family==F_RECORD) obc_expect(s->record_channels);
                if(types[leaf].family==F_FILE_CHUNK) obc_expect(s->chunks);
                if(types[leaf].family==F_ARRAY) obc_expect(s->arrays);
            }
            else if(file_family(family)||family==F_FILE_CHUNK||family==F_CHANNEL_ERROR||family==F_START_ERROR||family==F_STOP_REASON||family==F_ISSUE) obc_expect(!a&&!b);
            else obc_expect(a&&(family==F_RESULT||family==F_TASK?b!=0:family==F_TASK_REASON?types[b].family==F_STOP_REASON:
                              family==F_OBSERVATION?b==TY_TEXT:b==0));
            if(s->cursor) obc_expect(compound_type(family,a,b)==t);
        }
    }
    table_end(s,count);
    if(s->cursor) {
        for(Node *r=roots;r;r=r->next)
            for(Node *field=r->child;field;field=field->next) check_type_access(r,field->declared,1);
        refresh_record_traits();
        for(Type t=FIRST_COMPOUND;t<count;++t)
            if(channel_end(types[t].family)) obc_expect(channel_element(types[t].first));
    }
}
static void obc_literal(ObcStream *s,CoreInst *i) {
    Value *v=s->cursor?om_alloc(sizeof(*v)):NULL; Type t=i->type;
    if(bit_width(t)) {
        int bytes=(bit_width(t)+7)/8;
        if(v) {
            obc_expect(s->end-s->cursor>=bytes);
            uint64_t n=0;
            for(int j=0;j<bytes;j++) n|=(uint64_t)(*s->cursor++)<<(8*j);
            obc_expect(n<=fixed_mask(bit_width(t)));
            v->number=bit_number(n);
#ifdef OM_WIRE_HOST
        } else if(s->mirror) {
            ObcStream *m=s->mirror;
            obc_expect(m->end-m->cursor>=bytes);
            for(int j=0;j<bytes;j++)
                obc_expect(*m->cursor++==(unsigned char)(i->literal->number.n>>(8*j)));
        } else if(s->writer) {
            wire_put(s,(OmWireCell){OM_WIRE_BITS,i->literal->number.n,bytes,0});
#endif
        } else {
            unsigned char raw[8];
            for(int j=0;j<bytes;j++) raw[j]=(unsigned char)(i->literal->number.n>>(8*j));
            append_bytes(&s->out,(const char *)raw,(size_t)bytes);
        }
    } else if(numeric(t)) {
        const char *literal=obc_string(s,i->primitive);
        if(v) {
            v->number=num_literal(literal);
            obc_expect(t!=TY_INTEGER||num_is_integer(v->number));
        }
    } else if(t==TY_TEXT) {
        const char *str=obc_string(s,v?NULL:i->literal->text);
        if(v) { v->text=str; v->length=(unsigned)strlen(str); }
    } else {
        obc_expect(truth_type(t));
        int truth=obc_uint(s,v?0:i->literal->boolean,t==TY_LOGIC?LOGIC_UNKNOWN:LOGIC_TRUE);
        if(v) v->boolean=truth;
    }
    if(v) { v->type=t; i->literal=v; }
}
#ifdef OM_WIRE_HOST
#include "../bootstrap/portable/instruction.inc"
#endif
static void obc_operator(ObcStream *s,CoreInst *i) {
    int p=0;
    if(!s->cursor) while(p<OBC_COUNT(obc_primitives)&&!equal(obc_primitives[p],i->primitive)) ++p;
    p=obc_uint(s,p,OBC_COUNT(obc_primitives)-1);
    const char *op=obc_primitives[p]; Type t=i->type;
    Type a=wire_type(s,i->a); i->a=a; i->primitive=op; obc_expect(t);
    ExprKind kind=text_operation(op);
    const TextSignature *text=text_signature(kind);
    if(text) {
        /* Three-input edits have dedicated opcodes. Never intern a type
           while reading an image, even for empty or malformed lists. */
        obc_expect(!text->last&&(text->input==TEXT_READ?s->text_ops:s->text_build));
        obc_expect(text_result_matches(text,t));
        if(text->input==TEXT_NUMERIC) obc_expect(numeric(a));
        else if(text->input==TEXT_LIST) obc_expect(types[a].family==F_LIST&&types[a].first==text->left);
        else obc_expect(a==text->left);
        if(text->middle) {
            obc_expect(i->op==IR_BINARY);
            i->b=wire_type(s,i->b); obc_expect(i->b==text->middle);
            i->c=kind;
        } else {
            obc_expect(i->op==IR_UNARY);
            i->b=kind;
        }
        return;
    }
    if(bit_arity(op)) {
        int binary=i->op==IR_BINARY;
        obc_expect((s->machine&2)&&bit_arity(op)==1+binary);
        Type b=binary?wire_type(s,i->b):TY_NONE;
        if(bit_checked(op)) obc_expect(types[t].family==F_RESULT&&types[t].second==TY_TEXT);
        obc_expect(bit_valid(op,a,b,bit_checked(op)?types[t].first:t));
        if(binary) { i->b=b; i->c=EX_FIXED; }
        else i->b=EX_FIXED;
        return;
    }
    if(i->op==IR_UNARY) {
        if(fixed_arity(op)) {
            obc_expect(s->machine&&fixed_arity(op)==1&&(a==TY_INTEGER||fixed(a)));
            if(equal(op,"widen")) obc_expect(fixed(a)&&t==TY_INTEGER);
            else if(equal(op,"checked")) obc_expect(fixed_result(t));
            else obc_expect(fixed(t)&&(!equal(op,"of")||a==TY_INTEGER));
            i->b=EX_FIXED; return;
        }
        if(fixed(a)) {
            obc_expect((equal(op,"+")&&t==a)||(equal(op,"-")&&fixed_result(t)&&types[t].first==a));
            i->b=EX_UNARY; return;
        }
        i->b=equal(op,"length")?EX_LENGTH:EX_UNARY;
        if(i->b==EX_LENGTH) obc_expect(types[a].family==F_LIST&&t==TY_INTEGER);
        else if(equal(op,"not")) obc_expect(truth_type(a)&&t==a);
        else obc_expect((equal(op,"+")||equal(op,"-"))&&numeric(a)&&t==a);
        return;
    }
    Type b=wire_type(s,i->b); i->b=b; i->c=EX_BINARY;
    if(fixed_arity(op)) {
        obc_expect(s->machine&&fixed_arity(op)==2&&fixed(t)&&a==t&&b==t);
        i->c=EX_FIXED; return;
    }
    if(fixed(a)) {
        obc_expect(a==b&&((precedence(op)==30&&t==TY_BOOLEAN)||
                   (fixed_math(op)&&fixed_result(t)&&types[t].first==a)));
        return;
    }
    if(equal(op,"at")) {
        i->c=EX_AT; obc_expect(types[a].family==F_LIST&&b==TY_INTEGER&&types[t].family==F_OPTION&&types[t].first==types[a].first);
    } else if(equal(op,"append")) {
        i->c=EX_APPEND; obc_expect(types[a].family==F_LIST&&t==a&&compatible(types[a].first,b));
    } else if(equal(op,"structural_equal")) {
        i->c=EX_STRUCTURE_EQUAL; obc_expect(a==b&&types[a].family==F_OBSERVATION&&t==TY_BOOLEAN);
    } else if(equal(op,"and")||equal(op,"or"))
        obc_expect(truth_type(a)&&truth_type(b)&&t==(a==TY_LOGIC||b==TY_LOGIC?TY_LOGIC:TY_BOOLEAN));
    else if(precedence(op)==30) {
        int equality=equal(op,"=")||equal(op,"!=");
        obc_expect((numeric(a)&&numeric(b))||(equality&&(a==b||(truth_type(a)&&truth_type(b)))));
        obc_expect(t==(equality_may_be_unknown(a)||equality_may_be_unknown(b)?TY_LOGIC:TY_BOOLEAN));
    } else {
        obc_expect(precedence(op)>=40&&numeric(a)&&numeric(b));
        if(equal(op,"%")) obc_expect(a==TY_INTEGER&&b==TY_INTEGER&&t==TY_INTEGER);
        else if(equal(op,"^")) obc_expect(b==TY_INTEGER&&(t==TY_RATIONAL||(t==TY_INTEGER&&a==TY_INTEGER)));
        else obc_expect(t==(equal(op,"/")||a==TY_RATIONAL||b==TY_RATIONAL?TY_RATIONAL:TY_INTEGER));
    }
}
static int bounded_index(ObcStream *s,int value,int count) {
    obc_expect(count>0); return obc_uint(s,value,count-1);
}
static void obc_arguments(ObcStream *s,CoreInst *i,int slots) {
    i->b=obc_uint(s,i->b,slots);
    if(s->cursor) i->arg_slots=om_alloc((size_t)i->b*sizeof(int));
    /* Reading or emitting slots may grow persistent stream storage. Finish
       that work before opening the temporary duplicate check. */
    for(int k=0;k<i->b;++k) i->arg_slots[k]=bounded_index(s,i->arg_slots[k],slots);
    Allocation *base=allocations; size_t before=allocated;
    unsigned char *seen=om_alloc((size_t)slots);
    for(int k=0;k<i->b;++k) {
        int p=i->arg_slots[k];
        obc_expect(!seen[p]); seen[p]=1;
    }
    if(i->op==IR_MAKE_RECORD) for(int k=0;k<slots;++k)
        obc_expect(seen[k]||types[core_records[i->type].fields[k]].family==F_OPTION);
    release_since(base,before);
}
static int obc_target(ObcStream *s,int to,CoreFunction *f) { return bounded_index(s,to,f->count); }
static void obc_instruction(ObcStream *s,CoreFunction *f,CoreInst *i) {
    int same=0,untyped=0,opcode=0;
    if(!s->cursor) {
        obc_expect((unsigned)i->op<OBC_COUNT(obc_numbers));
        opcode=obc_numbers[i->op];
        obc_expect(opcode>=0 && opcode<OBC_COUNT(obc_ops) && obc_ops[opcode]==i->op);
        same=i!=f->code&&i->source==i[-1].source&&i->line==i[-1].line;
        untyped=!i->type;
    }
#ifdef OM_WIRE_HOST
    if(s->writer && !s->mirror) {
        wire_put(s,(OmWireCell){OM_WIRE_OP,(unsigned)opcode,i->type,same});
    } else
#endif
    {
        int tag=opcode<OBC_OPCODE?opcode:OBC_OPCODE;
        if(same) tag|=OBC_SAME_LOCATION;
        if(untyped) tag|=OBC_UNTYPED;
        tag=obc_uint(s,tag,127);
        if((tag&OBC_OPCODE)==OBC_OPCODE) {
            opcode=OBC_OPCODE+obc_uint(s,s->cursor?0:opcode-OBC_OPCODE,OBC_COUNT(obc_ops)-1-OBC_OPCODE);
        } else opcode=tag&OBC_OPCODE;
        same=tag&OBC_SAME_LOCATION;
        untyped=tag&OBC_UNTYPED;
    }
    i->op=obc_ops[opcode];
    obc_expect(opcode<OBC_OPCODE||s->cleanups||s->list_replace||s->arrays||
               (s->text_build&&(i->op==IR_TEXT_TAKE||i->op==IR_TEXT_REPLACE)));
    switch(core_features[i->op]) {
        case IRF_BASE: break;
        case IRF_TASK: obc_expect(s->tasks); break;
        case IRF_SCOPE: obc_expect(s->groups); break;
        case IRF_CLEANUP: obc_expect(s->cleanups); break;
        case IRF_FILE: obc_expect(s->files); break;
        case IRF_HANDOFF: obc_expect(s->handoff); break;
        case IRF_CHANNEL: obc_expect(s->channels); break;
        case IRF_CHUNK: obc_expect(s->chunks); break;
        default: obc_expect(0);
    }
    if(same) {
        obc_expect(i!=f->code);
        i->source=i[-1].source; i->line=i[-1].line;
    } else {
        i->source=obc_origin(s,i->source);
        i->line=obc_uint(s,i->line,1024*1024+1); obc_expect(i->line>0);
    }
    Type t=i->type=untyped?TY_NONE:obc_uint(s,i->type,type_count-1);
    if(s->cursor && s->version>=2) check_type_access(f->source,t,0);
    obc_expect(f->source->unit==i->source->unit);
    switch(i->op) {
        case IR_ARRAY_OP:
            obc_expect(s->arrays); i->a=wire_type(s,i->a); i->b=obc_uint(s,i->b,ARR_COUNT-1);
            if(i->b==ARR_GET) i->c=obc_uint(s,i->c,ARRAY_LIMIT);
            obc_expect(array_instruction_types(i->a,i->b,i->c,t)); break;
        case IR_TEXT_TAKE: case IR_TEXT_REPLACE:
            obc_expect(s->text_build&&text_instruction_signature(i->op,t));
            break;
        case IR_LIST_REPLACE:
            obc_expect(s->list_replace&&types[t].family==F_OPTION&&types[types[t].first].family==F_LIST);
            break;
        case IR_CONST: obc_literal(s,i); break;
        case IR_LOAD: case IR_STORE:
            i->a=bounded_index(s,i->a,f->slots); obc_expect(t&&f->locals[i->a]==t); break;
        case IR_UNARY: case IR_BINARY: obc_operator(s,i); break;
        case IR_SHORT: obc_expect(truth_type(t)); i->a=obc_uint(s,i->a,1); i->b=obc_target(s,i->b,f); break;
        case IR_CHANNEL:
            i->a=wire_type(s,i->a); i->c=obc_uint(s,i->c,CH_COUNT-1);
            obc_expect(channel_instruction_types(i->c,i->a,t)); break;
        case IR_FILE_MOVE:
            i->a=wire_type(s,i->a); i->b=wire_type(s,i->b);
            obc_expect(file_handoff_types(i->op,i->a,i->b,t)); break;
        case IR_FILE_RECEIVE:
            obc_expect(file_handoff_types(i->op,TY_NONE,TY_NONE,t)); break;
        case IR_FILE_CHUNK: case IR_FILE_CHUNK_MAX: case IR_CHUNK_LENGTH: case IR_CHUNK_AT:
        case IR_FILE_OPEN: case IR_FILE_BYTE: case IR_FILE_CODE: case IR_FILE_OS_CODE:
            i->a=wire_type(s,i->a); obc_expect(file_instruction_types(i->op,i->a,t)); break;
        case IR_IS_CLEANUP: case IR_CHILD_FAILED: case IR_REASON: case IR_ISSUES: case IR_ISSUE_ID:
        case IR_WAIT: case IR_CANCEL: case IR_CANCELLED:
            i->a=wire_type(s,i->a); break;
        case IR_CLEANUP: case IR_SCOPE: case IR_START: case IR_CALL: {
            i->a=bounded_index(s,i->a,function_count); Function *callee=&functions[i->a];
            check_access(f->source,callee->node);
            obc_arguments(s,i,callee->params); obc_expect(i->b==callee->params);
            if(i->op!=IR_CALL) {
                obc_expect(i->op==IR_CLEANUP?is_cleanup_type(t,callee->result):is_start_type(t,callee->result));
                i->c=obc_uint(s,i->c,1);
            }
            else obc_expect(t==callee->result);
            break;
        }
        case IR_RETURN: obc_expect(t==f->result); break;
        case IR_JUMP: obc_expect(!t); i->a=obc_target(s,i->a,f); break;
        case IR_BRANCH: case IR_TAG_BRANCH:
            i->a=obc_target(s,i->a,f); i->b=obc_target(s,i->b,f);
            if(i->op==IR_BRANCH) { obc_expect(truth_type(t)); i->c=obc_target(s,i->c,f); }
            else obc_expect(matchable(t));
            break;
        case IR_PROPAGATE:
            obc_expect(types[t].family==F_RESULT&&types[f->result].family==F_RESULT&&types[t].second==types[f->result].second); break;
        case IR_FIELD:
            i->a=wire_type(s,i->a); obc_expect(types[i->a].family==F_RECORD);
            check_access(f->source,record_decls[i->a]);
            i->b=bounded_index(s,i->b,core_records[i->a].count); obc_expect(core_records[i->a].fields[i->b]==t); break;
        case IR_ITER_INIT: case IR_ITER_NEXT:
            obc_expect(t==TY_INTEGER||each_element_type(t)); i->a=bounded_index(s,i->a,f->iterators);
            if(i->op==IR_ITER_NEXT) {
                i->b=obc_uint(s,s->cursor?0:i->b+1,f->slots)-1; i->c=obc_target(s,i->c,f);
                obc_expect(t==TY_INTEGER?i->b==-1:i->b>=0&&f->locals[i->b]==each_element_type(t));
            }
            break;
        case IR_MAKE_LIST:
            obc_expect(sequence_type(t)); i->a=obc_uint(s,i->a,1024*1024);
            obc_expect(types[t].family!=F_ARRAY||(unsigned)i->a==types[t].array_length); break;
        case IR_MAKE_RECORD: case IR_MAKE_COPY:
            obc_expect(types[t].family==F_RECORD);
            if(!can_construct(f->source,record_decls[t])) {
                instruction_location(i);
                require_construct(f->source,record_decls[t]);
            }
            obc_arguments(s,i,core_records[t].count); break;
        case IR_MAKE_VARIANT:
            i->a=obc_uint(s,i->a,s->tasks?V_STOPPED:V_ERR); obc_expect(i->a>0&&variants[i->a].family==types[t].family); break;
        case IR_TICK: case IR_DROP: case IR_END: obc_expect(!t); break;
        default: om_fail("E_OBC","저장할 수 없는 명령입니다.");
    }
}
/* Both entry paths must publish the same live cells before a parked
   reader can be retried under a bounded per-program chunk pool. */
static void prepare_chunk_inputs(const TaskIO *io) {
    if(!io->chunks.enabled) return;
    const TypeInfo *info=run_types();
    CoreFunction *code=run_code();
    for(Type t=FIRST_COMPOUND;t<run_type_count();++t) if(info[t].family==F_FILE_CHUNK) {
        obc_proof_work=0;
        for(int j=0;j<run_function_count();++j)
            if(code[j].source) prepare_chunk_liveness(&code[j]);
        break;
    }
}
static int channel_needs_liveness(const TaskIO *io) {
    for(Type t=FIRST_COMPOUND;t<type_count;++t)
        if(channel_end(types[t].family)&&(io->channel_budget<MEMORY_LIMIT||!channel_scalar(types[t].first))) return 1;
    return 0;
}
static void obc_functions(ObcStream *s,int keep_masks) {
    headers_begin(s);
    table_role(s,FH_COUNT);
#ifdef OM_GROW_DOCUMENT
    /* A header owns at least one remaining origin. Its name length,
       origin, result, arity, locals, iterators and body each need a word. */
    function_count=obc_uint(s,function_count,s->origin_count-s->declarations);
    if(s->cursor) {
        obc_expect(function_count<=(s->end-s->cursor)/7);
        functions=om_alloc((size_t)function_count*sizeof(*functions));
    }
#ifdef OMNIS_BOOTSTRAP_NATIVE
    int *names=s->cursor?om_alloc(2u*(size_t)function_count*sizeof(*names)):NULL;
#endif
#if defined(OM_PROFILE_CLIENT) || defined(OM_WIRE_HOST)
    if(function_count>MAX_NODES && type_source(s) && type_source(s)->trace)
        header_trace.offsets=om_alloc(((size_t)function_count+1)*sizeof(int));
#endif
#else
    function_count=obc_uint(s,function_count,MAX_NODES);
#endif
    if(s->cursor) core_functions=om_alloc((size_t)function_count*sizeof(*core_functions));
    for(int j=0;j<function_count;++j) {
        CoreFunction *f=&core_functions[j]; Function *decl=&functions[j];
        table_role(s,FH_NAME);
        const char *name=obc_name(s,decl->name);
        table_role(s,FH_ORIGIN);
        Node *origin=obc_origin(s,f->source);
        if(s->cursor) {
            Node *n=om_alloc(sizeof(*n)); *n=*origin; n->name=name;
            f->source=decl->node=n; decl->name=name;
        }
        obc_scope(s,decl->node,0);
        if(s->cursor) {
            attach_import(decl->node);
            obc_expect(!find_record(name,NULL,decl->node->module,decl->node->unit));
#if defined(OM_GROW_DOCUMENT) && defined(OMNIS_BOOTSTRAP_NATIVE)
            /* The hash narrows candidates only. Aliases and equal local names
               from other units must not shadow an exact duplicate. */
            unsigned h=plan_hash((unsigned)decl->node->unit,name,strlen(name)+1);
            const char *module=decl->node->module;
            if(module) h=plan_hash(h,module,strlen(module));
            int bucket=(int)(h%(unsigned)function_count);
            int *links=names+function_count;
            links[j]=names[bucket]; names[bucket]=j+1;
            for(int k=links[j]-1;k>=0;k=links[k]-1)
#else
            for(int k=0;k<j;++k)
#endif
                obc_expect(functions[k].node->unit!=decl->node->unit ||
                           !same_module(functions[k].node->module,decl->node->module)||!equal(functions[k].name,name));
        }
        table_role(s,FH_RESULT);
        f->result=decl->result=wire_type(s,f->result);
        if(s->cursor) check_type_access(decl->node,f->result,1);
        table_role(s,FH_PARAMS);
        f->params=decl->params=obc_uint(s,f->params,MAX_PARAMS);
        s->declarations+=1+f->params; obc_expect(s->declarations<=s->origin_count);
        table_role(s,FH_SLOTS);
        /* Preserve the original envelope for older images. Larger tables
           need at least one source location per logical declaration. */
#ifdef OM_WIDE_LOCALS
        int limit=s->origin_count>OM_LEGACY_LOCAL_SLOTS?s->origin_count:OM_LEGACY_LOCAL_SLOTS;
#else
        int limit=MAX_LOCALS;
#endif
        f->slots=obc_uint(s,f->slots,limit); obc_expect(f->params<=f->slots);
        if(s->cursor) f->locals=om_alloc((size_t)f->slots*sizeof(Type));
        table_role(s,FH_LOCAL);
        for(int k=0;k<f->slots;++k) {
            f->locals[k]=wire_type(s,f->locals[k]);
            if(s->cursor) check_type_access(decl->node,f->locals[k],k<f->params);
            if(s->cursor && k<f->params) { decl->inputs[k]=om_alloc(sizeof(Node)); decl->inputs[k]->declared=f->locals[k]; }
        }
        table_role(s,FH_ITERATORS);
        f->iterators=obc_uint(s,f->iterators,MAX_NODES);
        table_role(s,FH_CODE);
        f->count=obc_uint(s,f->count,1024*1024); obc_expect(f->count>0);
    }
    table_end(s,function_count);
#ifdef OM_WIRE_HOST
    ObcStream body_check={0};
    if(s->mirror) {
        layout_require(s->mirror->cursor==s->mirror->end);
        s->mirror=NULL;
        if(om_instructions_ready()) instruction_emit(s,&body_check);
    }
#endif
    for(int j=0;j<function_count;++j) {
        CoreFunction *f=&core_functions[j];
        if(s->cursor) {
            obc_expect(f->count<=s->end-s->cursor);
            f->code=om_alloc((size_t)f->count*sizeof(*f->code));
        }
        for(int pc=0;pc<f->count;++pc) obc_instruction(s,f,&f->code[pc]);
        obc_expect(f->code[f->count-1].op==IR_END);
        if(s->cursor) verify_core(f);
        verify_obc_flow(f,keep_masks);
    }
#ifdef OM_WIRE_HOST
    if(s->mirror) {
        instruction_require(s->mirror==&body_check && body_check.cursor==body_check.end);
        s->mirror=NULL;
    }
#endif
}
/* Called only on the terminal write path. Compact call indices only after
   the full closure is known, then drop the corresponding source locations.
   Record handles remain unchanged, including recursive nominal types. */
static void compact_link(void) {
    if(core_function_count==function_count) return;
    int *map=om_alloc((size_t)function_count*sizeof(*map));
    unsigned char *dropped=om_alloc((size_t)node_count);
    int next=0;
    for(int j=0;j<function_count;++j) {
        if(core_functions[j].source) map[j]=next++;
        else {
            map[j]=-1;
            dropped[functions[j].node->document_index]=1;
        }
    }
    for(int j=0;j<function_count;++j) if(map[j]>=0) {
        CoreFunction *f=&core_functions[j];
        for(int pc=0;pc<f->count;++pc) {
            CoreInst *i=&f->code[pc];
            if(core_calls_function(i->op)) { obc_expect(map[i->a]>=0); i->a=map[i->a]; }
        }
        functions[map[j]]=functions[j]; core_functions[map[j]]=*f;
    }
    function_count=next;
    next=0;
    for(int k=0;k<node_count;++k) {
        Node *n=nodes[k],*root=n;
        while(root->parent) root=root->parent;
        if(!dropped[root->document_index]) nodes[next++]=n;
    }
    node_count=next;
    for(int k=0;k<node_count;++k) nodes[k]->document_index=k;
}
static int machine_types_present(void) {
    int flags=0;
    for(Type t=FIRST_COMPOUND;t<type_count;t++) flags|=fixed(t)?1:bit_width(t)?2:0;
    return flags;
}
static int scope_features_present(void) {
    int groups=0;
    for(Type t=FIRST_COMPOUND;t<type_count;++t) if(types[t].family==F_FILE_CHUNK) return 7;
    for(Type t=FIRST_COMPOUND;t<type_count;++t)
        if(channel_end(types[t].family)&&types[channel_leaf(types[t].first)].family==F_RECORD) return 6;
    for(int t=FIRST_COMPOUND;t<type_count;t++) if(types[t].family>=F_CHANNEL_RX&&types[t].family<=F_CHANNEL_ERROR) return 5;
    for(int t=FIRST_COMPOUND;t<type_count;++t)
        if(types[t].family==F_FILE_RECEIVER) return 4;
    for(int t=FIRST_COMPOUND;t<type_count;++t) {
        if(file_family(types[t].family)) return 3;
        if(types[t].family==F_ISSUE) groups=1;
    }
    for(int j=0;j<function_count;++j)
        for(int pc=0;pc<core_functions[j].count;++pc) {
            int level=core_scope_level(core_functions[j].code[pc].op);
            if(level==3) return level;
            if(level>groups) groups=level;
        }
    return groups;
}
/* Admit the whole verified image, even unused functions and types nested
   in other types. No single OBC level describes simultaneous effects.
   NULL selects the current loader tables, never a running worker. */
static inline unsigned image_effects(const VerifiedProgram *p) {
    const TypeInfo *info=program_types(p);
    const CoreFunction *code=p?p->code:core_functions;
    int count=p?p->functions:function_count;
    unsigned effects=IMAGE_DATA;
    for(Type t=FIRST_COMPOUND;t<program_type_count(p);++t) {
        switch(info[t].family) {
            case F_PLAIN: case F_OPTION: case F_OBSERVATION: case F_RESULT:
            case F_LIST: case F_RECORD: case F_ARRAY: break;
            case F_FILE_ERROR: case F_FILE_CHUNK:
                effects|=IMAGE_SUPPLIED;
                break;
            case F_FILE_SOURCE: case F_FILE_READER: case F_FILE_RECEIVER:
                effects|=IMAGE_NEEDS_GRANT;
                break;
            case F_TASK: case F_TASK_REASON: case F_START_ERROR: case F_STOP_REASON: case F_ISSUE:
            case F_CHANNEL_RX: case F_CHANNEL_TX: case F_CHANNEL_ERROR:
                effects|=IMAGE_TASKS;
                break;
            default: return IMAGE_UNSUPPORTED;
        }
    }
    for(int j=0;j<count;++j)
        for(int pc=0;pc<code[j].count;++pc)
            effects|=core_effect(code[j].code[pc].op);
    return effects;
}
static inline void require_data_image(const char *reason) {
    /* Batch results are evidence for edits. Literal cases cannot exercise
       a file reducer, even though its initial state runs without a grant. */
    unsigned effects=image_effects(NULL);
    if(effects==IMAGE_SUPPLIED)
        om_fail("E_BATCH_EFFECT","일반 입력으로 파일 조각·오류를 공급할 수 없습니다. 값 계산은 run-images로, 파일 누적은 fold-file로 실행하세요.");
    if(effects!=IMAGE_DATA) om_fail("E_BATCH_EFFECT","%s",reason);
}
typedef struct { int machine,tasks,scope,replace,arrays,text; } ObcFeatures;
#if defined(OM_WIRE_HOST) || defined(OM_PROFILE_CLIENT)
#include "../bootstrap/portable/body_profile.inc"
#endif
static ObcFeatures obc_features(void) {
    ObcFeatures reference={.machine=machine_types_present(),.tasks=task_types_present(),
                           .scope=scope_features_present()};
    /* A chunk can use array.to_list without declaring a fixed array.
       Account for both types and instructions, including unused functions. */
    for(Type t=FIRST_COMPOUND;t<type_count;++t)
        if(types[t].family==F_ARRAY) reference.arrays=1;
    for(int j=0;j<function_count;++j)
        for(int pc=0;pc<core_functions[j].count;++pc) {
            CoreInst *i=core_functions[j].code+pc;
            if(i->op==IR_LIST_REPLACE) reference.replace=1;
            if(i->op==IR_ARRAY_OP) reference.arrays=1;
            if(text_read_instruction(i)) reference.text|=1;
            if(text_build_instruction(i)) reference.text|=2;
        }
#if defined(OM_WIRE_HOST) || defined(OM_PROFILE_CLIENT)
    if(om_body_ready()) {
        ObcFeatures f=body_features();
        obc_expect(f.machine==reference.machine && f.tasks==reference.tasks && f.scope==reference.scope &&
                   f.replace==reference.replace && f.arrays==reference.arrays && f.text==reference.text);
        return f;
    }
#endif
    return reference;
}
static void obc_reference_profile(ObcStream *stream) {
    stream->version=obc_uint(stream,0,19);
    stream->text_build=stream->version==19;
    if(stream->text_build) stream->version=obc_uint(stream,0,18);
    stream->text_ops=stream->version==18;
    if(stream->text_ops) stream->version=obc_uint(stream,0,17);
    stream->arrays=stream->version==17;
    if(stream->arrays) stream->version=obc_uint(stream,0,16);
    stream->list_replace=stream->version==16;
    if(stream->list_replace) stream->version=obc_uint(stream,0,15);
    obc_expect(stream->version>=1); stream->chunks=stream->version>=15;
    stream->record_channels=stream->version>=14; stream->channels=stream->version>=13; stream->handoff=stream->version>=12; stream->files=stream->version>=11; stream->cleanups=stream->version>=10; stream->groups=stream->version>=9; stream->tasks=stream->version>=8;
    if(stream->version>=7) {
        stream->version=obc_uint(stream,0,3); stream->machine=obc_uint(stream,0,3);
        obc_expect(stream->version&&(stream->tasks||(stream->machine&2)));
    } else if(stream->version>3) { stream->version-=3; stream->machine=1; }
}
#ifdef OM_WIRE_HOST
static OmWireProfile decoded_profile;
#endif
static void obc_read_profile(ObcStream *stream) {
#ifdef OM_PROFILE_CLIENT
    if(profile_input && !om_profile_ready()) om_profile_open();
#endif
#if defined(OM_PROFILE_CLIENT) || defined(OM_WIRE_HOST)
    if(om_profile_ready()) {
        /* OBC1 allows four optional prefixes and at most three more bytes.
           Never let a supplied checker choose where payload parsing starts
           until the independent decoder agrees about every field. */
        size_t n=(size_t)(stream->end-stream->cursor);
        OmWireProfile p={0};
        obc_expect(om_profile_read(stream->cursor,(int)(n>7?7:n),&p));
        ObcStream r=*stream;
        obc_reference_profile(&r);
        obc_expect(r.cursor-stream->cursor==p.used && p.version==r.version &&
            p.machine==r.machine && p.tasks==r.tasks && p.replaceable==r.list_replace &&
            p.arrays==r.arrays && p.text==r.text_ops+2*r.text_build &&
            p.scope==r.groups+r.cleanups+r.files+r.handoff+r.channels+r.record_channels+r.chunks);
        stream->cursor+=p.used;
        stream->version=p.version;stream->machine=p.machine;stream->tasks=p.tasks;
        stream->groups=p.scope>=1;stream->cleanups=p.scope>=2;stream->files=p.scope>=3;
        stream->handoff=p.scope>=4;stream->channels=p.scope>=5;
        stream->record_channels=p.scope>=6;stream->chunks=p.scope>=7;
        stream->arrays=p.arrays;stream->list_replace=p.replaceable;
        stream->text_ops=p.text&1;stream->text_build=p.text>>1;
#ifdef OM_WIRE_HOST
        decoded_profile=p;
#endif
        return;
    }
#endif
    obc_reference_profile(stream);
}
static Buffer encode_obc(const char *input) {
#ifdef OM_WIRE_HOST
    memset(&layout_stats,0,sizeof(layout_stats));
    ObcStream check={0};
#endif
    /* OBC1 carries the entry debit. A source check has its own limit:
       spelling, package JSON and type discovery must not spend a new
       program's execution allowance. Keep the bootstrap writer stable
       and keep honouring existing images on load. */
#ifdef OMNIS_SOURCE_COMPILER
    unsigned long initial_steps=0;
#else
    unsigned long initial_steps=steps;
#endif
    portable_core=1; compile_core(-1);
#ifdef OM_WIRE_HOST
    if(om_layout_ready()) layout_indices();
    else
#endif
    if(active_lock) compact_link();
    ObcStream s={0};
    ObcFeatures requested=obc_features();
    int scope_features=requested.scope;
    s.machine=requested.machine; s.tasks=requested.tasks; s.groups=scope_features>=1; s.cleanups=scope_features>=2; s.files=scope_features>=3; s.handoff=scope_features>=4; s.channels=scope_features>=5;
    s.record_channels=scope_features>=6; s.chunks=scope_features>=7;
    s.version=active_lock?3:has_modules()?2:1;
    /* Profile 16 prefixes the existing profile, so ordinary lists do not
       acquire unrelated task, file, or machine capabilities. */
    int text=requested.text; s.text_ops=text&1; s.text_build=text>>1;
    s.arrays=requested.arrays;
    s.list_replace=requested.replace;
#ifdef OM_WIRE_HOST
    memset(&wire_stats,0,sizeof(wire_stats));
    if(om_wire_ready()) wire_start(&s,scope_features,text);
    else
#endif
    {
        append_bytes(&s.out,obc_magic,sizeof(obc_magic)-1);
        if(s.text_build) obc_uint(&s,19,19);
        if(s.text_ops) obc_uint(&s,18,18);
        if(s.arrays) obc_uint(&s,17,17);
        if(s.list_replace) obc_uint(&s,16,16);
        if(s.tasks||s.machine&2) {
            obc_uint(&s,s.chunks?15:s.record_channels?14:s.channels?13:s.handoff?12:s.files?11:s.cleanups?10:s.groups?9:s.tasks?8:7,15); obc_uint(&s,s.version,3); obc_uint(&s,s.machine,3);
        } else obc_uint(&s,s.version+3*s.machine,6);
    }
#if defined(OMNIS_SOURCE_COMPILER) && defined(OMNIS_BOOTSTRAP_NATIVE)
    if(app_source_count) {
        obc_uint(&s,OBC_SOURCES,OBC_SOURCES);
        obc_string(&s,"sources/1");
        obc_uint(&s,app_source_count,MAX_NODES);
        source_directory(&s,app_sources,app_source_count);
#ifdef OM_WIRE_HOST
        wire_flush(&s);
#endif
    }
#endif
#ifdef OM_WIRE_HOST
    if(om_layout_ready()) layout_begin(&s,&check,(int)initial_steps,obc_basename(input));
#endif
    obc_uint(&s,(int)initial_steps,1000000);
    if(active_lock) obc_string(&s,active_lock->text);
    obc_origins(&s,obc_basename(input));
#if defined(OMNIS_SOURCE_COMPILER) && defined(OMNIS_BOOTSTRAP_NATIVE)
    if(app_source_count) source_origins(&s,app_sources,app_source_count);
#endif
    obc_types(&s); obc_functions(&s,0);
#ifdef OM_WIRE_HOST
    wire_flush(&s);
    if(s.writer) wire_require(s.out.length==(size_t)wire_stats.bytes+wire_stats.raw);
#endif
    const char *digest=revision_hash(s.out.data,s.out.length); append_bytes(&s.out,digest,64);
    return s.out;
}
static void build_obc(const char *input,const char *output) {
    int packed=0; (void)load_checked(input,&packed);
    Buffer image=encode_obc(input);
    publish_bytes(output,image.data,(DWORD)image.length,0,0);
}
static int obc_input(const char *path,const char *data,size_t size) {
    const char *ext=strrchr(path,'.');
    return (size>=sizeof(obc_magic)-1&&!memcmp(data,obc_magic,sizeof(obc_magic)-1))||(ext&&!_stricmp(ext,".obc"));
}
/* A fresh compiler input resets the lowering and proof state as well
   as the execution rule. Starting another call on the same program
   resets only its counters, never its origin. */
static inline void reset_core_input(void) {
    if(run_program())
        om_fail("E_INTERNAL","실행 중인 자료형표를 초기화할 수 없습니다.");
    portable_core=packed_constructors=core_function_count=0;
    obc_proof_work=0;
    task_run->budget.origin=EXEC_SOURCE;
    begin_execution_budget(0);
}
#ifdef OMNIS_SOURCE_COMPILER
#ifdef OM_GROW_DOCUMENT
/* Reset the verifier's scratch and counters before reading another image.
   Suspended code and declarations remain owned by the preparation heap. */
static void reset_image_input(void) {
    reset_core_input();
    reset_document(); active_lock=NULL;
}
#endif
#endif
static void begin_obc_execution(unsigned long initial_steps) {
    task_run->budget.origin=initial_steps?EXEC_PRECHARGED_OBC:EXEC_OBC;
    begin_execution_budget(initial_steps);
}
static void load_obc_for(const char *data,size_t size,const TaskIO *io) {
    if(run_program()) om_fail("E_INTERNAL","실행 중인 자료형표에 프로그램을 불러올 수 없습니다.");
    size_t magic=sizeof(obc_magic)-1;
    obc_expect(size>=magic+64&&!memcmp(data,obc_magic,magic));
    obc_expect(!memcmp(revision_hash(data,size-64),data+size-64,64));
    /* Decoder failures must already be classified as image errors. */
    task_run->budget.origin=EXEC_OBC;
    portable_core=1;
    ObcStream s={.cursor=(const unsigned char *)data+magic,.end=(const unsigned char *)data+size-64};
    obc_read_profile(&s);
#ifdef OMNIS_SOURCE_COMPILER
    int initial_steps=obc_uint(&s,0,OBC_SOURCES),file_count=0;
    AppSource *files=NULL;
    if(initial_steps==OBC_SOURCES) {
        obc_expect(equal(obc_string(&s,NULL),"sources/1"));
        file_count=obc_uint(&s,0,MAX_NODES);
        obc_expect(file_count>=2);
        files=om_alloc((size_t)file_count*sizeof(*files));
        source_directory(&s,files,file_count);
        initial_steps=obc_uint(&s,0,1000000);
    }
    s.multiple=!!file_count;
#ifdef OM_GROW_DOCUMENT
    multiple_app_files=s.multiple;
#endif
#else
    int initial_steps=obc_uint(&s,0,1000000);
#endif
    if(s.version==3) {
        active_lock=parse_lock(obc_string(&s,NULL));
        *task_run->budget.ticks=0;
    }
    obc_origins(&s,NULL);
#ifdef OMNIS_SOURCE_COMPILER
    if(files) source_origins(&s,files,file_count);
#endif
    obc_types(&s);
    obc_functions(&s,s.channels&&channel_needs_liveness(io));
    obc_expect(s.cursor==s.end);
#ifdef OMNIS_TASK_REVIEW
    if(task_review && s.version<3) review_origins(s.origins,s.origin_count);
#endif
    ObcFeatures actual=obc_features();
    obc_expect(actual.machine==s.machine && actual.tasks==s.tasks &&
               actual.scope==s.groups+s.cleanups+s.files+s.handoff+s.channels+s.record_channels+s.chunks);
    obc_expect(actual.text==s.text_ops+2*s.text_build);
    obc_expect(actual.replace==s.list_replace && actual.arrays==s.arrays);
    obc_expect(s.version==1||s.scoped);
    verify_imports();
    begin_obc_execution((unsigned long)initial_steps);
}
static void load_obc(const char *data,size_t size) {
    load_obc_for(data,size,&task_run->io);
}
