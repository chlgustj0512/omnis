/* The host owns file selection, location checks and final publication. The
   generator returns only relocatable expression and control-flow commands. */
#include "generator_vm.h"

typedef struct {
    Node *node;
    PlanCommand *expr,*flow,*last_expr,*last_flow;
} GeneratedSite;

static void take_command(void *context,const char *op,const int *indices,int count,const char *word) {
    GeneratedSite *site=context;
    PlanCommand *cmd=plan_command(op,indices,count,word);
    PlanCommand **last=word?&site->last_expr:&site->last_flow;
    if(*last) (*last)->next=cmd;
    else if(word) site->expr=cmd;
    else site->flow=cmd;
    *last=cmd;
}
static void keep_expression(void *context,const char *op,const int *route,int count,const char *word) {
    OmScan *scan=context;
    if(!scan->prepared) scan->prepared=om_alloc(sizeof(GeneratedSite));
    require_plan(word!=NULL);
    take_command(scan->prepared,op,route,count,word);
}
static void take_flow(void *context,const char *op,const int *indices,int count,const char *word) {
    require_plan(word==NULL);
    take_command(context,op,indices,count,NULL);
}
static void generation_error(void *context,const char *code,int line) {
    Node *n=((GeneratedSite*)context)->node;
    location(n);
    if(line>INT_MAX-n->line+1) om_fail("E_GENERATOR_PROFILE","생성기가 반환한 줄 번호가 범위를 넘습니다.");
    task_run->site.line+=line-1;
    om_fail(code,"옴니스 문장 생성기가 이 위치를 거절했습니다.");
}

typedef struct PlanCache PlanCache;
struct PlanCache {
    const char *text,*form;
    size_t bytes;
    int *shape,count;
    PlanCommand *expr,*flow;
    PlanCache *next;
};
static PlanCache *plans[MAX_NODES];
static int *statement_shape(Node *n,int *count) {
    *count=0;
    if(n->kind==K_IF) {
        for(Node *b=n->child;b;b=b->next) ++*count;
        int *shape=om_alloc((size_t)*count*sizeof(int)); int i=0;
        for(Node *b=n->child;b;b=b->next) shape[i++]=arm_index(b);
        return shape;
    }
    if(n->kind==K_MATCH) {
        FlowTree tree=checked_cases(n);
        int *shape=om_alloc((size_t)tree.count*sizeof(int));
        for(int i=0;i<tree.count;++i) shape[i]=tree.cases[i+1].right;
        *count=tree.count;
        return shape;
    }
    return NULL;
}
static int generate_site(Node *n,const char *source) {
    const char *form=flow_form(n),*text=NULL;
    size_t bytes=0;
    if(n->expr) {
        const char *unit=n->unit?active_lock->libs[n->unit].source:source;
        size_t begin=n->fields.t[0].start;
        text=unit+begin; bytes=n->source_end-begin;
    }
    if(!form) form="";
    int count;
    int *shape=statement_shape(n,&count);
    size_t shape_bytes=(size_t)count*sizeof(int);
    unsigned h=plan_hash(plan_hash(plan_hash(2166136261u,form,strlen(form)),text,bytes),shape,shape_bytes);
    PlanCache **bucket=&plans[h%MAX_NODES];
    int index=n->document_index;
    for(PlanCache *p=*bucket;p;p=p->next) {
        if(p->bytes!=bytes || !!text!=!!p->text || p->count!=count || !equal(p->form,form)) continue;
        if((bytes && memcmp(text,p->text,bytes)) || (count && memcmp(shape,p->shape,shape_bytes))) continue;
        OM_PLAN_AT(programs,index)=p->expr; OM_PLAN_AT(flow_programs,index)=p->flow;
        return 0;
    }
    GeneratedSite s={.node=n};
    location(n);
    if(text && n->scan) {
        require_plan(bytes==(size_t)n->scan->bytes);
        if(n->scan->prepared) {
            ++prepared_sites;
            s.expr=((GeneratedSite *)n->scan->prepared)->expr;
            if(*form) om_generate_statement(NULL,0,form,shape,count,take_flow,generation_error,&s);
        } else {
            ++word_restores;
            om_generate_checked(n->scan,form,shape,count,take_command,generation_error,&s);
        }
    } else om_generate_statement(text,bytes,form,shape,count,take_command,generation_error,&s);
    require_plan((s.expr!=NULL)==(n->expr!=NULL) && (s.flow!=NULL)==(*form!=0));
    PlanCache *p=om_alloc(sizeof(*p));
    *p=(PlanCache){text,form,bytes,shape,count,s.expr,s.flow,*bucket}; *bucket=p;
    OM_PLAN_AT(programs,index)=s.expr; OM_PLAN_AT(flow_programs,index)=s.flow;
    return 1;
}

#ifdef OMNIS_PORTABLE
/* NULL identifies a bundled program. A user-supplied path always means a file. */
static const char *sibling_image(const wchar_t *name) { (void)name; return NULL; }
#else
static const char *sibling_image(const wchar_t *name) {
    wchar_t path[32768];
    DWORD used=GetModuleFileNameW(NULL,path,32768);
    wchar_t *slash=used&&used<32768?wcsrchr(path,L'\\'):NULL;
    if(!slash || (size_t)(slash+1-path)+wcslen(name)>=32768)
        om_fail("E_GENERATOR_PROFILE","빌드 도구와 같은 폴더의 생성기를 찾을 수 없습니다.");
    wcscpy(slash+1,name);
    return utf8(path);
}
#endif
static void open_standalone_checker(const char *checker,const char *generator) {
    width_contracts=operator_contracts=context_contracts=call_contracts=1;
    use_source_reader=om_source_open(checker?checker:sibling_image(L"contracts.obc"),checker!=NULL);
    readback_custom=checker!=NULL;
    custom_generator=generator!=NULL;
    om_generator_open(generator?generator:sibling_image(L"generator.obc"));
    if(!generator && !om_types_available())
        om_fail("E_GENERATOR_PROFILE","기본 생성기에 선언 자료형 판독기가 없습니다.");
    if(!generator && !om_annotations_available())
        om_fail("E_GENERATOR_PROFILE","기본 생성기에 계산식 자료형 판독기가 없습니다.");
}
#include "locate.inc"
#include "input_records.inc"
#include "impact.inc"
#include "verify_read.inc"
#include "argument_edits.inc"
#include "argument_history.inc"
static int standalone_operators(const char *input) {
    atexit(cleanup);
    tool_document_location(input);
    open_standalone_checker(NULL,NULL);
    int packed=0;
    char *source=load_checked(input,&packed);
    return print_checked_view(packed,NULL,source,"operators",print_operator);
}

/* The same incoming edges as impact, grouped by their immediate owning
   declaration. Never follow a second edge or turn a row number into an ID. */
static int standalone_referrers(int argc,wchar_t **argv) {
    atexit(cleanup);
    const char *input=utf8(argv[2]);
    tool_document_location(input);
    open_standalone_checker(NULL,NULL);
    int packed=0;
    (void)load_checked(input,&packed);
    if(!packed || !equal(loaded_revision,utf8(argv[3])))
        om_fail("E_REVISION","조회한 정규 패키지의 판본을 지정하세요.");
    UserEdge **incoming=incoming_references();
    Selection requested=empty_selection(),owners=empty_selection();
    Buffer out={0}; append(&out,"{\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"targets\":[");
    for(int i=4;i<argc;++i) {
        const char *id=utf8(argv[i]);
        Node *target=selected_declaration(id);
        if(!target || !target->id || !equal(target->id,id) || requested.seen[target->document_index])
            om_fail("E_ID","이 판본의 중복되지 않는 고정 ID를 지정하세요.");
        select_node(&requested,target);
        for(UserEdge *e=incoming[target->document_index];e;e=e->next)
            select_declaration(&owners,e->user);
        if(i>4) append(&out,",");
        append(&out,"{\"id\":"); json_string(&out,id); append(&out,",\"referrers\":[");
        for(size_t j=0;j<owners.count;++j) {
            if(j) append(&out,",");
            write_location(&out,owners.nodes[j],0);
            owners.seen[owners.nodes[j]->document_index]=0;
        }
        owners.count=0;
        append(&out,"]}");
    }
    append(&out,"]}");
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","참조 조회 결과를 쓸 수 없습니다.");
    return 0;
}
static int generate_program(const char *source,int *sites) {
    int generated=0,part=0;
    for(int k=0;k<node_count;++k) {
        Node *n=nodes[k];
        if(!n->expr && !flow_form(n)) continue;
        if(app_source_count && !n->unit) {
            while(part+1<app_source_count && k>=app_sources[part+1].first) ++part;
            require_plan(n->filename==app_sources[part].path);
            source=app_sources[part].text;
        }
        ++*sites; generated+=generate_site(n,source);
    }
    return generated;
}
#ifdef OMNIS_PORTABLE
#include "bootstrap/portable/layout_view.inc"
#endif
/* Use exactly the same source, library and revision checks for a preview,
   a persistent image and a one-shot execution. */
static int recheck_libraries;
#include "front/app_inputs.inc"
static char *load_build_source(const char *path,int *packed,const char *lock_path,int count,char **libs,
                          ExpectedInputs expected,AppManifest *report) {
    tool_document_location(path);
    if(!lock_path) {
        if(count) om_fail("E_ARGUMENT","의존 패키지는 잠금 파일과 함께 지정하세요.");
        if(app_source_count) {
            char *source=read_build_inputs(path,expected,NULL,report);
            parse_document(source);
            parse_additional_sources(source,path);
            check_document();
            return source;
        }
        char *source=load_checked(path,packed);
        if(report&&report->list_files) {
            /* A single unlocked source has no composite review key.
               Report the digest of the exact text parsed above. */
            if(*packed) om_fail("E_INPUT_LIST","원문에는 .omni 원문 파일을 지정하세요.");
            append_app_file(&report->files,obc_basename(path),revision_hash(source,strlen(source)),0);
        }
        return source;
    }
    /* Compare the validated lock used by the linker, never a second read
       of its path. The library loader still verifies every ID and revision. */
    ImportLock *lock=read_lock(lock_path);
    const char *lock_hash=NULL;
    if(expected.lock||target_view.rv64==5||report)
        lock_hash=revision_hash(lock->text,strlen(lock->text));
    if(target_view.rv64==5) target_view.fault.lock=lock_hash;
    if(expected.lock&&!equal(expected.lock,lock_hash))
        om_fail("E_INPUT_LOCK","검토한 후보와 잠금 정보가 다릅니다. 패키지 판본과 별명을 확인하세요.");
    if(!recheck_libraries && !readback_custom && !custom_generator && !edit_words &&
       prepare_commands && !explain_results && !atexit(drop_idle_units)) collecting_units=1;
    else readback_begin();
    read_libraries(lock,count,libs);
    collecting_units=0;
    for(CheckedUnit *u=idle_units;u;u=u->next) {
        for(int i=1;i<=lock->units;i++) if(lock->libs[i].source==u->body) {
            u->index=i; break;
        }
        unit_require(u->index>0);
    }
    readback_link();
    tool_document_location(path);
    char *source=read_build_inputs(path,expected,lock_hash,report);
    check_link(lock,source,path);
    unit_require(!idle_units);
    readback_drop();
    return source;
}
static char *build_source(const char *path,int *packed,const char *lock_path,int count,char **libs,
                          ExpectedInputs expected,AppManifest *report) {
    app_read_root=input_folder;
    char *source=load_build_source(path,packed,lock_path,count,libs,expected,report);
    app_read_root=NULL;
    return source;
}
static char *standalone_source(const char *path,int *packed,const char *lock_path,int count,char **libs) {
    return build_source(path,packed,lock_path,count,libs,(ExpectedInputs){0},NULL);
}
#include "region.inc"
#include "front/app_view.inc"
#include "front/linked_value.inc"
#include "target_report.inc"
#include "targets/virt/build.inc"
static int om_linked_value(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    atexit(cleanup);
    if(argc<7) om_fail("E_ARGUMENT",OM_LINKED_VALUE_USAGE);
    const char *path=utf8(argv[2]);
    LinkedQuery query={utf8(argv[3]),utf8(argv[4])};
    char **libs=om_alloc((size_t)(argc-6)*sizeof(*libs));
    for(int i=6;i<argc;++i) libs[i-6]=utf8(argv[i]);
    open_standalone_checker(NULL,NULL);
    value_span_source=path;
    int packed=0;
    char *source=standalone_source(path,&packed,utf8(argv[5]),argc-6,libs);
    value_span_source=NULL;
    Buffer out={0};
    linked_value_info(&out,linked_snapshot(path,source),query);
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","연결한 값 정보를 출력할 수 없습니다.");
    return 0;
}

static int rv_exact_option(const wchar_t *arg) {
    if(!wcscmp(arg,L"--exact")) return 1;
    if(!wcscmp(arg,L"--exact-small")) return 2;
    if(!wcscmp(arg,L"--exact-opt")) return 3;
    return 0;
}
static void load_board_obc(ObcInput input,const char **digest) {
    load_obc(input.data,input.bytes);
    tool_document_location(input.path);
    /* A legacy charge also reaches result display on the VM. */
    if(task_run->budget.origin==EXEC_PRECHARGED_OBC)
        om_fail("E_RV_BUDGET","기존 계산 비용이 포함된 실행 파일은 일반 실행기를 사용하세요.");
    if(digest) *digest=revision_hash(input.data,input.bytes);
}
static int standalone_build(int argc,wchar_t **argv) {
    int uart_block=0; VirtTasks virt_tasks={0};
    int region_count=0; char **regions=NULL;
    int explain=!wcscmp(argv[1],L"explain-rv64"),profile=!wcscmp(argv[1],L"profile-rv64");
    int map=explain||!wcscmp(argv[1],L"map-rv64"),verify=profile||!wcscmp(argv[1],L"verify-rv64");
    RvExplanation page={0};
    int source_arg=verify?3:2;
    if(explain && !(source_arg=rv_page_args(argc,argv,&page)))
        om_fail("E_RV_PAGE","explain-rv64 [--page 페이지] 원본 [함수]를 확인하세요.");
    if(profile && (argc<4 || !*argv[2] || !*argv[3] || !wcsncmp(argv[2],L"--",2) || !wcsncmp(argv[3],L"--",2)))
        om_fail("E_ARGUMENT","profile-rv64 파일 원본 [함수]를 지정하세요.");
    int preview=0,from_obc=0;
#ifdef OMNIS_PORTABLE
    preview=!wcscmp(argv[1],L"layout");
    const char *why=NULL;int summary=0,callers=0,operands=0;
    FindView selection={0},*find=NULL;
#endif
    int inspect=target_view.active;
    int listed=(inspect||!wcscmp(argv[1],L"build"))&&take_input_list(&argc,argv);
    int first=map?source_arg+1:(preview||inspect)?3:4;
    if(argc<first||(listed&&!inspect&&(!*argv[3]||!wcsncmp(argv[3],L"--",2))))
        om_fail("E_ARGUMENT","빌드 또는 기계어 검증에 필요한 파일을 지정하세요.");
    atexit(cleanup);
    const char *source_path=utf8(argv[source_arg]),*output=(map||preview||inspect)?NULL:utf8(argv[verify?2:3]);
    const char *entry="",*lock_path=NULL,*generator=NULL,*checker=NULL;
    ExpectedInputs expected={0};
    /* Page selection belongs to the report, not the source option list. */
    int page_args=explain?source_arg-2:0;
    char **libs=om_alloc((size_t)(argc-page_args)*sizeof(*libs));
    int circuit=0,rv64=map||verify,lib_count=0,stats=0,flow=0;
    const char *task_entry=NULL;
    int json_seen=0,edit_view=0,input_sites=0;
    LinkedQuery *queries=NULL;
    int query_count=0;
    if(rv64&&first<argc&&wcsncmp(argv[first],L"--",2)) entry=utf8(argv[first++]);
    for(int i=first;i<argc;++i) {
        const wchar_t *arg=argv[i];
        if(!wcscmp(arg,L"--linked-value")&&!wcscmp(argv[1],L"build")) {
            if(argc-i<3 || !*argv[i+1] || !*argv[i+2] || !wcsncmp(argv[i+1],L"--",2) || !wcsncmp(argv[i+2],L"--",2))
                om_fail("E_ARGUMENT","--linked-value에는 함수와 조회할 값이 필요합니다.");
            if(!queries) queries=om_alloc((size_t)(argc/3)*sizeof(*queries));
            queries[query_count++]=(LinkedQuery){utf8(argv[i+1]),utf8(argv[i+2])};
            i+=2;
            continue;
        }
        if(inspect&&!wcscmp(arg,L"--json")&&!json_seen) { json_seen=1; continue; }
        if(inspect&&!wcscmp(arg,L"--edit-view")&&!edit_view) { edit_view=1; continue; }
        if(inspect&&!wcscmp(arg,L"--input-sites")&&!input_sites) { input_sites=1; continue; }
        if(inspect&&!wcscmp(arg,L"--fault")) {
            if(target_view.fault.expected||argc-i<3)
                om_fail("E_ARGUMENT","--fault에는 빌드의 faultKey와 기기 오류 한 줄이 필요합니다.");
            target_fault_request(utf8(argv[i+1]),utf8(argv[i+2]));
            i+=2; continue;
        }
#ifdef OMNIS_PORTABLE
        if(preview) {
            int many=!wcscmp(arg,L"--find-many"),search=many||!wcscmp(arg,L"--find");
            int signatures=!wcscmp(arg,L"--signatures");
            if(!why&&!summary&&(signatures||search||!wcscmp(arg,L"--index"))) {
                if(argc-i<2) om_fail("E_ARGUMENT","조회할 함수의 고정 번호를 지정하세요.");
                why=validate_id(utf8(argv[++i]));operands=1;find=&selection;
                find->signatures=signatures;
                if(search) {
                    int used=find_options(find,argc-i-1,argv+i+1,many);
                    i+=used;
                }
                continue;
            }
            if(!why&&!summary&&!wcscmp(arg,L"--summary")) { summary=1;continue; }
            if(!why&&!summary&&i+1<argc&&(!wcscmp(arg,L"--why")||!wcscmp(arg,L"--callers")||!wcscmp(arg,L"--operands"))) {
                callers=!wcscmp(arg,L"--callers");
                operands=!wcscmp(arg,L"--operands");
                why=validate_id(utf8(argv[++i]));continue;
            }
            if(wcscmp(arg,L"--lock")&&wcscmp(arg,L"--library"))
                om_fail("E_ARGUMENT","layout은 --summary, --why 함수ID, --callers 함수ID, --operands 함수ID, --index, --signatures, --find 또는 --find-many 중 하나와 의존 파일 옵션만 받습니다.");
        }
#endif
        if(!from_obc&&!wcscmp(arg,L"--from-obc")) { from_obc=1; continue; }
        if(!recheck_libraries && !wcscmp(arg,L"--recheck-libraries")) { recheck_libraries=1; continue; }
        if(!flow&&!wcscmp(arg,L"--review-tasks")) { flow=1; continue; }
        if(!flow&&!wcscmp(arg,L"--reject-dropped")) { flow=2; continue; }
        if(!map&&!verify&&!wcscmp(arg,L"--explain-results") && !explain_results) { explain_results=1; continue; }
        if(!map&&!wcscmp(arg,L"--stats") && !stats) { stats=1; continue; }
        if(rv64==1) {
            int exact=rv_exact_option(arg);
            if(exact) { rv64+=exact; continue; }
        }
        if(rv64==5 && !wcscmp(arg,L"--trace-switches") && !virt_tasks.trace) { virt_tasks.trace=1; continue; }
        if(!wcscmp(arg,L"--rv64-virt") && (inspect||!wcscmp(argv[1],L"build")) && !circuit && !rv64) {
            rv64=5;
            if(i+1<argc && wcsncmp(argv[i+1],L"--",2)) entry=utf8(argv[++i]);
            continue;
        }
        if(!wcscmp(arg,L"--rv64") && !circuit && !rv64) {
            rv64=1;
            if(i+1<argc && wcsncmp(argv[i+1],L"--",2)) entry=utf8(argv[++i]);
            continue;
        }
        if(i+1>=argc || !wcsncmp(argv[i+1],L"--",2))
            om_fail("E_ARGUMENT","빌드 옵션에 값을 지정하세요.");
        ++i;
        if((inspect||!wcscmp(argv[1],L"build")) && app_snapshot_option(arg,argv[i],argc,&expected)) continue;
        char *v=utf8(argv[i]);
        if(!wcscmp(arg,L"--circuit") && !circuit && !rv64) {circuit=1; entry=v;}
        else if(!wcscmp(arg,L"--lock") && !lock_path) lock_path=v;
        else if(!wcscmp(arg,L"--library")) libs[lib_count++]=v;
        else if(!wcscmp(arg,L"--uart-block") && !uart_block && rv64==5) uart_block=virt_block_size(v);
        else if(rv64==5 && !wcscmp(arg,L"--task")) vt_option(&virt_tasks,v);
        else if(rv64==5 && !wcscmp(arg,L"--file-in")) vt_file(&virt_tasks,v,0);
        else if(rv64==5 && !wcscmp(arg,L"--disk-in")) vt_file(&virt_tasks,v,1);
        else if(rv64==5 && !wcscmp(arg,L"--uart-in")) vt_port(&virt_tasks,v,1,0);
        else if(rv64==5 && !wcscmp(arg,L"--uart-out")) vt_port(&virt_tasks,v,0,1);
        else if(rv64==5 && !wcscmp(arg,L"--uart-io")) vt_port(&virt_tasks,v,1,1);
        else if(rv64==5 && !wcscmp(arg,L"--list-reserve") && !virt_tasks.list_reserve) virt_tasks.list_reserve=vt_list_reserve(v);
        else if(rv64==5 && !wcscmp(arg,L"--slice-us") && !virt_tasks.slice_us) virt_tasks.slice_us=vt_slice(v);
        else if(!wcscmp(arg,L"--task-entry") && !task_entry) task_entry=v;
        else if(!wcscmp(arg,L"--require-region") && *v && (inspect||!wcscmp(argv[1],L"build"))) {
            if(!regions) regions=om_alloc((size_t)argc*sizeof(*regions));
            regions[region_count++]=v;
        }
#ifdef OMNIS_PORTABLE
        else if(!wcscmp(arg,L"--using") && *v && !generator && !checker) {
            generator=join_text(v,"\\","generator.obc");
            checker=join_text(v,"\\","contracts.obc");
        }
#endif
        else if(!wcscmp(arg,L"--generator") && !generator) generator=v;
        else if(!wcscmp(arg,L"--checker") && !checker) checker=v;
        else om_fail("E_ARGUMENT","빌드 옵션의 종류와 중복을 확인하세요.");
    }
    if(from_obc&&(rv64<1||rv64>4||listed||app_source_count||expected.source||expected.lock||
                  lock_path||lib_count||recheck_libraries||generator||checker||explain_results))
        om_fail("E_ARGUMENT","--from-obc는 원문·연결 옵션 없이 저장한 실행 파일 하나와 --rv64 대상에 사용하세요.");
    if(listed) read_input_list(&source_path,&lock_path,&lib_count,&libs);
    if(app_source_count && (circuit||rv64))
        om_fail("E_ARGUMENT","--source는 .obc 대상에서만 지원합니다.");
    if(edit_view&&(!json_seen||circuit||rv64))
        om_fail("E_ARGUMENT","--edit-view에는 앱 원문과 .obc 대상, --json이 필요합니다.");
    if(input_sites&&!edit_view) om_fail("E_ARGUMENT","--input-sites에는 --edit-view가 필요합니다.");
    check_input_shape(expected,lock_path);
    if(queries && (app_source_count || !lock_path || !lib_count || circuit || rv64))
        om_fail("E_ARGUMENT","--linked-value는 잠금과 패키지를 지정한 단일 앱의 .obc 빌드에 사용하세요.");
    target_view.rv64=rv64;
    if(inspect) {
        if(target_view.fault.expected&&rv64!=5)
            om_fail("E_ARGUMENT","--fault는 --rv64-virt 대상에서만 쓸 수 있습니다.");
        target_view.circuit=circuit;
        target_view.target=build_target_name(circuit,rv64);
    }
    if(region_count && (circuit||rv64)) om_fail("E_ARGUMENT","--require-region은 .obc 빌드에만 쓸 수 있습니다.");
    if((flow&&(circuit||rv64))||(task_entry&&!flow))
        om_fail("E_ARGUMENT","작업표 경로 검사는 .obc 빌드에서 --review-tasks 또는 --reject-dropped와 함께 사용하세요.");
    check_input_libraries(expected,lock_path,lib_count);
    if(inspect) target_view.phase="source";
    open_standalone_checker(checker,generator);
    int packed=0,sites=0,generated=0;
    char *source=NULL;
    if(from_obc) {
        /* The decoder owns its strings, origins and literals. */
        Allocation *base=allocations; size_t before=allocated;
        ObcInput input=read_obc_input(source_path);
        Allocation *end=allocations; size_t after=allocated;
        load_board_obc(input,NULL);
        discard_between(base,before,end,after);
    } else {
        /* A user-supplied generator may impose extra checks in its statement
           entry. Always invoke that entry for every expression in that mode. */
        prepare_commands=custom_generator?NULL:keep_expression;
        if(edit_view) track_edit_fields=1;
        if(queries) value_span_source=source_path;
        checked_app.list_files=target_view.json;
        source=build_source(source_path,&packed,lock_path,lib_count,libs,expected,
                                  inspect&&(app_source_count||edit_view)?&checked_app:NULL);
        value_span_source=NULL;
        if(edit_view) {
            track_edit_fields=0;
            checked_edit_view=application_view(input_sites);
        }
        if(rv64==5)
            target_view.fault.source=packed?loaded_revision:revision_hash(source,strlen(source));
        generated=generate_program(source,&sites);
    }
    /* Use the same checker, generator, linked modules and entry as build.
       These read-only commands never publish an intermediate executable. */
#ifdef OMNIS_PORTABLE
    if(preview) return layout_preview(source_path,source,packed,summary,why,callers,operands,find);
#endif
    if(map||verify) {
        RvEmit machine=rv_emit_target(find_entry(*entry?entry:NULL),0,rv64-1,NULL,explain?&page:NULL);
        if(map) {
            if(explain) rv_details(&machine);
            rv_map(&machine);
            if(explain) puts("}");
            return 0;
        }
        return rv_run_checked(output,profile?RV_PRINT_PROFILE:stats,source_path,NULL,&machine,rv64-1);
    }
    if(inspect) target_view.phase="target";
    if(rv64==5) return virt_build(output,*entry?entry:NULL,uart_block,stats,sites,generated,&virt_tasks);
    Net *net=NULL;
    Buffer image=build_output(source_path,output,circuit,rv64,entry,&net);
    if(inspect&&!rv64&&!circuit) target_bytecode();
    Buffer review={0};
    if(flow) review=ticket_review(task_entry,revision_hash(image.data,image.length),flow==2);
    Buffer region_report={0};
    if(region_count) region_report=om_region_build(image,source_path,region_count,regions);
    if(inspect) return target_ready(image.length,revision_hash(image.data,image.length));
    /* Resolve all sites on this checked tree before publishing anything. */
    Buffer linked={0};
    if(queries) linked=linked_build_info(source_path,source,image,queries,query_count);
    publish_bytes(output,image.data,(DWORD)image.length,0,0);

    printf("{\"sites\":%d,\"generated\":%d,\"reused\":%d,\"target\":\"%s\",\"bytes\":%zu",
           sites,generated,sites-generated,build_target_name(circuit,rv64),image.length);
    if(flow) printf(",\"taskFlow\":%s",review.data);
    if(region_count) printf(",\"region\":%s",region_report.data);
    if(queries) printf(",\"linkedValues\":%s",linked.data);
#ifdef OMNIS_PORTABLE
    if(stats&&!circuit&&!rv64) printf(",\"checkPasses\":%llu,\"statementChecks\":%llu,\"functionChecks\":%llu",
        checked_documents,checked_statements,checked_functions);
    if(stats&&!circuit&&!rv64) printf(",\"bodyChecks\":%llu,\"reusedBodies\":%u,\"reusedUnits\":%u,"
        "\"discardedUnits\":%u,\"unitPeakBytes\":%zu",body_checks,reused_bodies,adopted_units,dropped_units,idle_peak);
    if(stats&&!circuit&&!rv64) printf(",\"reusedRows\":%u",reused_rows);
    if(stats&&!circuit&&!rv64) printf(",\"writer\":\"%s\",\"writerBatches\":%u,\"writerCells\":%u,"
        "\"writerBytes\":%u,\"literalBytes\":%u,\"writerTags\":%u,\"writerBits\":%u",
        wire_stats.bytes?"omnis":"legacy",wire_stats.batches,wire_stats.cells,wire_stats.bytes,
        wire_stats.raw,wire_stats.tags,wire_stats.bits);
    if(stats&&!circuit&&!rv64) printf(",\"layout\":\"%s\",\"entryRoots\":%d,\"keptFunctions\":%d,"
        "\"omittedFunctions\":%d,\"keptLocations\":%d,\"omittedLocations\":%d,\"movedLocations\":%d,"
        "\"callReferences\":%d,\"movedCalls\":%d,\"declarationRows\":%d,\"declarationBatches\":%d,"
        "\"declarationBytes\":%d,\"declarationCells\":%d",layout_stats.rows?"omnis":"legacy",layout_stats.roots,
        layout_stats.functions,layout_stats.omitted,layout_stats.sites,layout_stats.dropped,
        layout_stats.moved,layout_stats.references,layout_stats.changed,layout_stats.rows,
        layout_stats.batches,layout_stats.bytes,layout_stats.cells);
    if(stats&&!circuit&&!rv64) printf(",\"instructions\":\"%s\",\"instructionKinds\":%d,\"instructionRows\":%d,"
        "\"instructionBytes\":%d,\"callBatches\":%d,\"callEdges\":%d,\"newTargets\":%d",
        layout_stats.plans?"omnis":"legacy",layout_stats.plans,layout_stats.body_rows,
        layout_stats.body_bytes,layout_stats.edge_batches,layout_stats.edges,layout_stats.found);
    if(stats&&!circuit&&!rv64) printf(",\"operands\":\"%s\",\"primitiveKinds\":%d,\"literalPlans\":%d,"
        "\"literalRows\":%d,\"unaryRows\":%d,\"binaryRows\":%d",
        operand_stats.plans?"omnis":"legacy",operand_stats.plans,operand_stats.plans?OM_VALUE_PLANS:0,
        operand_stats.literals,operand_stats.unary,operand_stats.binary);
    if(stats) printf(",\"directRows\":%u",om_direct_rows());
    if(stats && lock_path)
        printf(",\"linkedScanReuses\":%u,\"linkedScanDiscards\":%u,\"linkedScanPeakBytes\":%zu",
               readback_hits,readback_freed,readback_peak);
    if(stats&&!circuit&&!rv64) printf(",\"typeReader\":\"%s\",\"typeWords\":%d,\"typeChunks\":%d,\"typeBytes\":%d",
        type_trace.words?"omnis":"legacy",type_trace.words,type_trace.chunks,type_trace.length);
    if(stats&&!circuit&&!rv64) printf(",\"functionReader\":\"%s\",\"functionWords\":%d,\"functionChunks\":%d,\"functionBytes\":%d",
        header_trace.words?"omnis":"legacy",header_trace.words,header_trace.chunks,header_trace.length);
    if(stats&&!circuit&&!rv64) printf(",\"bodyReader\":\"%s\",\"bodyFacts\":%d",
        om_body_ready()?"omnis":"legacy",body_evidence.count);
    if(stats&&!circuit&&!rv64) printf(",\"profileReader\":\"%s\"",om_profile_ready()?"omnis":"legacy");
#endif
    if(stats) printf(",\"wordReads\":%u,\"wordReuses\":%u,\"wordRestores\":%u",word_reads,word_reuses,word_restores);
    if(stats) printf(",\"typePlans\":%u,\"typeParts\":%u,\"recordTypeUses\":%u",type_plans,type_parts,type_bindings);
    if(stats) printf(",\"annotationPlans\":%u,\"annotationParts\":%u,\"annotationRecordUses\":%u",
                     annotation_plans,annotation_parts,annotation_bindings);
    if(stats) printf(",\"preparedSites\":%u",prepared_sites);
    if(stats) printf(",\"nameReads\":%u,\"nameWrites\":%u,\"nameCandidates\":%u,\"nameOverlaps\":%u",
                     name_reads,name_writes,name_candidates,name_overlaps);
    if(stats) printf(",\"rootFunctions\":%u,\"rootRecords\":%u,\"rootCandidates\":%u,\"rootOverlaps\":%u,\"rootPins\":%u",
                     root_functions,root_records,root_candidates,root_overlaps,root_pins);
    if(stats) printf(",\"memberInputs\":%u,\"memberFields\":%u,\"memberCandidates\":%u,\"memberPins\":%u,\"memberOverlaps\":%u,\"memberUnnamed\":%u",
                     member_inputs,member_fields,member_candidates,member_pins,member_overlaps,member_unnamed);
    if(stats) printf(",\"arityChecks\":%u,\"fillChecks\":%u,\"fillPlans\":%u,\"fillReuses\":%u,\"requiredVisits\":%u",
                     arity_checks,fill_checks,fill_builds,fill_reuses,fill_required);
    if(stats) printf(",\"pathStatements\":%u,\"pathConditions\":%u,\"pathLoops\":%u,\"pathCalls\":%u,\"pathReuses\":%u",
                     path_statements,path_conditions,path_loops,path_calls,path_reuses);
    if(stats) printf(",\"caseSteps\":%u,\"caseCalls\":%u,\"caseReuses\":%u,\"caseMatches\":%u,"
                     "\"coverageCalls\":%u,\"coverageReuses\":%u,\"coverageCells\":%u",
                     case_steps,case_calls,case_reuses,case_matches,coverage_calls,coverage_reuses,coverage_cells);
    if(stats) printf(",\"resultChanges\":%u,\"resultMerges\":%u,\"resultBoundaries\":%u,"
                     "\"resultWords\":%u,\"resultCalls\":%u,\"resultReuses\":%u",
                     result_changes,result_merges,result_boundaries,result_words,result_calls,result_reuses);
    if(stats) printf(",\"collectionPlans\":%u,\"collectionResults\":%u,\"collectionCalls\":%u,\"collectionReuses\":%u",
                     collection_plans,collection_results,collection_calls,collection_reuses);
    if(stats) printf(",\"recordWords\":%u,\"recordCalls\":%u,\"recordReuses\":%u",
                     split_words,split_calls,split_reuses);
    if(stats) printf(",\"stageSteps\":%u,\"stageCalls\":%u,\"stageReuses\":%u",
                     stage_steps,stage_calls,stage_reuses);
    puts("}");
    return 0;
}

/* The CLI runs exactly one review per process. Preserve the same diagnostic,
   source location, and status as the build. Never invent an output pathname. */
static int target_check_command(int argc,wchar_t **argv) {
    static ReviewFailure failure={.keep_contract=1};
    target_view.active=1;
    target_view.phase="arguments";
    for(int j=3;j<argc;j++) if(!wcscmp(argv[j],L"--json")) target_view.json=1;
    if(setjmp(failure.jump)) {
        task_run->failure=NULL;
        return target_refusal(&failure);
    }
    task_run->failure=&failure;
    return standalone_build(argc,argv);
}

#ifdef OMNIS_PORTABLE
/* The integrated driver provides the outer entry. Keep the existing CLI
   available for normal invocations, including all original build options. */
#define wmain om_compiler_cli
#endif
