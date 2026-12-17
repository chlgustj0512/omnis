/* This preview uses the build parser, checker, generators and selected roots.
   Reaching the publication boundary proves conversion, not execution. */
static const char *build_target_name(int circuit,int rv64) {
    return circuit?"verilog":rv64==5?"rv64-virt":rv64==4?"rv64-exact-opt":
           rv64==3?"rv64-exact-small":rv64==2?"rv64-exact":rv64?"rv64":"obc";
}
static void target_field(const char *key,const char *value) {
    if(value) { printf(",\"%s\":",key); print_core_string(value); }
}
static void target_heading(int success) {
    printf("{\"format\":\"omnis-check-target/1\",\"buildable\":%s,\"executed\":false,\"published\":false",
           success?"true":"false");
    target_field("target",target_view.target);
    target_field("phase",target_view.phase);
    if(!target_view.target||target_view.circuit) return;
    int limited=target_view.rv64==1||target_view.rv64==5;
    target_field("integer",limited?"signed64-checked":"exact-bounded");
    target_field("rational",limited?"unsupported":"exact-bounded");
    if(limited) fputs(",\"integerMin\":\"-9223372036854775808\",\"integerMax\":\"9223372036854775807\"",stdout);
    if(target_view.rv64==5)
        printf(",\"taskSlots\":%d,\"listSlots\":%d",VT_MAX_TASKS,VT_LIST_CAP);
}
static const char *target_guidance(const ReviewFailure *failure) {
    const char *code=failure->code;
    if(equal(code,"E_RV_RANGE")) return "이 대상의 정수 범위를 확인하세요. 큰 수가 필요하면 일반 실행기로 검사하세요.";
    if(equal(code,"E_RV_TYPE")||equal(code,"E_VIRT_TYPE")||equal(code,"E_VIRT_CHANNEL"))
        return "현재 대상의 자료형이나 사용 위치를 확인하세요. 일반 실행기와 시험 보드의 정확 계산 모드는 별도 대상입니다.";
    if(equal(code,"E_RV_OP")) return "이 연산은 선택한 기기에서 지원되지 않습니다. 일반 실행기로 검사하세요.";
    if(equal(code,"E_RESOURCE")) return "검사 중 자원 한도에 도달했습니다. 한도와 입력 규모를 확인하세요.";
    return NULL;
}
static void target_contract(const Node *n) {
    const Node *owner=n->parent;
    printf(",\"contract\":{\"line\":%d",n->line);
    target_field("kind",kind_names[n->kind]);
    target_field("file",n->filename); target_field("path",n->path_text); target_field("id",n->id);
    target_field("name",n->name); target_field("declaredType",type_name(n->declared));
    target_field("owner",owner->name); target_field("ownerId",owner->id);
    target_field("module",owner->module); target_field("alias",owner->alias);
    putchar('}');
}
static int target_refusal(const ReviewFailure *failure) {
    const char *tip=target_guidance(failure);
    const char *subject=target_view.subject?type_name(target_view.subject):NULL;
    if(target_view.json) {
        target_heading(0);
        fputs(",\"error\":{\"line\":",stdout); printf("%d",failure->line);
        target_field("code",failure->code); target_field("message",failure->message);
        target_field("file",failure->file); target_field("path",failure->path);
        target_field("id",failure->id); target_field("hint",tip);
        target_field("declaredType",subject); target_field("operation",target_view.operation);
        if(failure->contract) target_contract(failure->contract);
        puts("}}");
    } else {
        printf("%s · 변환 중단 · %s\n%s:%d [%s] %s\n",
               target_view.target?target_view.target:"옵션",failure->code,
               failure->file,failure->line,failure->path,failure->message);
        if(failure->id) printf("고정 ID %s\n",failure->id);
        if(failure->contract) print_contract(stdout,failure->contract);
        if(subject) printf("선언한 자료형 · %s\n",subject);
        if(target_view.operation) printf("변환 중인 명령 · %s\n",target_view.operation);
        if(tip) puts(tip);
    }
    return equal(failure->code,"E_RESOURCE")?3:2;
}
static const char *target_reason(int reason,int json) {
    switch(reason) {
        case RV_RANGE: return json?"integer-range":"부호 있는 64비트 정수 범위 초과";
        case RV_ZERO_DIVIDE: return json?"zero-divisor":"0으로 나누기";
        case RV_DOMAIN: return json?"domain":"허용되지 않는 반복 횟수";
        case RV_POWER_DOMAIN: return json?"power-domain":"허용되지 않는 거듭제곱";
        default: om_fail("E_INTERNAL","알 수 없는 기계어 검사입니다.");
    }
}
static void target_site_print(const TargetSite *site) {
    CoreInst *i=site->function->code+site->pc;
    Node *n=i->source,*owner=site->function->source;
    const char *op=i->primitive?i->primitive:core_names[i->op];
    if(target_view.json) {
        printf("{\"instruction\":%d,",site->pc); print_origin(n,i->line);
        target_field("file",n->filename); target_field("function",owner->name);
        target_field("module",owner->module); target_field("functionId",owner->id);
        target_field("operation",op); target_field("reason",target_reason(site->reason,1));
        target_field("condition",site->certain?"fails-if-reached":"value-dependent");
        putchar('}');
    } else {
        printf("%s:%d [%s] %s · %s · %s · %s\n",n->filename,i->line,n->path_text,
               owner->name,op,target_reason(site->reason,0),
               site->certain?"이 계산에 도달하면 중단":"값에 따라 중단 가능");
        if(n->id) printf("  고정 ID %s\n",n->id);
    }
}
/* Inspect the post-link bytecode plan before optional region analysis
   replaces the document. Use the bytecode verifier's reachability. */
static void target_bytecode(void) {
    target_view.jumps=om_alloc((size_t)function_count*sizeof(*target_view.jumps));
    for(int j=0;j<function_count;j++) {
        CoreFunction *f=core_functions+j;
        if(!f->source) continue;
        int *depth=om_alloc((size_t)f->count*sizeof(int));
        verify_depths(f,depth);
        (void)rv_jump_targets(f);
        for(int pc=0;pc<f->count;pc++) if(depth[pc]>=0) {
            CoreInst *i=f->code+pc;
            target_state(i->type);
            target_exact_check(f,pc);
            if(i->op==IR_ITER_INIT&&i->type==TY_INTEGER) target_record(f,pc,RV_DOMAIN);
        }
    }
}
static void target_states(int json) {
    static const char *names[]={"logic","option","observation","result"};
    static const char *labels[]={"논리(모름 포함)","선택(없음 포함)","관찰(미확인 포함)","결과(실패 포함)"};
    int comma=0;
    if(json) fputs(",\"stateTypes\":[",stdout);
    else if(target_view.states) fputs("명령에서 확인한 상태 형식 · ",stdout);
    for(int k=0;k<4;k++) if(target_view.states&(1u<<k)) {
        if(comma++) fputs(json?",":", ",stdout);
        if(json) print_core_string(names[k]); else fputs(labels[k],stdout);
    }
    if(json) putchar(']'); else if(comma) putchar('\n');
}
static int target_ready(size_t bytes,const char *sha) {
    target_view.phase="image";
    review_failure=NULL;
    int json=target_view.json;
    if(json) {
        target_heading(1);
        if(!target_view.circuit) target_states(1);
        printf(",\"bytes\":%zu,\"sha256\":\"%s\",\"runtimeChecks\":[",bytes,sha);
    } else {
        printf("%s · 메모리에서 변환 성공 · %zu바이트\n실행하거나 파일을 저장하지 않았습니다.\n",target_view.target,bytes);
        if(target_view.rv64==1||target_view.rv64==5)
            puts("일반 정수는 −2⁶³부터 2⁶³−1까지입니다. 분수는 지원하지 않습니다.");
        else if(!target_view.circuit)
            puts("정수와 분수를 정확하게 계산하며 자원 한도가 적용됩니다.");
        target_states(0);
        if(target_view.rv64==5)
            printf("가상 기기 작업 %d칸, 목록 %d칸입니다.\n",VT_MAX_TASKS,VT_LIST_CAP);
    }
    for(TargetSite *s=target_view.first;s;s=s->next) {
        if(json&&s!=target_view.first) putchar(',');
        target_site_print(s);
    }
    if(json) printf("],\"limitCheckSites\":%d}\n",target_view.limits);
    else if(!target_view.circuit) {
        printf("수치·범위 주의 지점 %d곳입니다. 실행 중 자원 고갈이나 장치 오류는 별도입니다.\n",
               target_view.count);
    }
    return 0;
}
