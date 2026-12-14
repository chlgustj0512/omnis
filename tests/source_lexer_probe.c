/* Differential oracle for the Omnis bootstrap lexer. No lexical rules are reimplemented here. */
#define wmain seed_main
#include "../src/seed/main.c"
#undef wmain

static void print_tokens(Parser p,size_t bom) {
    const char *names[]={"end","name","number","string","quoted","punct","bits"};
    for(int i=0;i<p.n;++i) {
        Token t=p.t[i];
        printf("t\t%s\t%zu\t%zu\t%d\t",names[t.kind],bom+t.start,bom+t.end,t.line);
        for(const unsigned char *v=(const unsigned char *)t.s; *v; ++v) printf("%02x",*v);
        putchar('\n');
    }
}

int wmain(int argc,wchar_t **argv) {
    int body=argc==3 && wcscmp(argv[1],L"--body")==0;
    int checked=argc==3 && wcscmp(argv[1],L"--checked")==0;
    if(argc!=2 && !body && !checked) return 2;
    atexit(cleanup);
    const char *name=utf8(argv[argc-1]);
    tool_document_location(name);
    size_t bytes;
    char *raw=read_file_bytes(name,ONS_LIMIT,&bytes);
    char *source=source_text(raw,bytes);
    if(body) {
        print_tokens(lex(source,1,0),0);
    } else {
        size_t bom=(size_t)(source-raw);
        parse_document(source);
        if(checked) check_document();
        Node *physical[MAX_NODES];
        for(int i=0;i<node_count;++i) physical[nodes[i]->document_index]=nodes[i];
        for(int i=0;i<node_count;++i) {
            Node *n=physical[i];
            size_t start=n->source_start;
            while(space(source[start])) ++start;
            start+=strlen(n->path_text);
            printf("r\t%s\t%zu\t%zu\t%d\t%s\t%zu\n",n->path_text,bom+start,bom+n->source_end,
                   n->line,kind_names[n->kind],bom+n->kind_end);
            if(checked && (n->kind==K_FUNCTION||n->kind==K_INPUT||n->kind==K_CONST||
                           n->kind==K_VAR||n->kind==K_RECORD||n->kind==K_FIELD)) {
                printf("d\t%zu\t%zu\t",bom+n->name_site.start,bom+n->name_site.end);
                for(const unsigned char *v=(const unsigned char *)n->name; *v; ++v) printf("%02x",*v);
                putchar('\n');
            }
            print_tokens(n->fields,bom);
        }
    }
    return fflush(stdout)==EOF;
}
