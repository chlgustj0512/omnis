/* An opt-in envelope over a checked source file or the real scalar plan.
   Neither mode publishes a file. A valid proposal remains the exact old ticket. */
#ifndef OM_DIAG_SCALAR_HOOKS
#error "Missing diagnostic hooks in scalar processor"
#endif
#ifndef OM_DIAG_ARGUMENT_HOOKS
#error "Missing diagnostic hooks in argument checker"
#endif
static int diag_reject(ReviewFailure *error,OmDiagStep *step,int planning) {
    Buffer out={0};
    int has_item=planning&&step->item>0;
    const char *reason="check";
    if(planning) {
        reason=has_item?step->reason:"request";
        if(equal(error->code,"E_REVISION")) reason="revision";
        else if(equal(error->code,"E_PACKAGE")) reason="package";
    }
    if(equal(error->code,"E_RESOURCE")) reason="resource";
    if(equal(error->code,"E_IO")) reason="io";
    append(&out,"{\"format\":\"omnis-diagnostic/1\",\"ok\":false,\"operation\":");
    json_string(&out,planning?"plan-value":"check");
    append(&out,",\"code\":");json_string(&out,error->code);
    append(&out,",\"reason\":");json_string(&out,reason);
    append(&out,",\"message\":");json_string(&out,error->message);
    if(has_item) {
        optional_property(&out,"revision",loaded_revision);
        optional_property(&out,"packageId",package_id);
        write_flow_index(&out,"item",step->item);
        optional_property(&out,"field",step->field);
        optional_property(&out,"kind",step->type);
        if(step->at) {
            char index[48]; snprintf(index,sizeof(index),",\"at\":%u",step->at);
            append(&out,index);
        }
    }
    /* A failed selector can still leave the previous native location active. */
    if(!planning||(has_item&&!equal(step->field,"statement")&&error->id)) {
        if(error->path&&!equal(error->path,"-")) optional_property(&out,"path",error->path);
        if(error->path&&!equal(error->path,"-")&&error->line>0) write_flow_index(&out,"line",error->line);
        optional_property(&out,"id",error->id);
    }
    append(&out,"}");
    arg_print(&out);
    return equal(error->code,"E_RESOURCE")?3:2;
}
static int diagnostic_command(int argc,wchar_t **argv) {
    int planning=argc>=2&&!wcscmp(argv[1],L"diagnose-value");
    if(!planning&&(argc<2||wcscmp(argv[1],L"diagnose"))) {
        if(argc<2||(argc==2&&!wcscmp(argv[1],L"--help"))) {
            puts("omnis diagnose 원문.omni|패키지.ons");
            puts("omnis diagnose-value 패키지 판본 (문장UUID 순번 자료형 이전값 새값) ...");
        }
        return -1;
    }
    SetConsoleOutputCP(CP_UTF8);
    if(!planning) atexit(cleanup);
    if(task_run->failure||om_diag) om_fail("E_INTERNAL","중첩 진단은 허용되지 않습니다.");
    ReviewFailure *error=om_alloc(sizeof(*error));
    OmDiagStep *step=om_alloc(sizeof(*step));
    task_run->failure=error;
    if(setjmp(error->jump)) {
        task_run->failure=NULL; om_diag=NULL;
        return diag_reject(error,step,planning);
    }
    if(planning) {
        om_diag=step;
        argv[1]=L"plan-value";
        int status=scalar_command(argc,argv);
        om_diag=NULL; task_run->failure=NULL;
        return status;
    }
    if(argc!=3||!*argv[2]) om_fail("E_ARGUMENT","검사할 원문 또는 정규 패키지 하나를 지정하세요.");
    const char *file=utf8(argv[2]);
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    int packed=0;
    (void)load_checked(file,&packed);
    task_run->failure=NULL;
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-diagnostic/1\",\"ok\":true,\"operation\":\"check\",\"input\":");
    json_string(&out,packed?"package":"source");
    if(packed) {
        optional_property(&out,"revision",loaded_revision);
        optional_property(&out,"packageId",package_id);
    }
    write_flow_index(&out,"statements",node_count);
    append(&out,"}");
    arg_print(&out);return 0;
}
