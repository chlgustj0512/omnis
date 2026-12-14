/* Expose the existing C parser's node boundaries to the bootstrap comparison. */
#define wmain seed_main
#include "../src/seed/main.c"
#undef wmain

static size_t number_at(const char *source,const Node *node) {
    size_t start=node->source_start;
    while(start<node->source_end&&space(source[start])) ++start;
    return start;
}

int wmain(int argc,wchar_t **argv) {
    if(argc!=2) return 2;
    atexit(cleanup);
    const char *name=utf8(argv[1]);
    tool_document_location(name);
    size_t bytes;
    char *raw=read_file_bytes(name,ONS_LIMIT,&bytes);
    char *source=source_text(raw,bytes);
    size_t bom=(size_t)(source-raw);
    parse_document(source);
    printf("bytes\t%zu\n",bytes);
    if(package_id) printf("header\t%zu\t%zu\n",bom,bom+(size_t)(strchr(source,'\n')-source));
    Node *physical[MAX_NODES];
    for(int i=0;i<node_count;++i) physical[nodes[i]->document_index]=nodes[i];
    for(int i=0;i<node_count;++i) {
        Node *n=physical[i];
        printf("%s\t%zu\t%zu\t%zu\t%d\t", n->path_text,bom+n->source_start,
               bom+number_at(source,n),bom+n->source_end,n->line);
        if(n->parent) printf("%zu",bom+number_at(source,n->parent));
        else putchar('-');
        putchar('\n');
    }
    return fflush(stdout)==EOF;
}
