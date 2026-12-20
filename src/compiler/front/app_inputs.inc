/* One input snapshot for both sides of a review or one build. The
   application buffers live outside each temporary linked syntax tree. */
static const char *checked_app_key;
static Buffer checked_app_files;

static void add_app_source(const char *path,int capacity) {
    if(!app_sources) {
        app_sources=om_alloc((size_t)capacity*sizeof(*app_sources));
        app_source_count=1;
    }
    if(app_source_count>=MAX_NODES) om_fail("E_RESOURCE","앱 원문 파일 수가 한도를 넘었습니다.");
    app_sources[app_source_count++].path=path;
}

static void clear_review_inputs(void) {
    app_sources=NULL;
    app_source_count=multiple_app_files=0;
}

static int app_document(int index) {
    int lo=0,hi=app_source_count;
    while(lo+1<hi) {
        int mid=(lo+hi)/2;
        if(index<app_sources[mid].first) hi=mid;
        else lo=mid;
    }
    return lo;
}

static int app_document_count(void) { return app_source_count?app_source_count:1; }

static const char *app_label(int document) {
    return app_source_count?app_sources[document].label:NULL;
}

/* The label is part of observable diagnostics. Frame its UTF-8 bytes
   explicitly and append a fixed-width digest of the actual source buffer.
   A directory move alone therefore leaves the key unchanged. */
static char *read_app_snapshot(const char *path,const char **hash,Buffer *files) {
    tool_document_location(path);
    char *source=read_source(path);
    if(!app_source_count) {
        if(hash) *hash=revision_hash(source,strlen(source));
        return source;
    }
    app_sources[0]=(AppSource){path,obc_basename(path),source,0};
    Buffer manifest={0};
    if(hash) append(&manifest,"omnis-app-sources/1\n");
    for(int i=0;i<app_source_count;i++) {
        AppSource *file=app_sources+i;
        if(i) {
            tool_document_location(file->path);
            file->label=obc_basename(file->path);
            file->text=read_source(file->path);
        }
        if(!hash) continue;
        const char *digest=revision_hash(file->text,strlen(file->text));
        char size[32]; snprintf(size,sizeof(size),"%zu:",strlen(file->label));
        append(&manifest,size); append(&manifest,file->label);
        append(&manifest,digest); append(&manifest,"\n");
        if(files) {
            append(files,i?",{\"file\":":"{\"file\":"); json_string(files,file->label);
            optional_property(files,"sourceTextSha256",digest); append(files,"}");
        }
    }
    if(!unique_source_labels(app_sources,app_source_count))
        om_fail("E_SOURCE","앱 원문마다 구별할 수 있는 파일 이름을 사용하세요.");
    if(hash) *hash=revision_hash(manifest.data,manifest.length);
    multiple_app_files=1;
    tool_document_location(path);
    return source;
}

static char *read_review_inputs(int *start,int count,char **args,const char **hash,Buffer *files) {
    int i=3;
    while(i<count && equal(args[i],"--source")) {
        if(i+1>=count || !*args[i+1] || !strncmp(args[i+1],"--",2))
            om_fail("E_ARGUMENT","--source 다음에 추가 원문을 지정하세요.");
        add_app_source(args[i+1],count);
        i+=2;
    }
    if(i>=count) om_fail("E_ARGUMENT","앱 원문 뒤에 잠근 패키지를 지정하세요.");
    *start=i;
    return read_app_snapshot(args[2],hash,files);
}

static char *read_build_inputs(const char *path,ExpectedInputs expected,const char *lock_hash) {
    int preview=app_source_count&&target_view.active;
    const char *hash=NULL;
    char *source=read_app_snapshot(path,(expected.source||preview)?&hash:NULL,
                                   preview&&target_view.json?&checked_app_files:NULL);
    if(expected.source&&!equal(expected.source,hash)) {
        if(app_source_count) {
            tool_document_location("<앱 원문 묶음>");
            om_fail("E_INPUT_SOURCE","검토한 앱과 원문이 다릅니다. 원문 이름과 순서, 내용을 확인하세요.");
        }
        om_fail("E_INPUT_SOURCE","검토한 앱과 원문이 다릅니다. 변경한 원문을 다시 검토하세요.");
    }
    if(preview) checked_app_key=input_key(hash,lock_hash,1);
    return source;
}

static void parse_additional_sources(char *source,const char *path) {
    if(!app_source_count) return;
    require_plan(app_sources[0].text==source&&app_sources[0].path==path);
    if(!node_count) om_fail("E_STRUCTURE","앱 원문이 비었습니다.");
    for(int i=1;i<app_source_count;i++) {
        AppSource *file=&app_sources[i];
        tool_document_location(file->path);
        file->first=node_count;
        parse_document(file->text);
        if(node_count==file->first) om_fail("E_STRUCTURE","앱 원문이 비었습니다.");
    }
}
