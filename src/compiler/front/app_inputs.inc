/* One input snapshot for both sides of a review or one build. The
   application buffers live outside each temporary linked syntax tree. */
typedef struct { const char *key,*lock_hash; Buffer files; int list_files; } AppManifest;
static AppManifest checked_app;

static void check_input_shape(ExpectedInputs expected,const char *lock_path) {
    if(expected.source && expected.multiple!=!!app_source_count)
        om_fail("E_ARGUMENT","검토 키에 맞는 단일 원문 또는 여러 원문을 지정하세요.");
    if(expected.source&&!expected.lock&&lock_path)
        om_fail("E_INPUT_LOCK","잠금 없이 검토한 입력에 잠금을 추가했습니다.");
}

static void check_input_libraries(ExpectedInputs expected,const char *lock_path,int count) {
    if(expected.lock&&(!lock_path||!count))
        om_fail("E_ARGUMENT","--expect-inputs에는 --lock과 의존 패키지가 필요합니다.");
    if(recheck_libraries&&!lock_path) om_fail("E_ARGUMENT","패키지를 다시 검사하려면 잠금 파일이 필요합니다.");
    if(count && !lock_path) om_fail("E_ARGUMENT","의존 패키지는 잠금 파일과 함께 지정하세요.");
}

static void add_app_source(const char *path,int capacity) {
    if(!app_sources) {
        app_sources=om_alloc((size_t)capacity*sizeof(*app_sources));
        app_source_count=1;
    }
    if(app_source_count>=MAX_NODES) om_fail("E_RESOURCE","앱 원문 파일 수가 한도를 넘었습니다.");
    app_sources[app_source_count++].path=path;
}

#include "input_list.inc"

/* Collect the ordered sources and their optional review key before loading
   any of them. A later --source may still change the shape of the key. */
static int app_snapshot_option(const wchar_t *option,const wchar_t *value,int capacity,ExpectedInputs *expected) {
    int source=!wcscmp(option,L"--source");
    if(!source && wcscmp(option,L"--expect-inputs")) return 0;
    if(!value || !*value || !wcsncmp(value,L"--",2))
        om_fail("E_ARGUMENT","--source와 --expect-inputs 다음에 값을 지정하세요.");
    if(source) add_app_source(utf8(value),capacity);
    else {
        if(expected->source) om_fail("E_ARGUMENT","--expect-inputs는 한 번만 지정하세요.");
        *expected=expected_inputs(utf8(value));
    }
    return 1;
}

static void clear_review_inputs(void) {
    app_sources=NULL;
    app_modules=app_module_names=NULL;
    app_instances=NULL;
    app_module_count=0;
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

/* Called after parsing the source fields and before binding any uses.
   Don't let a listed file join a hand-written module and gain access
   to its internals. Imported aliases are checked by attach_import. */
static void bind_app_module(Node *n,int explicit_scope) {
    if(!app_modules||!multiple_app_files||n->unit) return;
    int i=app_document(n->document_index);
    require_plan(n->filename==app_sources[i].path);
    const char *module=source_module(i);
    if(n->module) {
        if(module) om_fail("E_INPUT_MODULE","이미 모듈이 지정된 원문은 원문(source)으로 연결하세요.");
        if(bsearch(&n->module,app_module_names,app_module_count,sizeof(*app_module_names),compare_app_modules))
            om_fail("E_INPUT_MODULE","원문 모듈과 입력 목록의 모듈 이름이 겹칩니다: %s",n->module);
    } else if(module) {
        if(explicit_scope&&n->visibility==S_PUBLIC)
            om_fail("E_VISIBILITY","입력 목록으로 지정한 모듈의 범위는 모듈 또는 패키지입니다.");
        n->module=module;
        if(!explicit_scope) n->visibility=S_PACKAGE;
    }
}

static int app_document_count(void) { return app_source_count?app_source_count:1; }

static const char *app_label(int document) {
    return app_source_count?app_sources[document].label:NULL;
}

static void check_source_labels(void) {
    if(app_source_count&&!unique_source_labels(app_sources,app_source_count))
        om_fail("E_SOURCE","앱 원문마다 구별할 수 있는 파일 이름을 사용하세요.");
}

static void append_app_file(Buffer *files,const char *label,const char *hash,int i) {
    append(files,files->length?",{\"file\":" : "{\"file\":"); json_string(files,label);
    optional_property(files,"sourceTextSha256",hash);
    optional_property(files,"module",source_module(i));
    optional_property(files,"bindings",source_arguments(i)); append(files,"}");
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
    if(hash) append(&manifest,app_instances?"omnis-app-sources/3\n":
                              app_modules?"omnis-app-sources/2\n":"omnis-app-sources/1\n");
    for(int i=0;i<app_source_count;i++) {
        AppSource *file=app_sources+i;
        if(i) {
            AppInstance *instance=source_instance(i);
            const char *physical=instance?instance->path:file->path;
            tool_document_location(physical);
            file->label=source_label(i,physical);
            file->text=NULL;
            /* Repeated instances of the same file see a single snapshot,
               but have distinct diagnostic labels and checked trees. */
            if(instance) for(int j=1;j<i;++j) {
                AppInstance *prior=source_instance(j);
                if(prior && equal(prior->path,physical)) { file->text=app_sources[j].text; break; }
            }
            if(!file->text) file->text=read_source(physical);
            if(instance) file->path=file->label;
        }
        if(!hash) continue;
        const char *digest=revision_hash(file->text,strlen(file->text));
        char size[32]; snprintf(size,sizeof(size),"%zu:",strlen(file->label));
        append(&manifest,size); append(&manifest,file->label);
        if(app_modules) {
            const char *module=source_module(i);
            snprintf(size,sizeof(size),"%zu:",module?strlen(module):(size_t)0);
            append(&manifest,size);
            if(module) append(&manifest,module);
        }
        if(app_instances) {
            const char *args=source_arguments(i);
            snprintf(size,sizeof(size),"%zu:",args?strlen(args):(size_t)0);
            append(&manifest,size);
            if(args) append(&manifest,args);
        }
        append(&manifest,digest); append(&manifest,"\n");
        if(files) append_app_file(files,file->label,digest,i);
    }
    check_source_labels();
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

static char *read_build_inputs(const char *path,ExpectedInputs expected,const char *lock_hash,AppManifest *report) {
    const char *hash=NULL;
    char *source=read_app_snapshot(path,(expected.source||report)?&hash:NULL,
                                   report&&report->list_files?&report->files:NULL);
    if(expected.source&&!equal(expected.source,hash)) {
        if(app_source_count) {
            tool_document_location("<앱 원문 묶음>");
            om_fail("E_INPUT_SOURCE","검토한 앱과 원문이 다릅니다. 원문 이름, 순서, 모듈과 내용을 확인하세요.");
        }
        om_fail("E_INPUT_SOURCE","검토한 앱과 원문이 다릅니다. 변경한 원문을 다시 검토하세요.");
    }
    if(report) {
        /* A single linked file still uses the original source + lock key.
           Its display name is not part of the reviewed input. */
        report->key=input_key(hash,lock_hash,!!app_source_count);
        if(report->list_files&&!app_source_count) append_app_file(&report->files,obc_basename(path),hash,0);
        report->lock_hash=lock_hash;
    }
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
