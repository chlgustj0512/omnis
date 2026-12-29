/* Independent oracle: traverse the original seed's type handles, not syntax
   tokens or generator data. Nominal leaves are never recursively expanded. */
#define OMNIS_TYPE_ORACLE
#define wmain seed_main
#include "../src/seed/main.c"
#undef wmain

typedef struct { Token *tokens; size_t start,end; Type type; } TypeCapture;
static TypeCapture *captured;
static size_t used,capacity;
static Type read_expression_type(Parser *p) {
    size_t start=peek(p)->start;
    Type type=read_type(p,0);
    if(used==capacity) {
        capacity=capacity?capacity*2:64;
        TypeCapture *items=realloc(captured,capacity*sizeof(*items));
        if(!items) abort();
        captured=items;
    }
    captured[used++]=(TypeCapture){p->t,start,p->t[p->pos-1].end,type};
    return type;
}

static void atom(Buffer *b,const char *s,int *count) {
    if((*count)++) append(b,",");
    json_string(b,s);
}
static void size_atom(Buffer *b,unsigned size,int *count) {
    char temp[32];
    snprintf(temp,sizeof(temp),"size/%u",size);
    atom(b,temp,count);
}
static void shape(Buffer *b,Type t,int *count) {
    Family f=types[t].family;
    if(f==F_RECORD) {
        atom(b,record_decls[t]->path_text,count);
    } else if(machine_scalar(t)) {
        /* Decode the stored key independently of the production helpers. */
        int key=types[t].scalar_key;
        size_atom(b,(unsigned)(key>64?key-64:abs(key)),count);
        atom(b,key>64?"bits":key<0?"signed":"unsigned",count);
    } else if(f==F_PLAIN) atom(b,types[t].spelling,count);
    else {
        if(types[t].first) shape(b,types[t].first,count);
        if(f==F_RESULT || f==F_TASK) shape(b,types[t].second,count);
        if(f==F_ARRAY) size_atom(b,types[t].array_length,count);
        atom(b,family_words[f],count);
    }
}
static void trace_type(Buffer *b,Type t,size_t start,size_t end,size_t bom) {
    char data[144];
    append(b,"\"canonical\":"); json_string(b,types[t].spelling);
    append(b,",\"shape\":[");
    int count=0;
    shape(b,t,&count);
    snprintf(data,sizeof(data),"],\"span\":[%zu,%zu],\"names\":[",start+bom,end+bom);
    append(b,data);
    int k=0;
    for(TypeUse *u=type_uses;u;u=u->next) {
        if(u->ref.start<start || u->ref.start>=end) continue;
        if(k++) append(b,",");
        snprintf(data,sizeof(data),"[%zu,%zu,%s,",u->ref.start+bom,
                 (u->ref.id?u->ref.suffix_end:u->ref.end)+bom,u->ref.id?"true":"false");
        append(b,data); json_string(b,u->ref.declaration->path_text); append(b,"]");
    }
    append(b,"]");
}
int wmain(int argc,wchar_t **argv) {
    int expressions=argc==3 && !wcscmp(argv[2],L"--expr-types");
    if(argc!=2 && !expressions) return 2;
    atexit(cleanup);
    const char *name=utf8(argv[1]);
    tool_document_location(name);
    track_edit_fields=1;
    int packed=0;
    (void)load_checked(name,&packed);
    size_t bom=source_has_bom?3:0;
    Buffer b={0};
    append(&b,"{");
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i];
        if(i) append(&b,",");
        json_string(&b,n->path_text);
        const SourceField *field=n->source_fields;
        if(expressions) {
            if(!n->expr) { append(&b,":{\"state\":\"absent\"}"); continue; }
            while(field && !equal(field->key,"value") && !equal(field->key,"items") &&
                  !equal(field->key,"count") && !equal(field->key,"test")) field=field->next;
            if(!field || !n->expr->type) abort();
            append(&b,":{\"state\":\"checked\",\"field\":"); json_string(&b,field->key);
            append(&b,",");
            trace_type(&b,n->expr->type,field->start,field->end,bom);
            append(&b,",\"annotations\":[");
            int k=0;
            for(size_t j=0;j<used;++j) if(captured[j].tokens==n->fields.t) {
                if(k++) append(&b,",");
                append(&b,"{");
                trace_type(&b,captured[j].type,captured[j].start,captured[j].end,bom);
                append(&b,"}");
            }
            append(&b,"]}");
            continue;
        }
        while(field && !equal(field->key,"type")) field=field->next;
        Type t=field?n->declared:n->binding_type;
        append(&b,":{\"state\":");
        json_string(&b,field?"declared":t?"inferred":"absent");
        if(t) {
            append(&b,",\"canonical\":"); json_string(&b,types[t].spelling);
            append(&b,",\"shape\":[");
            int count=0; shape(&b,t,&count); append(&b,"]");
        }
        if(field) {
            char data[128];
            snprintf(data,sizeof(data),",\"span\":[%zu,%zu],\"names\":[",field->start+bom,field->end+bom);
            append(&b,data);
            int k=0;
            for(TypeUse *u=type_uses;u;u=u->next) {
                if(u->ref.start<field->start || u->ref.start>=field->end) continue;
                if(k++) append(&b,",");
                snprintf(data,sizeof(data),"[%zu,%zu,%s,",u->ref.start+bom,
                         (u->ref.id?u->ref.suffix_end:u->ref.end)+bom,u->ref.id?"true":"false");
                append(&b,data); json_string(&b,u->ref.declaration->path_text); append(&b,"]");
            }
            append(&b,"]");
        }
        append(&b,"}");
    }
    append(&b,"}");
    free(captured);
    return puts(b.data)==EOF || fflush(stdout)==EOF;
}
