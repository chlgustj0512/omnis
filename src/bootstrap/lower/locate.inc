/* Read once. An ONS offset belongs to its decoded source, never to the
   package's serialized JSON. A selector may name any statement, not just
   a declaration. The unfiltered map follows physical order and omits text. */
enum LocateDetail { LOCATE_SOURCE, LOCATE_DECLARATION, LOCATE_TOKENS, LOCATE_FIELDS, LOCATE_TYPE, LOCATE_EXPR_TYPES };
static void write_fields(Buffer *out,Node *n,const char *source,int bom,const char *filter) {
    if(!n->scan || !n->scan->has_fields)
        om_fail("E_FIELD_PROFILE","문장 속성을 읽는 생성기가 필요합니다.");
    append(out,",\"fields\":[");
    int found=0;
    for(int i=0;i<n->scan->field_count;++i) {
        const OmField *f=n->scan->fields+i;
        if(equal(f->key,"id") || (filter && !equal(filter,f->key))) continue;
        if(found++) append(out,",");
        const Token *t=n->fields.t;
        size_t begin=t[f->first].start,end=t[f->after-1].end;
        char data[180];
        append(out,"{\"key\":"); json_string(out,f->key);
        if(f->first==f->label) append(out,",\"implicit\":true");
        else {
            /* labelRange covers the exact spelling, excluding the colon. */
            snprintf(data,sizeof(data),",\"implicit\":false,\"labelRange\":[%zu,%zu]",
                     bom+t[f->label].start,bom+t[f->first-2].end);
            append(out,data);
        }
        snprintf(data,sizeof(data),",\"byteRange\":[%zu,%zu],\"text\":",bom+begin,bom+end);
        append(out,data); json_string(out,om_copy(source+begin,end-begin)); append(out,"}");
    }
    if(filter && !found) { location(n); om_fail("E_FIELD","문장에 지정한 속성이 없습니다."); }
    append(out,"]");
}
/* One-based part numbers are local to this one type. An ID on a record
   identifies the declaration, including when the use has no pin of its own. */
static void write_type_declaration(Buffer *out,Node *r) {
    require_type_plan(r!=NULL);
    append(out,"{\"path\":"); json_string(out,r->path_text);
    if(r->id) { append(out,",\"id\":"); json_string(out,r->id); }
    if(r->module) { append(out,",\"module\":"); json_string(out,r->module); }
    append(out,",\"name\":"); json_string(out,r->name);
    append(out,"}");
}
static void write_inferred_records(Buffer *out,Type t,int *count) {
    if(!t) return;
    if(types[t].family==F_RECORD) {
        if((*count)++) append(out,",");
        write_type_declaration(out,record_decls[t]);
        return;
    }
    write_inferred_records(out,types[t].first,count);
    write_inferred_records(out,types[t].second,count);
}
static void write_parts(Buffer *out,Node *n,int bom,const OmField *slot,const Type *steps);
static void write_type_detail(Buffer *out,Node *n,int bom) {
    const OmField *slot=NULL;
    if(n->scan) for(int i=0;i<n->scan->field_count;++i)
        if(equal(n->scan->fields[i].key,"type")) slot=n->scan->fields+i;
    append(out,",\"type\":{\"state\":");
    if(!slot) {
        if(n->binding_type) {
            int count=0;
            append(out,"\"inferred\",\"canonical\":"); json_string(out,types[n->binding_type].spelling);
            append(out,",\"records\":["); write_inferred_records(out,n->binding_type,&count); append(out,"]");
        } else append(out,"\"absent\"");
        append(out,"}");
        return;
    }
    require_type_plan(n->type_steps && slot->part_count>0);
    append(out,"\"declared\",\"canonical\":"); json_string(out,types[n->declared].spelling);
    write_parts(out,n,bom,slot,n->type_steps);
    append(out,"}");
}
static void write_parts(Buffer *out,Node *n,int bom,const OmField *slot,const Type *steps) {
    char data[176];
    snprintf(data,sizeof(data),",\"root\":%d,\"parts\":[",slot->part_count);
    append(out,data);
    Token *t=n->fields.t;
    for(int i=0;i<slot->part_count;++i) {
        const OmTypePart *part=slot->parts+i;
        if(i) append(out,",");
        append(out,"{\"key\":"); json_string(out,part->op);
        snprintf(data,sizeof(data),",\"byteRange\":[%zu,%zu],\"children\":[",
                 t[part->first].start+bom,t[part->after-1].end+bom);
        append(out,data);
        for(int k=0;k<part->arity;++k) {
            snprintf(data,sizeof(data),"%s%d",k?",":"",part->child[k]+1); append(out,data);
        }
        append(out,"]");
        if(equal(part->op,"size")) {
            append(out,",\"value\":"); append(out,t[part->first].s);
        } else if(equal(part->op,"record")) {
            Node *r=record_decls[steps[i]];
            require_type_plan(r!=NULL);
            append(out,part->id>=0?",\"pinned\":true":",\"pinned\":false");
            append(out,",\"declaration\":"); write_type_declaration(out,r);
        }
        append(out,"}");
    }
    append(out,"]");
}
static void write_expression_types(Buffer *out,Node *n,int bom) {
    append(out,",\"expression\":{");
    if(!n->expr) { append(out,"\"state\":\"absent\"}"); return; }
    const OmField *field=NULL;
    require_type_plan(n->scan && n->scan->has_fields);
    for(int i=0;i<n->scan->field_count;++i) {
        const OmField *f=n->scan->fields+i;
        if(equal(f->key,"value") || equal(f->key,"items") || equal(f->key,"count") || equal(f->key,"test")) field=f;
    }
    require_type_plan(field!=NULL);
    append(out,"\"state\":\"checked\",\"field\":"); json_string(out,field->key);
    char data[128];
    Token *t=n->fields.t;
    snprintf(data,sizeof(data),",\"byteRange\":[%zu,%zu],\"canonical\":",
             t[field->first].start+bom,t[field->after-1].end+bom);
    append(out,data);
    Type result=n->expr->type;
    require_type_plan(result!=TY_NONE);
    json_string(out,types[result].spelling);
    append(out,",\"records\":[");
    int records=0;
    write_inferred_records(out,result,&records);
    append(out,"],\"annotations\":[");
    for(int i=0;i<n->scan->annotation_count;++i) {
        InlineType *use=n->annotations+i;
        if(i) append(out,",");
        append(out,"{\"canonical\":"); json_string(out,types[use->type].spelling);
        write_parts(out,n,bom,n->scan->annotations+i,use->steps);
        append(out,"}");
    }
    append(out,"]}");
}
static void write_word_detail(Buffer *out,Node *n,int bom,enum LocateDetail detail) {
    char data[176];
    snprintf(data,sizeof(data),",\"headEnd\":%zu,\"declared\":",n->kind_end+bom);
    append(out,data);
    if(has_declared_name(n->kind)) {
        snprintf(data,sizeof(data),"{\"begin\":%zu,\"end\":%zu,\"value\":",
                 n->name_site.start+bom,n->name_site.end+bom);
        append(out,data); json_string(out,n->name); append(out,"}");
    } else append(out,"{\"state\":\"none\"}");
    if(detail!=LOCATE_TOKENS) return;
    const char *names[]={"end","name","number","string","quoted","punct","bits"};
    append(out,",\"tokens\":[");
    for(int i=0;i<n->fields.n;++i) {
        Token t=n->fields.t[i];
        if(i) append(out,",");
        snprintf(data,sizeof(data),"{\"kind\":\"%s\",\"begin\":%zu,\"end\":%zu,\"line\":%d,\"value\":",
                 names[t.kind],t.start+bom,t.end+bom,t.line);
        append(out,data); json_string(out,t.s); append(out,"}");
    }
    append(out,"]");
}
static void write_source_row(Buffer *out,Node *n,const char *source,int bom,int text,enum LocateDetail detail,const char *filter) {
    const OmSourceRow *r=&source_rows[n->document_index];
    char values[180];
    snprintf(values,sizeof(values),"{\"line\":%d,\"byteRange\":[%d,%d],\"numberAt\":%d,\"path\":",
             r->line,bom+r->begin,bom+r->end,bom+r->number_at);
    append(out,values); json_string(out,n->path_text);
    if(n->id) { append(out,",\"id\":"); json_string(out,n->id); }
    append(out,",\"kind\":"); json_string(out,kind_names[n->kind]);
    if(n->parent) {
        snprintf(values,sizeof(values),",\"parent\":{\"numberAt\":%d,\"path\":",bom+r->parent_at);
        append(out,values); json_string(out,n->parent->path_text);
        if(n->parent->id) { append(out,",\"id\":"); json_string(out,n->parent->id); }
        append(out,"}");
    }
    if(detail==LOCATE_TYPE) write_type_detail(out,n,bom);
    else if(detail==LOCATE_EXPR_TYPES) write_expression_types(out,n,bom);
    else if(detail==LOCATE_FIELDS) write_fields(out,n,source,bom,filter);
    else if(detail!=LOCATE_SOURCE) write_word_detail(out,n,bom,detail);
    if(text && detail==LOCATE_SOURCE) {
        append(out,",\"text\":");
        json_string(out,om_copy(source+r->begin,(size_t)(r->end-r->begin)));
    }
    append(out,"}");
}
static int standalone_locate(int argc,wchar_t **argv) {
    atexit(cleanup);
    const char *input=utf8(argv[2]),*expected=NULL;
    tool_document_location(input);
    if(argc>=5 && !wcscmp(argv[argc-2],L"--expect-sha256")) {
        expected=utf8(argv[argc-1]); argc-=2;
        if(strlen(expected)!=64 || strspn(expected,"0123456789abcdef")!=64)
            om_fail("E_ARGUMENT","파일 지문은 소문자 16진수 64자리입니다.");
    }
    enum LocateDetail detail=LOCATE_SOURCE;
    if(argc>3 && !wcscmp(argv[3],L"--declaration")) detail=LOCATE_DECLARATION;
    if(argc>3 && !wcscmp(argv[3],L"--tokens")) detail=LOCATE_TOKENS;
    if(argc>3 && !wcscmp(argv[3],L"--type")) detail=LOCATE_TYPE;
    if(argc>3 && !wcscmp(argv[3],L"--expr-types")) detail=LOCATE_EXPR_TYPES;
    if(argc>3 && !wcscmp(argv[3],L"--fields")) detail=LOCATE_FIELDS;
    const char *filter=NULL;
    int first=detail==LOCATE_SOURCE?3:4;
    if(argc>3 && !wcscmp(argv[3],L"--field")) {
        if(argc<6 || !*argv[4] || argv[4][0]==L'-')
            om_fail("E_ARGUMENT","속성 이름과 문장 번호 또는 고정 ID가 필요합니다.");
        filter=canonical(utf8(argv[4]));
        detail=LOCATE_FIELDS;
        first=5;
    }
    for(int i=first;i<argc;++i)
        if(!*argv[i] || argv[i][0]==L'-') om_fail("E_ARGUMENT","문장 번호 또는 고정 ID를 지정하세요.");
    size_t bytes;
    char *raw=read_file_bytes(input,ONS_LIMIT,&bytes);
    const char *digest=revision_hash(raw,bytes);
    if(expected && !equal(digest,expected)) om_fail("E_REVISION","조회 대상 파일의 지문이 달라졌습니다.");
    open_standalone_checker(NULL,NULL);
    int packed=0;
    char *source=check_text_document(source_text(raw,bytes),&packed);
    int bom=source_has_bom?3:0;
    Buffer out={0};
    append(&out,"{\"fileSha256\":"); json_string(&out,digest);
    append(&out,",\"coordinates\":"); json_string(&out,packed?"decoded-omni":"file");
    if(packed) {
        append(&out,",\"revision\":"); json_string(&out,loaded_revision);
        append(&out,",\"decodedSha256\":"); json_string(&out,revision_hash(source,strlen(source)));
    }
    append(&out,",\"statements\":[");
    if(argc==first) {
        Node **ordered=om_alloc((size_t)(node_count+1)*sizeof(*ordered));
        for(int i=0;i<node_count;++i) ordered[nodes[i]->document_index]=nodes[i];
        for(int i=0;i<node_count;++i) {
            if(i) append(&out,",");
            write_source_row(&out,ordered[i],source,bom,0,detail,filter);
        }
    } else {
        Selection seen=empty_selection();
        for(int i=first;i<argc;++i) {
            const char *key=utf8(argv[i]);
            Node *n=node_with_id(key);
            if(!n) for(int j=0;j<node_count;++j)
                if(equal(key,nodes[j]->path_text)) { n=nodes[j]; break; }
            if(!n || seen.seen[n->document_index])
                om_fail("E_ID","현재 문서의 서로 다른 문장 번호 또는 고정 ID를 확인하세요.");
            select_node(&seen,n);
            if(i>first) append(&out,",");
            write_source_row(&out,n,source,bom,1,detail,filter);
        }
    }
    append(&out,"]}");
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","문장 위치를 쓸 수 없습니다.");
    return 0;
}
