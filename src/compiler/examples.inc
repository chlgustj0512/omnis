/* Reusable public data examples. Never put a requested edit, output oracle,
   permissions, or a selection of the "correct" site in the manifest. */
#include "scope_rules.h"

static _Noreturn void example_usage(void) {
    om_fail("E_ARGUMENT","pin-examples 원본 판본 새예시파일 --case 함수 [--arg 값] ... | run-examples 원본 판본 예시파일 지문 | compare-examples 원본 판본 사본 판본 예시파일 지문 [--changed-entries 수]");
}
static void example_next_image(void) {
    loaded_obc=portable_core=packed_constructors=core_function_count=0;
    steps=obc_proof_work=0;
    memset(programs,0,sizeof(programs));
    memset(flow_programs,0,sizeof(flow_programs));
    memset(plans,0,sizeof(plans));
    reset_document();active_lock=NULL;prepare_commands=NULL;
}
static void example_cases(Probes *p,int argc,wchar_t **argv,int at) {
    while(at<argc) {
        if(wcscmp(argv[at++],L"--case")||at>=argc||!*argv[at]||!wcsncmp(argv[at],L"--",2)) example_usage();
        const wchar_t *entry=argv[at++];
        probe_parse(p,entry,argc,argv,&at);
        Probe *r=&p->rows[p->count-1];
        if(r->keep||r->want) example_usage();
    }
    if(!p->count) example_usage();
}
static Buffer example_manifest(RevisionSample *s) {
    Buffer data={0};
    append(&data,"{\"cases\":[");
    for(int i=0;i<s->calls.count;i++) {
        Probe *r=s->calls.rows+i;
        if(i) append(&data,",");
        append(&data,"{\"args\":");goal_fields(&data,r->argc,r->args);
        append(&data,",\"entry\":");json_string(&data,r->entry);
        append(&data,",\"id\":");json_string(&data,s->ids[i]);append(&data,"}");
    }
    append(&data,"],\"contractsSha256\":");json_string(&data,project_hash(s->contracts));
    append(&data,",\"format\":\"omnis-examples/1\",\"packageId\":");json_string(&data,s->package);
    append(&data,"}");
    return data;
}
static char *example_read(Probes *p,const char *path,const char *expected) {
    tool_document_location(path);
    size_t size=0;
    char *raw=read_file_bytes(path,1024*1024,&size);
    if(!equal(expected,revision_hash(raw,size))) om_fail("E_EXPECT","검토한 입력 예시의 지문이 다릅니다.");
    const char *cursor=source_text(raw,size);
    if(source_has_bom) bad_package("예시 파일의 UTF-8 표식을 제거하세요.");
    Json *doc=read_json(&cursor,0);
    if(*cursor) bad_package("예시 파일 끝에 추가 내용이 있습니다.");
    require_count(doc,'{',4);
    if(!equal(string_value(property(doc,"format",'"')),"omnis-examples/1"))
        bad_package("지원하지 않는 입력 예시 형식입니다.");
    Json *cases=property(doc,"cases",'[');
    if(!cases->count||cases->count>OM_ITEM_LIMIT) om_fail("E_COUNT","입력 예시를 1~128개 지정하세요.");
    for(Json *row=cases->child;row;row=row->next) {
        require_count(row,'{',3);
        Probe *r=&p->rows[p->count++];
        r->entry=string_value(property(row,"entry",'"'));
        if(!*r->entry||!strncmp(r->entry,"--",2)) example_usage();
        Json *args=property(row,"args",'[');
        if(args->count>MAX_PARAMS) om_fail("E_ENTRY","예시 인자가 너무 많습니다.");
        for(Json *a=args->child;a;a=a->next) {
            const char *v=string_value(a);
            if(!*v) om_fail("E_ENTRY","빈 입력 표기를 확인하세요.");
            r->args[r->argc++]=v;
        }
    }
    return raw;
}
/* The project result and the scope policy use separate verified images.
   IDs and booleans are passed as data. No project code executes in the policy. */
static int example_scope(const char **ids,const int *changes,int n,int expected,int actual) {
    Buffer names={0},flags={0};
    goal_fields(&names,n,ids);
    append(&flags,"[");
    for(int k=0;k<n;k++) {
        if(k) append(&flags,",");
        append(&flags,changes[k]?"true":"false");
    }
    append(&flags,"]");
    example_next_image();
    const char *code=(const char *)om_scope_program;
    if(!equal(revision_hash(code,sizeof(om_scope_program)),OM_SCOPE_DIGEST))
        om_fail("E_COMPONENT","관찰범위 프로그램 지문이 다릅니다.");
    load_obc(code,sizeof(om_scope_program));
    int f=find_callable("관찰범위::확인");
    if(functions[f].params!=3) om_fail("E_INTERNAL","관찰범위의 입력 계약이 다릅니다.");
    Expr *data[3]={entry_data(names.data,functions[f].inputs[0]->declared),
                   entry_data(flags.data,functions[f].inputs[1]->declared),NULL};
    int slots[]={0,1,2};
    Value args[]={{0},{0},span_int((unsigned)expected)};
    (void)prepare_entry(f,1,args,data);
    Value verdict=run_prepared_entry(f,1,args,slots);
    int ok=verdict.tag==V_OK;
    Value inner=unwrap(verdict);
    if(ok!=(actual==expected)||
       (ok?(int)span_number(inner)!=actual:inner.type!=TY_TEXT||!equal(inner.text,"E_CHANGED_COUNT")))
        om_fail("E_INTERNAL","관찰범위 프로그램과 독립 집계의 결과가 다릅니다.");
    return ok;
}
#include "side.inc"
#include "emit_visits.inc"
static int examples_command(int argc,wchar_t **argv) {
    int pin=argc>1&&!wcscmp(argv[1],L"pin-examples");
    int tracing=argc>1&&!wcscmp(argv[1],L"trace-examples");
    int run=tracing||(argc>1&&!wcscmp(argv[1],L"run-examples"));
    int grouped=argc>1&&!wcscmp(argv[1],L"group-examples"); int compare=grouped||(argc>1&&!wcscmp(argv[1],L"compare-examples"));
    if(!pin&&!run&&!compare) {
        if(argc<2||(argc==2&&!wcscmp(argv[1],L"--help"))) {
            puts("omnis pin-examples 원본.ons 판본 새예시파일 --case 함수 [--arg 값 ...] ...");
            puts("omnis trace-examples 원본.ons 판본 예시파일 예시지문");
            puts("omnis run-examples 원본.ons 판본 예시파일 예시지문");
            puts("omnis group-examples 원본.ons 원판본 사본.ons 새판본 예시파일 예시지문 [--changed-entries 수]");
            puts("omnis compare-examples 원본.ons 원판본 사본.ons 새판본 예시파일 예시지문 [--changed-entries 수]");
        }
        return -1;
    }
    SetConsoleOutputCP(CP_UTF8);atexit(cleanup);
    if((pin&&argc<7)||(run&&argc!=6)||(compare&&argc!=8&&argc!=10)) example_usage();
    for(int i=2;i<(pin?5:argc);i++) if(!*argv[i]) example_usage();
    int expected=-1;
    if(compare&&argc==10) {
        if(wcscmp(argv[8],L"--changed-entries")) example_usage();
        const char *n=utf8(argv[9]);
        unsigned count=equal(n,"0")?0:item_position(n);
        if(count>OM_ITEM_LIMIT) om_fail("E_COUNT","변경할 기능 수가 한도를 넘었습니다.");
        expected=(int)count;
    }
    const char *file=utf8(argv[compare?6:4]);
    RevisionSample *a=om_alloc(sizeof(*a)),*b=om_alloc(sizeof(*b));
    const char *manifest=NULL;
    if(pin) example_cases(&a->calls,argc,argv,5);
    else manifest=example_read(&a->calls,file,utf8(argv[compare?7:5]));
    b->calls=a->calls;
    steps=0;
    if(tracing) om_visits=om_alloc(sizeof(*om_visits));
    open_standalone_checker(NULL,NULL);
    sample_revision(a,utf8(argv[2]),utf8(argv[3]),NULL);
    Buffer canonical=example_manifest(a);
    tool_document_location(file);
    if(canonical.length>1024*1024) om_fail("E_RESOURCE","입력 예시 파일이 너무 큽니다.");
    if(!pin&&!equal(manifest,canonical.data))
        om_fail("E_EXAMPLES","예시가 가리키는 패키지, 함수 고정 번호 또는 입출력 계약이 다릅니다.");
    const char *hash=revision_hash(canonical.data,canonical.length);
    if(compare) {
        example_next_image();
        sample_revision(b,utf8(argv[4]),utf8(argv[5]),a);
    }
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-example-results/1\",\"examplesSha256\":");json_string(&out,hash);
    append(&out,",\"packageId\":");json_string(&out,a->package);
    append(&out,",\"revision\":");json_string(&out,a->revision);
    append(&out,",\"imageSha256\":");json_string(&out,a->image);
    append(&out,",\"action\":");json_string(&out,pin?"pinned":run?"run":"compared");
    if(compare) {
        append(&out,",\"afterRevision\":");json_string(&out,b->revision);
        append(&out,",\"afterImageSha256\":");json_string(&out,b->image);
    }
    int flags[OM_ITEM_LIMIT]={0};
    int entries=0,changed=0,calls=0;
    append(&out,",\"results\":[");
    for(int i=0;i<a->calls.count;i++) {
        Probe *x=&a->calls.rows[i],*y=&b->calls.rows[i];
        int seen=0,prior=0;
        for(int j=0;j<i;j++) if(equal(a->ids[i],a->ids[j])) {seen=1;prior|=flags[j];}
        entries+=!seen;
        if(i) append(&out,",");
        append(&out,"{\"entry\":");json_string(&out,x->entry);
        append(&out,",\"id\":");json_string(&out,a->ids[i]);
        append(&out,",\"args\":");goal_fields(&out,x->argc,x->args);
        append(&out,",\"type\":");json_string(&out,x->type);
        append(&out,",\"before\":");json_string(&out,x->before);
        append(&out,",\"beforeState\":");json_string(&out,project_hash(x->state));
        if(compare) {
            if(!equal(x->type,y->type)) om_fail("E_CONTRACT","비교할 함수의 결과 자료형이 바뀌었습니다.");
            flags[i]=!equal(x->state,y->state);
            changed+=flags[i]&&!prior;calls+=flags[i];
            append(&out,",\"after\":");json_string(&out,y->before);
            append(&out,",\"afterState\":");json_string(&out,project_hash(y->state));
            append(&out,",\"changed\":");append(&out,flags[i]?"true":"false");
        }
        append(&out,"}");
    }
    int passed=1;
    append(&out,"]");
    write_flow_index(&out,"entries",entries);
    if(compare) {
        write_flow_index(&out,"changedCases",calls);
        write_flow_index(&out,"changedEntries",changed);
        if(expected>=0) {
            if(expected>entries) om_fail("E_COUNT","요구한 기능 수가 관찰한 기능의 수를 넘었습니다.");
            passed=example_scope(a->ids,flags,a->calls.count,expected,changed);
            write_flow_index(&out,"expectedEntries",expected);
            append(&out,",\"scopeSha256\":");json_string(&out,OM_SCOPE_DIGEST);
            append(&out,",\"scopePassed\":");append(&out,passed?"true":"false");
        }
    }
    if(tracing) om_visit_emit(&out,a->calls.count);
    if(grouped) example_groups(&out,a,flags,entries,changed);
    append(&out,"}");
    if(pin) publish_bytes(file,canonical.data,(DWORD)canonical.length,0,0);
    arg_print(&out);
    return passed?0:3;
}
