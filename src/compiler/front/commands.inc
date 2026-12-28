#include "turns.inc"

/* One command vocabulary for routing, preflight and memory options.
   Rows and streams run together in the standalone image runtime. */
typedef enum { DRIVER_NONE, DRIVER_FILE, DRIVER_FILES, DRIVER_ROWS,
               STREAM_PLAN, STREAM_SAVE, STREAM_VERIFY } DriverKind;
static DriverKind file_driver(const wchar_t *name) {
    if(!wcscmp(name,L"fold-file")) return DRIVER_FILE;
    if(!wcscmp(name,L"fold-files")) return DRIVER_FILES;
    if(!wcscmp(name,L"fold-rows")) return DRIVER_ROWS;
    if(!wcscmp(name,L"plan-stream")) return STREAM_PLAN;
    if(!wcscmp(name,L"save-stream")) return STREAM_SAVE;
    if(!wcscmp(name,L"verify-stream")) return STREAM_VERIFY;
    return DRIVER_NONE;
}
#if defined(OMNIS_GENERATOR_EXPORT) || defined(OMNIS_BOOTSTRAP_NATIVE)
static int stream_driver(DriverKind kind) {
    return kind==STREAM_PLAN || kind==STREAM_SAVE || kind==STREAM_VERIFY;
}
#endif
#ifdef OMNIS_GENERATOR_EXPORT
#include "stream/transform.inc"
#include "driver_contract.inc"
#include "image_runs.inc"
#endif
int wmain(int argc,wchar_t **wargv) {
#ifdef OMNIS_GENERATOR_EXPORT
    if(argc>=2&&!wcscmp(wargv[1],L"run-images")) return run_images(argc,wargv);
    if(argc>=2&&stream_driver(file_driver(wargv[1]))) return stream_command(argc,wargv);
#endif
    atexit(cleanup);
    SetConsoleOutputCP(CP_UTF8);
    if(argc<2) { usage(); return 0; }
    char **argv=om_alloc((size_t)argc*sizeof(char*));
    for(int i=0;i<argc;++i) argv[i]=utf8(wargv[i]);
#ifdef OMNIS_GENERATOR_EXPORT
    if(equal(argv[1],"check-driver")) return driver_contract(argc,argv,wargv);
#endif
    DriverKind driver=file_driver(wargv[1]);
    if(argc==2 && equal(argv[1],"--version")) { puts("omnis seed 0.23.0-dev"); return 0; }
#ifdef OMNIS_ROWS_DRIVER
    if(driver==DRIVER_FILES) return fold_files(argc,argv,wargv);
    if(driver==DRIVER_ROWS) return fold_rows(argc,argv,wargv);
#endif
    if(driver==DRIVER_FILE) {
        if(argc<8||!equal(argv[6],"--read-file")) { usage(); return 2; }
        int require_ok=0,measure=0;
        for(int k=8;k<argc;++k) {
            if(!require_ok&&equal(argv[k],"--require-ok")) require_ok=1;
            else if(!measure&&equal(argv[k],"--usage")) measure=1;
#ifdef OM_VALUE_INPUTS
            else if(!fold_usage.unbox&&equal(argv[k],"--unbox-inputs")) fold_usage.unbox=1;
#endif
#ifdef OMNIS_FOLD_PACE
            else if(!fold_share.lower&&equal(argv[k],"--lower-priority")) fold_share.lower=1;
            else if(!fold_share.every&&equal(argv[k],"--yield-every")&&k+1<argc)
                fold_share.every=(unsigned)fold_byte_count(argv[++k]);
            else if(!fold_share.trace&&equal(argv[k],"--trace-progress")) fold_share.trace=1;
            else if(!pace_rate&&equal(argv[k],"--pace-bytes")&&k+1<argc) pace_rate=fold_byte_count(argv[++k]);
            else if(!fold_usage.growth_limit&&equal(argv[k],"--gc-growth-bytes")&&k+1<argc)
                fold_usage.growth_limit=(size_t)fold_byte_count(argv[++k]);
#endif
            else om_fail("E_ARGUMENT","fold-file의 옵션과 값을 확인하세요. 같은 옵션을 두 번 지정할 수 없습니다.");
        }
#ifdef OMNIS_FOLD_PACE
        if(pace_rate||fold_share.trace) measure=1;
#endif
        if(measure) fold_measure();
        return fold_file(argv,wargv[7],require_ok);
    }
    if((argc==4&&equal(argv[1],"map-clock"))||
       (argc==5&&(equal(argv[1],"sim-clock")||equal(argv[1],"build-clock")||equal(argv[1],"verify-clock"))))
        return clock_cli(argv);
    if((argc==4&&equal(argv[1],"netlist"))||(argc>=4&&equal(argv[1],"sim-circuit"))||
       (argc==5&&(equal(argv[1],"build-circuit")||equal(argv[1],"verify-circuit"))))
        return net_cli(argc,argv);
    if(argc>=3&&(equal(argv[1],"build-rv64")||equal(argv[1],"map-rv64")||equal(argv[1],"verify-rv64"))) {
        int map=equal(argv[1],"map-rv64"),verify=equal(argv[1],"verify-rv64");
        int first=map?3:4,exact=argc>first&&equal(argv[argc-1],"--exact");
        if(argc>first&&equal(argv[argc-1],"--exact-small")) exact=2;
        if(argc>first&&equal(argv[argc-1],"--exact-opt")) exact=3;
        int n=argc-(exact!=0);
        if(n<first||n>first+1||(n==first+1&&strncmp(argv[first],"--",2)==0))
            om_fail("E_ARGUMENT","기계어 파일과 시작 함수, 정확 연산 옵션을 확인하세요.");
        const char *entry=n==first+1?argv[first]:NULL;
        if(verify) return rv_run(argv[2],0,argv[3],entry,exact);
        return rv_compile(argv[2],map?NULL:argv[3],entry,exact);
    }
    if((argc==3||(argc==4&&equal(argv[3],"--stats")))&&equal(argv[1],"run-rv64"))
        return rv_run(argv[2],argc==4,NULL,NULL,0);
    if(argc>=6 && argc%3==0 && equal(argv[1],"lock")) return create_lock(argc,argv);
    if(argc>=3 && equal(argv[1],"exports")) return show_exports(argc,argv);
    if(argc>=3 && equal(argv[1],"find")) return find_declarations(argc,argv);
    if(argc>=4 && equal(argv[1],"review-upgrade")) return review_upgrade(argc,argv);
    if(argc>=4 && equal(argv[1],"effects")) return document_effects(argv[2],argv[3],effect_view(argc-4,argv+4));
    if((argc==3||argc==4)&&equal(argv[1],"review-readers")) {
        Buffer out=checked_query_header(argv[2]);
        Node *which=argc==4?selected_declaration(argv[3]):NULL;
        if(argc==4&&!which) om_fail("E_ID","검토할 함수의 구조번호 또는 고정 번호를 확인하세요.");
        return write_reader_review(&out,which);
    }
    if((argc>=5 && (equal(argv[1],"link")||equal(argv[1],"bind")||equal(argv[1],"verify-link")||equal(argv[1],"impact-linked")||equal(argv[1],"effects-linked")||equal(argv[1],"review-readers-linked"))) ||
       (argc>=4 && equal(argv[1],"show-linked"))) return link_local(argc,argv);
    if((argc==3||argc==4)&&equal(argv[1],"check-tasks")) return check_tickets(argv[2],argc==4?argv[3]:NULL);
    if(argc==3 && equal(argv[1],"imports")) {
        tool_document_location(argv[2]);
        size_t bytes; char *data=read_file_bytes(argv[2],ONS_LIMIT,&bytes);
        load_obc(data,bytes);
        puts(active_lock?active_lock->text:"{\"formatVersion\":1,\"imports\":[]}");
        return 0;
    }
    if(argc==2 && (equal(argv[1],"--help")||equal(argv[1],"help"))) { usage(); return 0; }
    if(argc==7 && equal(argv[1],"rename-module")) return rename_module(argv);
    if((argc>=3&&equal(argv[1],"show"))||(argc>=4&&equal(argv[1],"unpack")))
        return projection_command(argc,argv);
    int dense=argc>3&&equal(argv[argc-1],"--dense")&&(equal(argv[1],"impact")||equal(argv[1],"edit"));
    if(dense) --argc;
    if((argc==4 && equal(argv[1],"stamp"))||(argc==6 && equal(argv[1],"rename")))
        return edit_document(argc,argv,0,(Projection){0});
    if(argc==4 && equal(argv[1],"impact")) return report_impact(argv[2],argv[3],dense);
    if(argc>=7 && equal(argv[1],"edit")) return edit_tree(argc,argv,dense);
    if(argc==7 && equal(argv[1],"guard-function")) return edit_tree(argc,argv,0);
    if(argc==8 && equal(argv[1],"replace-int")) return replace_integer(argv);
    if(argc==4 && equal(argv[1],"read-refs")) return list_value_reads(argv[2],argv[3]);
    if(argc==5 && equal(argv[1],"read-at-pc")) return read_at_pc(argv[2],argv[3],argv[4]);
    if((argc==5||(argc==6&&equal(argv[5],"--bindings")))&&equal(argv[1],"call-at-pc"))
        return call_at_pc(argv[2],argv[3],argv[4],argc==6);
    if(equal(argv[1],"value-flow")&&(argc==4||(argc==5&&(equal(argv[3],"--file-offset")||equal(argv[3],"--downstream")))))
        return report_value_flow(argv[2],argv[argc-1],argc==5&&equal(argv[3],"--file-offset"),argc==5&&equal(argv[3],"--downstream"));
    if(argc==9 && equal(argv[1],"replace-read-int")) return replace_integer_read(argv);
    if(argc>=9 && equal(argv[1],"wrap-call")) return wrap_call(argc,argv);
    if(argc==11 && equal(argv[1],"replace-task-int")) return replace_task_integer(argv);
    if(argc==10 && equal(argv[1],"replace-arg-int")) return replace_argument_integer(argv);
    if(argc==9 && equal(argv[1],"replace-ref")) return replace_reference(argv);
    if(argc>=8 && (argc-5)%3==0 && equal(argv[1],"patch")) return patch_package(argc,argv);
    if(argc>=4 && equal(argv[1],"pack")) return pack_sources(argc,argv);
    if(argc==4 && equal(argv[1],"build")) {
        build_obc(argv[2],argv[3]); puts("바이트코드를 저장했습니다."); return 0;
    }
    if(argc>=4 && equal(argv[1],"run-revisions")) return run_revisions(argc,argv,1);
    task_audit=equal(argv[1],"audit-tasks");
    task_trace=equal(argv[1],"trace-tasks");
    wait_trace=equal(argv[1],"trace-waits");
    file_trace=equal(argv[1],"trace-files");
    int watching=equal(argv[1],"trace-value");
    int result_tree=equal(argv[1],"result-tree"),project_result=equal(argv[1],"result-at");
    operand_trace=equal(argv[1],"trace-operands");
    int tracing=task_audit||task_trace||wait_trace||file_trace||watching||operand_trace;
    int use_core=equal(argv[1],"run-ir")||tracing, dump=equal(argv[1],"ir"), check=equal(argv[1],"check");
    if(argc<3||(!equal(argv[1],"run")&&!project_result&&!result_tree&&!use_core&&!dump&&!check)||((check||dump)&&argc!=3)) { usage(); return 2; }
    int at=3;
    if(task_trace) at=task_trace_options(argc,wargv);
    int comparing_tasks=0,comparing_files=0;
#ifdef OMNIS_TASK_REVIEW
    comparing_files=task_audit&&at<argc&&(equal(argv[at],"--review-files")||equal(argv[at],"--usage-files"));
    if(task_audit&&at<argc&&(comparing_files||equal(argv[at],"--review")||equal(argv[at],"--usage"))) {
        comparing_tasks=1;
        task_review=audit_events=equal(argv[at],"--review")||equal(argv[at],"--review-files");
        ++at;
        task_measuring=!task_review;
        if(task_review&&at<argc&&equal(argv[at],"--stream")) {
            review_stream=1;
            ++at;
        }
        if(comparing_files&&task_review) file_trace=file_effect_trace=1;
        if(at==argc||!strncmp(argv[at],"--",2)) om_fail("E_ARGUMENT","작업 비교에는 함수 이름이 필요합니다.");
    }
#endif
    while(task_audit && !comparing_tasks && at<argc) {
        int *flag=equal(argv[at],"--events")?&audit_events:
                  equal(argv[at],"--responsibility")?&audit_responsibility:
                  equal(argv[at],"--require-read")?&audit_require_read:NULL;
        if(!flag) break;
        if(*flag) { usage(); return 2; }
        *flag=1; ++at;
    }
    if(audit_require_read) audit_responsibility=1;
    audit_passes=audit_responsibility&&audit_events;
    if(file_trace&&at<argc&&equal(argv[at],"--effects")) { file_effect_trace=1; ++at; }
    if(operand_trace&&at<argc&&equal(argv[at],"--members")) { member_trace=1; ++at; }
    if(member_trace&&at<argc&&equal(argv[at],"--call-sites")) { caller_trace=1; ++at; }
    const char *watch_label=NULL,*slot_label=NULL;
    if(watching) {
        if(at>=argc) { usage(); return 2; }
        if(equal(argv[at],"--slot")) {
            if(argc-at<3) { usage(); return 2; }
            ++at; watch_label=argv[at++]; slot_label=argv[at++];
        } else watch_label=argv[at++];
    }
    const char *entry=NULL;
    if(at<argc && !equal(argv[at],"--arg")&&!equal(argv[at],"--read-file")&&!equal(argv[at],"--channel-bytes")&&!equal(argv[at],"--chunk-bytes")
       &&!equal(argv[at],"--task-quantum")&&!(project_result&&equal(argv[at],"--member"))) entry=argv[at++];
    int options_start=at,selectors=0;
    int input_args[MAX_PARAMS],count=0,has_grant=0,has_data=0;
    while(at<argc) {
        if(at+1==argc) {
            if(equal(argv[at],"--task-quantum")) om_fail("E_ARGUMENT","차례당 명령 수를 지정하세요.");
            usage(); return 2;
        }
        if(equal(argv[at],"--read-file")||equal(argv[at],"--arg")) {
            if(count==MAX_PARAMS) om_fail("E_ENTRY","시작 함수의 입력 수 한도를 넘었습니다.");
            input_args[count++]=at;
            if(equal(argv[at],"--arg")) has_data=1; else has_grant=1;
        }
        else if(project_result&&equal(argv[at],"--member")) ++selectors;
        else if(!task_execution_option(argv[at],argv[at+1],task_trace||comparing_tasks||equal(argv[1],"run")))
            om_fail("E_ARGUMENT","지원하는 실행 옵션과 중복 여부를 확인하세요.");
        at+=2;
    }
    if(comparing_tasks&&has_grant!=comparing_files)
        om_fail("E_ARGUMENT","파일 입력이 있는 작업 비교에는 --review-files 또는 --usage-files와 --read-file을 함께 지정하세요.");
    if(comparing_tasks&&!comparing_files&&chunk_pool.enabled)
        om_fail("E_ARGUMENT","작업 비교의 조각 보관 예산에는 파일 입력이 필요합니다.");
    if(project_result&&!selectors) { usage(); return 2; }
    int is_package=0; tool_document_location(argv[2]);
    size_t bytes; char *data=read_file_bytes(argv[2],ONS_LIMIT,&bytes);
    const char *artifact_hash=task_audit||wait_trace||file_trace||watching||operand_trace||project_result||result_tree?revision_hash(data,bytes):NULL;
    if(obc_input(argv[2],data,bytes)) {
        if(dump||(use_core&&!tracing)) { usage(); return 2; }
        load_obc(data,bytes); tool_document_location(argv[2]);
        if(check) { puts("바이트코드 형식·명령 검사 통과"); return 0; }
    } else (void)check_text_document(source_text(data,bytes),&is_package);
    Node *watched=watching?select_watch(watch_label,slot_label):NULL;
    if(check) { puts("구조·자료형 검사 통과 (실행 시 오류까지 보장하지 않음)"); return 0; }
    if(dump) { compile_core(-1); print_core(); return 0; }
    /* Same boundary as a newly built image. Count user-supplied entry
       arguments and keep the stored debit of previously built images. */
    if(!loaded_obc) steps=0;
    int index=count?find_callable(entry):find_entry(entry);
    if(functions[index].params!=count) om_fail("E_ENTRY","시작 함수의 입력 수와 지정한 인자 수가 다릅니다.");
    Expr *literals[MAX_PARAMS]={0};
    for(int k=0;k<count;++k) {
        Type type=functions[index].inputs[k]->declared;
        if(equal(argv[input_args[k]],"--arg")) literals[k]=entry_data(argv[input_args[k]+1],type);
        else if(entry_form(type)!=ENTRY_GRANT)
            om_fail("E_ENTRY","--read-file은 파일.읽기권한 입력에만 전달할 수 있습니다.");
    }
#ifdef OMNIS_TASK_REVIEW
    if(task_measuring) fold_measure();
#endif
    if(has_grant) use_core=1;
    if(use_core&&!loaded_obc) compile_core(index);
    if(watching) watch_file_offsets();
    Value args[MAX_PARAMS]={0}; int slots[MAX_PARAMS];
    if(has_grant&&atexit(file_exit_grants)) om_fail("E_FILE_GRANT","파일 권한의 종료 처리를 준비할 수 없습니다.");
    for(int k=0;k<count;++k) {
        slots[k]=k;
        if(!literals[k]) args[k]=file_grant(functions[index].inputs[k]->declared,k,wargv[input_args[k]+1]);
    }
    use_core=prepare_entry(index,use_core||loaded_obc,args,has_data?literals:NULL);
#ifdef OMNIS_TASK_REVIEW
    int separate_review=comparing_tasks && core_limited_run();
    ReviewScratch header={0};
    if(separate_review) review_begin(&header);
#endif
    char audit_hash[65]={0},audit_inputs[65]={0};
    if(task_audit) {
        audit_prepare();
        memcpy(audit_hash,artifact_hash,65);
    }
    if(task_audit||wait_trace||file_trace||watching||operand_trace) {
        const char *format=caller_trace?"omnis-operands/3":member_trace?"omnis-operands/2":operand_trace?"omnis-operands/1":watching?"omnis-value-watch/1":file_effect_trace?"omnis-file-effects/1":file_trace?"omnis-file-reads/1":"omnis-waits/1";
        if(!task_audit) {
            printf("{\"event\":\"capture\",\"format\":\"%s\",\"artifactSha256\":\"%s\"",format,artifact_hash);
            if(is_package) printf(",\"packageRevision\":\"%s\"",loaded_revision);
        }
        if(has_data) {
            /* Bind even unused data arguments. A file grant is represented
               only by its position; frozen file content is bound by review. */
            Buffer values={0},scalar={0}; append(&values,"[");
            for(int k=0;k<count;++k) {
                if(k) append(&values,",");
                if(literals[k]) result_tree_node(&values,&scalar,args[k],is_package,0); else append(&values,"null");
            }
            append(&values,"]");
            const char *hash=revision_hash(values.data,values.length);
            if(task_audit) memcpy(audit_inputs,hash,65);
            else printf(",\"entryDataSha256\":\"%s\"",hash);
        }
        if(watching) {
            Node *fn=functions[watch_function].node;
            printf(",\"function\":\"%s\",\"unit\":%d,\"slot\":%d,\"parameter\":%s",fn->path_text,fn->unit,watch_slot,
                   watch_slot<functions[watch_function].params?"true":"false");
            if(fn->id) printf(",\"functionId\":\"%s\"",fn->id);
            if(watched) {
                printf(",\"declaration\":\"%s\"",watched->path_text);
                if(watched->id) printf(",\"declarationId\":\"%s\"",watched->id);
            }
        }
        if(audit_events) audit_header(functions[index].node,audit_hash,is_package?loaded_revision:NULL,audit_inputs,has_grant);
#ifdef OMNIS_TASK_REVIEW
        if(task_review) review_request(entry,argv,input_args,count);
#endif
        if(!task_audit||audit_events) puts("}");
    }
#ifdef OMNIS_TASK_REVIEW
    if(separate_review) review_end(&header);
#endif
    begin_task_trace();
#ifdef OMNIS_TASK_REVIEW
    if(task_measuring) review_begin_ticks=fold_clock();
#endif
    Value result=run_prepared_entry(index,use_core,count?args:NULL,count?slots:NULL);
#ifdef OMNIS_TASK_REVIEW
    if(task_measuring) { review_ticks=fold_elapsed(review_begin_ticks); gc_peak(); }
    if(task_review) {
        audit_row();
        fputs("\"event\":\"returned\",\"ticket\":0",stdout);
        review_value(result);
        puts("}");
    }
#endif
    free(watch_offsets); watch_offsets=NULL;
    DWORD release_error=file_release_grants();
    if(file_effect_trace&&!task_audit) {
        if(release_error) om_fail("E_FILE_GRANT_CLOSE","입력 권한을 닫지 못했습니다 (Win32 %lu).",release_error);
        Buffer tree={0},scalar={0}; result_tree_node(&tree,&scalar,result,is_package,0);
        printf("{\"event\":\"result\",\"fileEffects\":%u,\"fileObservations\":%u,\"root\":%s}\n",
               file_cap_events+file_observations,file_observations,tree.data);
        return 0;
    }
    if(project_result||result_tree) {
        if(release_error) om_fail("E_FILE_GRANT_CLOSE","입력 권한을 닫지 못했습니다 (Win32 %lu).",release_error);
        if(result_tree) print_result_tree(result,artifact_hash,is_package);
        else print_result_member(result,argv,options_start,argc,artifact_hash,is_package);
        return 0;
    }
    if(task_audit && release_error) om_fail("E_FILE_GRANT_CLOSE","입력 권한을 닫지 못했습니다 (Win32 %lu).",release_error);
    Buffer out={0}; render_value(&out,result,0);
    if(tracing) {
#ifdef OMNIS_TASK_REVIEW
        /* Rendering the program's answer belongs to the run. Escaping that
           answer for the diagnostic JSON is an additional observation. */
        ReviewScratch footer={0};
        if(separate_review) review_begin(&footer);
#endif
        if(task_audit&&!audit_events) audit_header(functions[index].node,audit_hash,is_package?loaded_revision:NULL,audit_inputs,has_grant);
        if(!task_audit||audit_events) {
            audit_row();
            fputs("\"event\":\"result\"",stdout);
        }
#ifdef OMNIS_TASK_REVIEW
        if(separate_review) printf(",\"runLimitBytes\":%zu,\"runPeakBytes\":%zu",
                                  om_policy->run_limit,om_policy->run_peak);
        if(task_measuring) review_usage();
        if(comparing_files&&task_review) printf(",\"fileEffects\":%u",file_cap_events+file_observations);
        if(task_review) printf(",\"reviewEvents\":%u,\"recordPaths\":%s",
                               review_events,review_record_paths?"true":"false");
#endif
        trace_execution_result(out.data,watching);
#ifdef OMNIS_TASK_REVIEW
        if(separate_review) review_end(&footer);
#endif
    } else puts(out.data);
    if(release_error) om_fail("E_FILE_GRANT_CLOSE","입력 권한을 닫지 못했습니다 (Win32 %lu).",release_error);
    if((task_audit||task_trace) && (fflush(stdout)==EOF || ferror(stdout))) om_fail("E_IO","작업 기록을 출력할 수 없습니다.");
    /* This status belongs to the explicit audit command, never to run. */
    return audit_require_read && audit.unread_errors ? 3 : 0;
}
