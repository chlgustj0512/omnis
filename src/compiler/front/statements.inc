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
    unsigned site_reported:1,field_steps:20;
    Parser fields;
    SourceField *source_fields;
    Type record_type;
    int field_offset;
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
static Node **nodes,*roots;
static int node_count,node_capacity;
#include "document.inc"
typedef struct { Node *node; const char *name; int params,slots; Node *inputs[MAX_PARAMS]; Type result; } Function;
static Function *functions;
static int function_count;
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
    require_statement_slot();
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
#ifdef OMNIS_GENERATOR_EXPORT
#include "bootstrap/lower/statement_words.inc"
#else
#include "readback_words.inc"
#endif
#include "bootstrap/lower/declared_type.inc"
#include "bootstrap/lower/source_rows.inc"
#endif
#ifdef OM_REUSE_LIBRARY
#include "linked_units.inc"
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
#ifdef OM_REUSE_LIBRARY
    if(unit_fields(n)) return;
    unsigned long before=steps;
#endif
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
        int keep_field=track_edit_fields;
#ifdef OM_LINKED_VALUE
        /* Linked value queries need only the consumer's value offsets.
           In particular they do not need spans in retained libraries. */
        if(value_span_source) keep_field=source_name==value_span_source && bit==4;
#endif
        if(keep_field) {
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
#ifdef OMNIS_APP_INPUTS
    if(!n->parent) bind_app_module(n);
#endif
#ifdef OM_REUSE_LIBRARY
    if(collecting_units) {
        if(current_line!=n->line && steps!=before) unit_replayable=0;
        else n->field_steps=(unsigned)(steps-before);
    }
#endif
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
static void parse_document(char *s) {
    int first=node_count,line=1;
    Node **root_link=&roots;
    while(*root_link) root_link=&(*root_link)->next;
    char *start=read_package_header(s,&line);
    int origin=0;
    int line_slots=document_reserve(start);
    (void)line_slots;
#ifdef OM_REUSE_LIBRARY
    if(idle_units && adopt_unit(s,root_link)) return;
    if(collecting_units) {
        unit_parse_steps=steps;
        /* Validate the entire canonical source including its header.
           Positions in a linked unit, however, always start at the
           newline retained by library_body, even on a cache hit. */
        unit_require(start>s && start[-1]=='\n');
        origin=(int)(start-s)-1;
    }
#endif
#ifdef OMNIS_BOOTSTRAP_NATIVE
    OmSourceError failure={0};
    int mapped=use_source_reader && parse_source_rows(s,(int)(start-s),origin,line_slots,&failure);
    /* Replay rejected text only to preserve the seed's first diagnostic.
       A replay can never turn a refusal by the reader into an accepted build. */
    if(!mapped)
#endif
        parse_seed_rows(s+origin,start,line);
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
    Binding *bindings; int count,capacity; Function *fn; int data_only;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    /* Unlike the active storage slots, this table keeps earlier branches. */
    Node **declared,*site;
    int *words,*first_possible,known;
    OmLocalName *candidates;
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
static Node *output_declaration(const Function *fn) {
    /* Header validation requires exactly one output, directly after all inputs. */
    Node *n=fn->params?fn->inputs[fn->params-1]->next:fn->node->child;
    if(!n || n->kind!=K_OUTPUT || n->declared!=fn->result)
        om_fail("E_INTERNAL","검사한 함수와 출력 선언이 일치하지 않습니다.");
    return n;
}
static void print_contract(FILE *stream,const Node *n) {
    const Node *owner=n->parent;
    const char *scope=owner->alias?owner->alias:owner->module;
    fprintf(stream,"검사 중인 %s 선언 · %s%s%s",n->kind==K_INPUT?"입력":n->kind==K_OUTPUT?"출력":"칸",
            scope?scope:"",scope?"::":"",owner->name);
    if(n->name) fprintf(stream," · %s",n->name);
    fprintf(stream," · %s · %s:%d [%s]",type_name(n->declared),n->filename,n->line,n->path_text);
    if(n->id) fprintf(stream," [contract-id=%s]",n->id);
    fputc('\n',stream);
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
#include "bootstrap/lower/root_names.inc"
#include "bootstrap/lower/member_names.inc"
#include "bootstrap/lower/fill_plans.inc"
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
enum { ACCESS_OK, ACCESS_DENY_IMPORT, ACCESS_DENY_MODULE };
static int access_decision(Node *from,Node *to) {
    int unit=from?from->unit:0;
    int local=ACCESS_OK;
    if(unit!=to->unit) {
        if(unit || !to->alias || to->visibility!=S_PUBLIC) local=ACCESS_DENY_IMPORT;
    } else if(!same_module(from?from->module:NULL,to->module) && to->visibility==S_MODULE)
        local=ACCESS_DENY_MODULE;
#ifdef OMNIS_BOOTSTRAP_BIND
    if(call_contracts) {
        ++call_accesses;
        int decision=om_call_access(unit,to->unit,from?from->module:NULL,to->module,to->alias,
                                    visibility_names[to->visibility]);
        if(decision==OM_ACCESS_IMPORT) return ACCESS_DENY_IMPORT;
        if(decision==OM_ACCESS_MODULE) return ACCESS_DENY_MODULE;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        if(indexed_roots && local!=ACCESS_OK)
            om_fail("E_BIND_PROFILE","검사기가 허용한 접근과 선언의 공개 범위가 다릅니다.");
#endif
        return ACCESS_OK;
    }
#endif
    return local;
}
static void check_access(Node *from,Node *to) {
    int decision=access_decision(from,to);
    if(decision==ACCESS_DENY_IMPORT)
        om_fail("E_VISIBILITY","가져온 모듈의 공개 선언만 사용할 수 있습니다: %s",to->name);
    if(decision==ACCESS_DENY_MODULE)
        om_fail("E_VISIBILITY","다른 모듈에서 내부 선언을 사용할 수 없습니다: %s",to->name);
}
