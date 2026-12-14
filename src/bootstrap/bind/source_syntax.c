/* Temporary source front end for the Omnis name resolver. The syntax path never
   calls check_document() or exports a resolved expression target. The checked
   path is a differential oracle and is not used to answer user queries. */
#define wmain seed_main
#include "../../seed/main.c"
#undef wmain

static size_t *bom;
static const char **file_names;
static int file_count;
static int file_of(Node *node) {
    for(int i=0;i<file_count;++i) if(node->filename==file_names[i]) return i;
    om_fail("E_INTERNAL","원문 파일을 찾을 수 없습니다.");
}
static int ordinal(Node *node) { return node?node->document_index+1:0; }
static void string_column(const char *s) {
    if(!s) { fputs("null",stdout); return; }
    Buffer b={0}; json_string(&b,s); fputs(b.data,stdout);
}
typedef struct { size_t offset; int statement,number,checked,operand,synthetic; Expr *subject; } Sites;

static int site(Sites *s,const char *role,Reference r,const char *name,const char *qualifier,
                int builtin,int owner) {
    if(r.start==r.end) return 0; /* An unlabelled positional argument has no name token. */
    int number=++s->number;
    printf("[\"use\",%d,%d,%zu,%zu,%zu,",s->statement,number,s->offset+r.start,
           s->offset+r.end,s->offset+(r.suffix_end?r.suffix_end:r.end));
    string_column(role); putchar(','); string_column(name); putchar(','); string_column(r.id);
    putchar(','); string_column(qualifier);
    printf(",%d,%d",builtin,owner);
    if(s->checked) printf(",%d",ordinal(r.declaration));
    puts("]");
    return number;
}
static int expression_sites(Expr *e,Sites *s,int depth) {
    if(!e) return 0;
    if(depth>128) om_fail("E_RESOURCE","식의 검사 깊이 한도를 넘었습니다.");
    int owner=0;
    if(e->kind==EX_FIELD) {
        int receiver=expression_sites(e->left,s,depth+1);
        return site(s,"field",e->ref,e->name,NULL,0,receiver);
    }
    int base=expression_sites(e->left,s,depth+1);
    if(e==s->subject) s->operand=base;
    if(e->kind==EX_REF||e->kind==EX_CALL||e->kind==EX_RECORD) {
        int call=e->kind!=EX_REF;
        Variant v=variant_word(canonical(e->name));
        int builtin=e->keyword_candidate && (call?(v!=0||equal(canonical(e->name),"propagate")):
                                              (v==V_NONE||v==V_UNCONFIRMED));
        owner=site(s,call?"call":"read",e->ref,e->name,e->qualifier,builtin,0);
    } else if(s->checked && e->ref.end) {
        site(s,"builtin",e->ref,e->name,NULL,1,0);
    }
    int single=0;
    for(int i=0;i<e->argc;++i) {
        Argument *a=&e->arguments[i];
        if(a->name) {
            site(s,e->kind==EX_COPY?"field":"argument",a->site,a->name,NULL,0,e->kind==EX_COPY?base:owner);
            if(!s->checked && e->kind==EX_COPY)
                printf("[\"field-update\",%d,%zu]\n",s->statement,s->offset+a->site.start);
        }
        int child=expression_sites(a->value,s,depth+1);
        if(e->argc==1 && !a->name) single=child;
    }
    expression_sites(e->right,s,depth+1);
    for(Expr *item=e->elements;item;item=item->next_element) expression_sites(item,s,depth+1);
    if(!s->checked && e->kind==EX_PROPAGATE && base) {
        int key=--s->synthetic;
        printf("[\"derive\",%d,%d,%d]\n",s->statement,key,base); return key;
    }
    if(!s->checked && e->kind==EX_CALL && single && e->keyword_candidate && !e->ref.id &&
       equal(canonical(e->name),"propagate"))
        printf("[\"derive\",%d,%d,%d]\n",s->statement,owner,single);
    return e->kind==EX_COPY?base:owner;
}
static Type declared_shape(Node *n) {
    if(n->kind==K_RECORD) return n->record_type;
    Type t=n->declared;
    if(n->kind==K_FUNCTION) {
        for(Node *child=n->child;child;child=child->next) if(child->kind==K_OUTPUT) { t=child->declared; break; }
    }
    return t;
}
/* A pattern consumes one explicitly identified arm at each nesting level.
   Here we export syntax only, including the operand of collection/receive
   operations. The Omnis pass checks the actual declared family at each step. */
static void pattern_origins(Node *match,int root,int operand) {
    Expr *e=match->expr;
    const char *wrapper=e->kind==EX_CHANNEL&&(e->slot==CH_RECEIVE||e->slot==CH_RECOVER)?"receive":
                        e->kind==EX_AT?"at":NULL;
    int from=wrapper?operand:root;
    if(!from) return;
    for(Node *b=match->child;b;b=b->next) {
        Pattern *p=b->pattern;
        if(b->kind!=K_CASE||!b->name||!p) continue;
        if(wrapper && ((equal(wrapper,"receive")&&p->tag!=V_OK)||(equal(wrapper,"at")&&p->tag!=V_SOME))) continue;
        printf("[\"origin\",%d,%d,%d,[",ordinal(b),ordinal(match),from);
        int first=1;
        for(;p;p=p->inner) {
            if(!first) putchar(',');
            putchar('['); string_column(first&&wrapper?wrapper:variants[p->tag].word);
            printf(",%d]",variants[p->tag].side); first=0;
        }
        puts("]]");
    }
}

int wmain(int argc,wchar_t **argv) {
    if(argc<3) return 2;
    int checked=wcscmp(argv[1],L"--oracle")==0;
    if(!checked && wcscmp(argv[1],L"--syntax")!=0) return 2;
    atexit(cleanup);
    file_count=argc-2;
    file_names=om_alloc(sizeof(*file_names)*(size_t)file_count);
    bom=om_alloc(sizeof(*bom)*(size_t)file_count);
    for(int i=0;i<file_count;++i) {
        file_names[i]=utf8(argv[i+2]); tool_document_location(file_names[i]);
        size_t size; char *raw=read_file_bytes(file_names[i],ONS_LIMIT,&size);
        char *source=source_text(raw,size);
        bom[i]=(size_t)(source-raw);
        parse_document(source);
    }
    if(checked) check_document(); else prepare_record_types();
    if(!checked) puts("[\"field-access-version\",1]");
    if(!checked) for(Type t=1;t<type_count;++t) {
        TypeInfo d=types[t];
        printf("[\"type\",%d,",t); string_column(d.family==F_PLAIN?"plain":family_words[d.family]);
        printf(",%d,%d,%d]\n",d.first,d.second,d.family==F_RECORD?ordinal(record_decls[t]):0);
        if(d.family==F_PLAIN || d.family==F_ARRAY) {
            printf("[\"layout\",%d,",t); string_column(d.spelling);
            printf(",%u]\n",d.family==F_ARRAY?array_lengths[t]:0);
        }
    }
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i]; int file=file_of(n); location(n);
        printf("[\"node\",%d,%d,",ordinal(n),file); string_column(n->path_text);
        putchar(','); string_column(kind_names[n->kind]); putchar(','); string_column(n->name);
        putchar(','); string_column(n->id); putchar(','); string_column(n->module);
        printf(",%d,%d,%d]\n",n->visibility,ordinal(n->parent),declared_shape(n));
        if(!checked && n->kind==K_CASE && n->name && n->pattern) {
            printf("[\"pattern\",%d,[",ordinal(n));
            for(Pattern *p=n->pattern;p;p=p->inner) {
                if(p!=n->pattern) putchar(',');
                string_column(variants[p->tag].word);
            }
            puts("]]");
        }
        Sites sites={.offset=bom[file],.statement=ordinal(n),.checked=checked,.subject=n->expr};
        if(n->kind==K_SET) site(&sites,"write",n->target_site,n->target,NULL,0,0);
        int origin=expression_sites(n->expr,&sites,0);
        if(!checked && origin && ((!n->declared && n->kind==K_CONST)||(n->kind==K_LOOP && n->mode==LOOP_EACH)))
            printf("[\"origin\",%d,%d,%d,%s]\n",ordinal(n),ordinal(n),origin,n->kind==K_LOOP?"[[\"element\",0]]":"[]");
        if(!checked && n->kind==K_MATCH) pattern_origins(n,origin,sites.operand);
    }
    return fflush(stdout)==EOF;
}
