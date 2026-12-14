/* Read the editing spans of the original seed, without the Omnis generator. */
#define wmain seed_main
#include "../src/seed/main.c"
#undef wmain

int wmain(int argc,wchar_t **argv) {
    if(argc!=2) return 2;
    atexit(cleanup);
    const char *name=utf8(argv[1]);
    tool_document_location(name);
    track_edit_fields=1;
    int packed=0;
    (void)load_checked(name,&packed);
    size_t bom=source_has_bom?3:0;
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i];
        printf("%s\t%s\n",n->path_text,kind_names[n->kind]);
        Parser p=n->fields;
        for(SourceField *f=n->source_fields;f;f=f->next) {
            int j=p.pos;
            while(j<p.n && p.t[j].start!=f->start) ++j;
            if(j==p.n) return 3;
            int implicit=p.t[j].implicit;
            size_t label=0,stop=0;
            if(!implicit) {
                if(j<p.pos+2) return 3;
                int paired=j>=p.pos+5 && p.t[j-5].word_size==4 && punctuation(&p.t[j-2],")");
                label=p.t[j-(paired?5:2)].start+bom;
                stop=p.t[j-2].end+bom;
            }
            printf("%s\t%s\t%zu\t%zu\t%d\t%zu\t%zu\n",n->path_text,f->key,bom+f->start,bom+f->end,implicit,label,stop);
        }
    }
    return fflush(stdout)==EOF;
}
