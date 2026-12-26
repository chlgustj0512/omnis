/* Inspect a checked document without running the selected function. */
#define OM_ENTRY_USAGE "omnis entry-contract 파일 (함수 | --id 고정번호) [--source 추가원문 ...] [--lock 잠금 --library 패키지 ...] [--expect-inputs 키] [--json]\nomnis entry-contract --inputs 목록 (함수 | --id 고정번호) [--expect-inputs 키] [--json]"

/* Solve the finite-data question once per type, including recursive records.
   Fields need all children. A sum needs just one reachable alternative.
   An unseeded cycle contributes no finite value. */
typedef struct EntryEdge EntryEdge;
struct EntryEdge { Type parent; EntryEdge *next; };
enum { SHAPE_UNREACHED, SHAPE_LITERAL, SHAPE_SUPPLIED };
typedef struct { int missing,ready; EntryEdge *parents; } EntryShape;
static void entry_needs(EntryShape *shapes,Type parent,Type child) {
    if(child<=TY_NONE || child>=type_count)
        om_fail("E_ENTRY_POLICY","입력의 하위 자료형을 확인하지 못했습니다.");
    EntryEdge *edge=om_alloc(sizeof(*edge));
    *edge=(EntryEdge){parent,shapes[child].parents};
    shapes[child].parents=edge;
    ++shapes[parent].missing;
}
static EntryShape *entry_shapes(void) {
    EntryShape *shapes=om_alloc(sizeof(*shapes)*(size_t)type_count);
    Type *queue=om_alloc(sizeof(*queue)*(size_t)type_count);
    int head=0,tail=0;
    for(Type t=1;t<type_count;++t) {
        switch(entry_form(t)) {
            case ENTRY_DATA: break;
            case ENTRY_LIVE: case ENTRY_SUPPLIED: case ENTRY_GRANT: continue;
            case ENTRY_FIELDS:
                if(!record_decls[t]) om_fail("E_ENTRY_POLICY","묶음 선언을 찾지 못했습니다.");
                for(Node *f=record_decls[t]->child;f;f=f->next) entry_needs(shapes,t,f->declared);
                break;
            case ENTRY_ELEMENT: entry_needs(shapes,t,types[t].first); break;
            case ENTRY_BRANCH:
                entry_needs(shapes,t,types[t].first);
                entry_needs(shapes,t,types[t].second);
                shapes[t].missing=1;
                break;
            case ENTRY_UNCLASSIFIED:
                om_fail("E_ENTRY_POLICY","시작 입력에 대한 규칙이 없는 자료형입니다.");
        }
        if(!shapes[t].missing) { shapes[t].ready=SHAPE_LITERAL; queue[tail++]=t; }
    }
    /* First close over data. Then allow driver-supplied values, conservatively
       including errors and nested grants. For example, fold-file passes a
       file.chunk by position even though --arg cannot construct one. Each
       type enters the queue at most once across both passes. */
    for(int phase=SHAPE_LITERAL;phase<=SHAPE_SUPPLIED;++phase) {
        if(phase==SHAPE_SUPPLIED) for(Type t=1;t<type_count;++t) {
            EntryForm form=entry_form(t);
            if(form==ENTRY_SUPPLIED || form==ENTRY_GRANT) {
                shapes[t].ready=phase;
                queue[tail++]=t;
            }
        }
        while(head<tail) {
            for(EntryEdge *e=shapes[queue[head++]].parents;e;e=e->next) {
                EntryShape *parent=shapes+e->parent;
                if(!parent->ready && !--parent->missing) {
                    parent->ready=phase;
                    queue[tail++]=e->parent;
                }
            }
        }
    }
    return shapes;
}
static int entry_by_id(const char *id) {
    int index=-1;
    id=validate_id(id);
    for(int i=0;i<function_count;i++) {
        Node *n=functions[i].node;
        if(!n->id || !equal(n->id,id)) continue;
        if(index>=0) om_fail("E_ENTRY","여러 패키지에 같은 고정 번호가 있습니다. 이름과 별명을 지정하세요.");
        index=i;
    }
    if(index<0) om_fail("E_NAME","고정 번호가 일치하는 함수가 없습니다.");
    return index;
}
static void entry_report(Function *fn,int packed,int json,const AppManifest *app) {
    Node *n=fn->node;
    int access=access_decision(NULL,n);
    EntryShape *shapes=entry_shapes();
    Type inputs[MAX_PARAMS];
    int runtime=0,requires_live=0;
    for(int k=0;k<fn->params;++k) {
        Type t=inputs[k]=fn->inputs[k]->declared;
        if(shapes[t].ready!=SHAPE_LITERAL && entry_form(t)!=ENTRY_GRANT) runtime=1;
        if(shapes[t].ready==SHAPE_UNREACHED) requires_live=1;
    }
    /* Imported declarations have a separate standalone entry contract.
       A public/package interface must retain its order even for live inputs. */
    Buffer bindings={0};
    int device=0;
    if(access==ACCESS_OK && !n->unit) for(VirtMode mode=VT_SINGLE;mode<VT_MODES;mode++) {
        if(vt_mismatch(mode,fn->params,inputs,fn->result)!=VT_MATCH) continue;
        if(device) append(&bindings,json?",":"\n  ");
        target_binding(&bindings,mode,fn,json);
        device=1;
    }
    /* A device can supply live channel ends by position, even when the
       ordinary host runner cannot manufacture them from arguments. */
    int protect=n->unit || (access==ACCESS_OK && (n->module || !requires_live || device));
    const char *status=n->unit?"library":access!=ACCESS_OK?"module-only":
                       runtime?"runtime-required":"positional";
    Buffer out={0};
    char number[64];
    if(json) {
        append(&out,"{\"format\":\"omnis-entry-contract/1\"");
        if(app) {
            optional_property(&out,"inputKey",app->key);
            append(&out,",\"sources\":["); append(&out,app->files.data); append(&out,"]");
        }
        optional_property(&out,"name",n->name);
        optional_property(&out,"module",n->module);
        optional_property(&out,"alias",n->alias);
        optional_property(&out,"visibility",n->module?visibility_names[n->visibility]:NULL);
        optional_property(&out,"functionId",n->id);
        if(n->unit) {
            Library *lib=active_lock->libs+n->unit;
            optional_property(&out,"packageId",lib->id);
            optional_property(&out,"revision",lib->revision);
        } else if(packed) {
            optional_property(&out,"packageId",package_id);
            optional_property(&out,"revision",loaded_revision);
        }
        optional_property(&out,"status",status);
        append(&out,",\"deviceBindings\":[");
        if(device) append(&out,bindings.data);
        append(&out,"]");
        snprintf(number,sizeof(number),",\"unit\":%d,\"accessAllowed\":%s",n->unit,access==ACCESS_OK?"true":"false");
        append(&out,number);
        append(&out,requires_live?",\"requiresLiveInput\":true":",\"requiresLiveInput\":false");
        append(&out,protect?",\"protectPosition\":true":",\"protectPosition\":false");
        append(&out,",\"inputs\":[");
    } else {
        if(n->module) printf("%s::",n->alias?n->alias:n->module);
        printf("%s · %s · %s\n",n->name,n->unit?"연결된 패키지의 함수":access!=ACCESS_OK?"모듈 내부 전용":
               runtime?"실행 중에 얻는 입력 필요":"위치로 입력 가능 (실제 값은 별도 검사)",
               protect?"기존 입력 순서 보호":"입력 순서 변경 검토 가능");
    }
    for(int k=0;k<fn->params;++k) {
        Node *input=fn->inputs[k];
        Type t=input->declared;
        const char *mode=shapes[t].ready==SHAPE_LITERAL?"argument":entry_form(t)==ENTRY_GRANT?"read-file":"runtime";
        if(json) {
            snprintf(number,sizeof(number),"%s{\"slot\":%d",k?",":"",k);
            append(&out,number);
            optional_property(&out,"name",input->name);
            optional_property(&out,"id",input->id);
            optional_property(&out,"type",types[t].spelling);
            optional_property(&out,"mode",mode);
            append(&out,"}");
        } else printf("  %d. %s %s · %s\n",k+1,input->name?input->name:"",types[t].spelling,
                      shapes[t].ready==SHAPE_LITERAL?"--arg":entry_form(t)==ENTRY_GRANT?"--read-file":"실행 중에 전달");
    }
    if(json) { append(&out,"]}"); puts(out.data); }
    else if(device) printf("가상 기기 입력 후보 (빌드는 check-target으로 확인)\n  %s\n",bindings.data);
}
static int om_entry_contract(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    atexit(cleanup);
    int listed=take_input_list(&argc,argv);
    if(argc<4) om_fail("E_ARGUMENT",OM_ENTRY_USAGE);
    ExpectedInputs expected={0};
    const char *path=utf8(argv[2]),*lock=NULL,*name=NULL,*id=NULL;
    int json=0,count=0,packed=0;
    char **libs=om_alloc((size_t)argc*sizeof(*libs));
    for(int i=3;i<argc;++i) {
        const wchar_t *arg=argv[i];
        if(wcsncmp(arg,L"--",2)) {
            if(!*arg||name||id) om_fail("E_ARGUMENT",OM_ENTRY_USAGE);
            name=utf8(arg);
            continue;
        }
        if(!wcscmp(arg,L"--json")&&!json) { json=1; continue; }
        if(++i>=argc||!*argv[i]||!wcsncmp(argv[i],L"--",2)) om_fail("E_ARGUMENT",OM_ENTRY_USAGE);
        if(app_snapshot_option(arg,argv[i],argc,&expected)) continue;
        char *value=utf8(argv[i]);
        if(!wcscmp(arg,L"--id")&&!name&&!id) id=value;
        else if(!wcscmp(arg,L"--lock")&&!lock) lock=value;
        else if(!wcscmp(arg,L"--library")) libs[count++]=value;
        else om_fail("E_ARGUMENT",OM_ENTRY_USAGE);
    }
    if(!name&&!id) om_fail("E_ARGUMENT",OM_ENTRY_USAGE);
    if(listed) read_input_list(&path,&lock,&count,&libs);
    check_input_shape(expected,lock);
    check_input_libraries(expected,lock,count);
    open_standalone_checker(NULL,NULL);
    tool_document_location(path);
    AppManifest app={.list_files=1};
    if(listed||lock||app_source_count)
        (void)build_source(path,&packed,lock,count,libs,expected,listed?&app:NULL);
    else {
        size_t bytes;
        char *data=read_file_bytes(path,ONS_LIMIT,&bytes);
        if(obc_input(path,data,bytes)) load_obc(data,bytes);
        else (void)check_text_document(source_text(data,bytes),&packed);
    }
    tool_document_location(path);
    int index=id?entry_by_id(id):entry_by_name(name,1);
    entry_report(functions+index,packed,json,listed?&app:NULL);
    return 0;
}
