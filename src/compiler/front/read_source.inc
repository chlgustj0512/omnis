/* A lexical view of unfinished source. Use the embedded Omnis readers,
   never the type checker, package loader or an entry in the user's file. */
#define OM_READ_SOURCE_USAGE "omnis read-source 원문 번호 [번호 ...] [--tokens | --declaration] [--expect-sha256 파일지문]\nomnis read-source --inputs 입력목록 [--dependencies]"
typedef struct ReadSelection {
    const char *path;
    OmSourceRow *row;
    struct ReadSelection *next;
    size_t offset,length;
} ReadSelection;

static void read_failure(Buffer *out,const char *code,int offset,int line) {
    append(out,",\"status\":\"error\",\"code\":"); json_string(out,code);
    append(out,",\"byteOffset\":"); integer_text(out,offset);
    append(out,",\"line\":"); integer_text(out,line);
}
static void read_spelling(Buffer *out,const OmWord *w,int start) {
    append(out,"\"begin\":"); integer_text(out,start+w->begin);
    append(out,",\"end\":"); integer_text(out,start+w->end);
    append(out,",\"value\":"); json_string(out,word_text(w));
}
static void read_tokens(Buffer *out,const OmScan *scan,const char *text,int start,int line) {
    append(out,",\"headEnd\":"); integer_text(out,start+scan->kind_end);
    append(out,",\"tokens\":[");
    for(int i=0;i<scan->count;++i) {
        const OmWord *w=scan->words+i;
        append(out,i?",{\"kind\":" : "{\"kind\":"); json_string(out,om_word_label(w->kind));
        append(out,","); read_spelling(out,w,start);
        append(out,",\"line\":"); integer_text(out,line+w->line-1);
        append(out,",\"raw\":"); json_string(out,om_copy(text+start+w->begin,(size_t)(w->end-w->begin)));
        append(out,"}");
    }
    append(out,"]");
}
static int read_selection(Buffer *out,ReadSelection *item,const char *text,enum LocateDetail mode) {
    const char *path=item->path;
    OmSourceRow *row=item->row;
    append(out,"\"path\":"); json_string(out,path);
    if(!row) { append(out,",\"status\":\"missing\""); return 1; }
    int begin=row->begin,end=row->end;
    append(out,",\"byteRange\":["); integer_text(out,begin);
    append(out,","); integer_text(out,end); append(out,"]");
    OmScan scan={0};
    int start=row->number_at+(int)strlen(path),status=1;
    if(mode!=LOCATE_SOURCE) {
        /* The layout reader owns line boundaries. The generator expects
           the first keyword at byte zero, like the compiler's row adapter. */
        while(start<end && space(text[start])) ++start;
        status=om_read_words(text+start,end-start,&scan,om_alloc);
        if(status<0) {
            append(out,",\"status\":\"error\",\"code\":\"E_RESOURCE\",\"stage\":\"lexer-runtime\",\"statementLine\":");
            integer_text(out,row->line);
            return 2;
        }
    }
    if(mode!=LOCATE_DECLARATION) {
        append(out,",\"text\":"); json_string(out,om_copy(text+begin,(size_t)(end-begin)));
        if(row->parent_at<0) append(out,",\"parent\":{\"kind\":\"none\"}");
        else {
            const char *dash=strrchr(path,'-');
            require_row(dash!=NULL);
            append(out,",\"parent\":{\"kind\":\"statement\",\"path\":");
            json_string(out,om_copy(path,(size_t)(dash-path)));
            append(out,",\"numberAt\":"); integer_text(out,row->parent_at); append(out,"}");
        }
    }
    if(!status) {
        read_failure(out,scan.error,start+scan.error_at,row->line+scan.error_line-1);
        return 2;
    }
    append(out,",\"status\":\"found\",\"line\":"); integer_text(out,row->line);
    if(mode!=LOCATE_SOURCE) {
        append(out,",\"kind\":"); json_string(out,scan.kind);
        append(out,",\"declared\":");
        if(!scan.declared.count) append(out,"null");
        else { append(out,"{"); read_spelling(out,&scan.declared,start); append(out,"}"); }
        if(mode==LOCATE_TOKENS) read_tokens(out,&scan,text,start,row->line);
    }
    return 0;
}

/* Resolve only named members. A normal source search must still work
   before the lock or libraries exist. Never grant data-file access. */
static void input_path_json(Buffer *out,const char *name,int part,const char *kind) {
    tool_document_location(name);
    HANDLE h=CreateFileW(wide(name),FILE_READ_ATTRIBUTES,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);
    if(h==INVALID_HANDLE_VALUE) om_fail("E_IO","%s 파일을 열 수 없습니다.",kind);
    const wchar_t *actual=app_member_location(h,input_folder);
    CloseHandle(h);
    if(!actual) om_fail("E_INPUT_PATH","입력 목록의 폴더 안에 있는 일반 파일만 읽을 수 있습니다.");
    append(out,"{\"path\":"); json_string(out,name);
    append(out,",\"resolved\":"); json_string(out,utf8(actual));
    if(part>=0) {
        optional_property(out,"module",source_module(part));
        optional_property(out,"bindings",source_arguments(part));
        if(source_instance(part)) optional_property(out,"file",app_sources[part].label);
    }
    append(out,"}");
}

static int source_paths(const char *path,int dependencies) {
    const char *lock=NULL;
    char **libs=NULL;
    int count=0;
    read_input_list(&path,&lock,&count,&libs);
    Buffer out={0};
    append(&out,app_instances?"{\"format\":\"omnis-source-paths/2\",\"sources\":[":
                              "{\"format\":\"omnis-source-paths/1\",\"sources\":[");
    for(int i=0;i<app_document_count();++i) {
        const char *name=i?app_sources[i].path:path;
        if(app_source_count) app_sources[i].label=source_label(i,name);
        if(i) append(&out,",");
        input_path_json(&out,name,i,"원문");
    }
    check_source_labels();
    append(&out,"]");
    if(dependencies) {
        append(&out,",\"lock\":");
        if(lock) input_path_json(&out,lock,-1,"잠금"); else append(&out,"null");
        append(&out,",\"libraries\":[");
        for(int i=0;i<count;++i) {
            if(i) append(&out,",");
            input_path_json(&out,libs[i],-1,"패키지");
        }
        append(&out,"]");
    }
    append(&out,"}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","앱 원문 목록을 출력하지 못했습니다.");
    return 0;
}

static int read_source_command(int argc,wchar_t **argv) {
    atexit(cleanup);
    SetConsoleOutputCP(CP_UTF8);
    if(take_input_list(&argc,argv)) {
        int dependencies=argc==4&&!wcscmp(argv[3],L"--dependencies");
        if(argc!=3&&!dependencies) om_fail("E_ARGUMENT",OM_READ_SOURCE_USAGE);
        return source_paths(utf8(argv[2]),dependencies);
    }
    if(argc<4) om_fail("E_ARGUMENT",OM_READ_SOURCE_USAGE);
    const char *file=utf8(argv[2]),*expected=NULL;
    enum LocateDetail mode=LOCATE_SOURCE;
    ReadSelection *buckets[MAX_NODES]={0};
    ReadSelection **order=om_alloc((size_t)argc*sizeof(*order));
    int n=0;
    for(int i=3;i<argc;++i) {
        const char *arg=utf8(argv[i]);
        if(equal(arg,"--expect-sha256") && !expected && i+1<argc) {
            expected=utf8(argv[++i]);
            if(strlen(expected)!=64 || strspn(expected,"0123456789abcdef")!=64)
                om_fail("E_ARGUMENT","기준 원문 지문은 소문자 16진수 64자리입니다.");
        } else if(mode==LOCATE_SOURCE && equal(arg,"--tokens")) mode=LOCATE_TOKENS;
        else if(mode==LOCATE_SOURCE && equal(arg,"--declaration")) mode=LOCATE_DECLARATION;
        else {
            if(!obc_path(arg)) om_fail("E_ARGUMENT",OM_READ_SOURCE_USAGE);
            unsigned h=plan_hash(2166136261u,arg,strlen(arg))%MAX_NODES;
            ReadSelection *item=buckets[h];
            while(item && !equal(item->path,arg)) item=item->next;
            if(!item) {
                item=om_alloc(sizeof(*item));
                item->path=arg; item->next=buckets[h]; buckets[h]=item;
            }
            order[n++]=item;
        }
    }
    if(!n) om_fail("E_ARGUMENT",OM_READ_SOURCE_USAGE);
    tool_document_location(file);
    size_t bytes;
    char *text=read_file_bytes(file,ONS_LIMIT,&bytes);
    const char *digest=revision_hash(text,bytes);
    int stale=expected && !equal(digest,expected);
    int count=0,code=0;
    OmSourceError error={0};
    if(!stale) {
        int capacity=1;
        for(size_t i=0;i<bytes;++i) if(text[i]=='\n' && capacity<OM_ORIGIN_LIMIT) ++capacity;
        OmSourceRow *rows=om_alloc((size_t)capacity*sizeof(*rows));
        om_open_raw_source();
        count=om_source_rows(text,(int)bytes,0,rows,capacity,&error);
        int opened=0;
        for(int i=0;i<count;++i) {
            OmSourceRow *row=rows+i;
            require_row(row->begin<=row->number_at && row->number_at<row->end && row->end<=(int)bytes);
            /* The Omnis reader validated the numbering and parent links.
               Match the requested spelling at its exact byte position. */
            const char *key=text+row->number_at;
            int length=0;
            while(row->number_at+length<row->end && !space(key[length])) ++length;
            require_row(length && row->number_at+length<row->end);
            unsigned h=plan_hash(2166136261u,key,length)%MAX_NODES;
            for(ReadSelection *s=buckets[h];s;s=s->next) {
                if(strlen(s->path)!=(size_t)length || memcmp(s->path,key,(size_t)length)) continue;
                require_row(!s->row);
                s->row=row;
                if(!opened && mode!=LOCATE_SOURCE) { om_generator_open(NULL); opened=1; }
            }
        }
    }
    Buffer out={0};
    append(&out,"{\"sourceSha256\":"); json_string(&out,digest);
    if(stale || count<0) {
        if(n==1) { append(&out,",\"path\":"); json_string(&out,order[0]->path); }
        else {
            append(&out,",\"paths\":[");
            for(int i=0;i<n;++i) { if(i) append(&out,","); json_string(&out,order[i]->path); }
            append(&out,"]");
        }
        if(stale) { append(&out,",\"status\":\"stale\""); code=1; }
        else { read_failure(&out,error.code,error.offset,error.line); code=2; }
    } else {
        append(&out,n==1?",":",\"status\":\"batch\",\"statements\":[");
        for(int i=0;i<n;++i) {
            ReadSelection *s=order[i];
            if(n>1) append(&out,i?",{":"{");
            /* Offsets survive a growing buffer. Repeated selectors reuse
               bytes already written, including a missing or failed row. */
            if(s->length) append_bytes(&out,out.data+s->offset,s->length);
            else {
                s->offset=out.length;
                int status=read_selection(&out,s,text,mode);
                s->length=out.length-s->offset;
                if(status>code) code=status;
            }
            if(n>1) append(&out,"}");
        }
        if(n>1) append(&out,"]");
    }
    append(&out,"}");
    puts(out.data);
    return code;
}
