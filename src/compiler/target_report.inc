/* This preview uses the build parser, checker, generators and selected roots.
   Reaching the publication boundary proves conversion, not execution. */
static const char *build_target_name(int circuit,int rv64) {
    return circuit?"verilog":rv64==5?"rv64-virt":rv64==4?"rv64-exact-opt":
           rv64==3?"rv64-exact-small":rv64==2?"rv64-exact":rv64?"rv64":"obc";
}
static void target_field(const char *key,const char *value) {
    if(value) { printf(",\"%s\":",key); print_core_string(value); }
}
/* Parse only the two error records actually emitted by this target.
   The address has fixed width. Never silently truncate high bits. */
static unsigned target_fault_hex(const char *s,int width) {
    unsigned n=0;
    for(int i=0;i<width;i++) {
        char c=s[i];
        if(c>='0' && c<='9') n=n*16+(unsigned)(c-'0');
        else if(c>='a' && c<='f') n=n*16+(unsigned)(c-'a'+10);
        else if(c>='A' && c<='F') n=n*16+(unsigned)(c-'A'+10);
        else om_fail("E_ARGUMENT","기기 오류의 번호와 주소는 16진수입니다.");
    }
    return n;
}
static void target_fault_request(const char *key,const char *line) {
    TargetFault *f=&target_view.fault;
    if(strlen(key)!=64||strspn(key,"0123456789abcdef")!=64)
        om_fail("E_ARGUMENT","--fault에는 실행 파일을 만들 때 표시한 faultKey가 필요합니다.");
    if(strncmp(line,"OMNIS ",6)) om_fail("E_ARGUMENT","OMNIS로 시작하는 기기 오류 한 줄을 지정하세요.");
    line+=6;
    if(!strncmp(line,"TASK ",5)) {
        if(strlen(line)<8||line[7]!=' ') om_fail("E_ARGUMENT","기기 작업 번호를 확인하세요.");
        f->task=(int)target_fault_hex(line+5,2);
        if(!f->task||f->task>VT_MAX_TASKS) om_fail("E_ARGUMENT","기기 작업 번호가 범위를 벗어났습니다.");
        line+=8;
    }
    if(strlen(line)!=23||strncmp(line,"ERR ",4)||line[6]!=' ')
        om_fail("E_ARGUMENT","기기에서 출력한 ERR 코드와 주소가 필요합니다.");
    f->reason=(int)target_fault_hex(line+4,2);
    if(target_fault_hex(line+7,8)) om_fail("E_FAULT_SITE","이 기기의 명령 주소 범위를 벗어났습니다.");
    unsigned address=target_fault_hex(line+15,8);
    if(address<VIRT_BASE||address-VIRT_BASE>=RV_MAX_CODE||(address&3))
        om_fail("E_FAULT_SITE","기기 명령 주소의 범위와 정렬을 확인하세요.");
    f->offset=address-VIRT_BASE;
    f->expected=key;
}
/* One description for check-target and build --stats. The table is
   emitted only for images containing a reachable handoff. */
static void target_reader_leases(const VirtTasks *v,int json) {
    if(!v||!v->io||!v->io->moves) return;
    if(json)
        printf(",\"readerLeases\":{\"capacity\":%d,\"base\":%u,\"bytes\":%d}",
               VF_SLOTS,VF_LEASES,VF_SLOTS*VF_STRIDE);
    else
        printf("읽기표 인계에 %d칸을 사용합니다. 관리 영역은 %d바이트이며, 빈칸이 없으면 추가 열기가 실패합니다.\n",
               VF_SLOTS,VF_SLOTS*VF_STRIDE);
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
    if(success&&target_view.rv64==5) target_reader_leases(target_view.tasks,1);
}
/* Keep potential entries (declaration inspection) distinct from actual
   roots selected and checked by this build. Slots are zero-based. */
static void target_binding(Buffer *out,VirtMode mode,Function *fn,int json) {
    static const char *const keys[]={"","file","disk","uart-receive","uart-send","byte","previous-byte"};
    static const char *const labels[]={"","메모리 파일 읽기 권한","디스크 읽기 권한","직렬 수신끝","직렬 송신끝",
                                      "이번 바이트","직전 출력 (처음에는 0)"};
    const VirtBinding *binding=&vt_bindings[mode];
    if(json) {
        append(out,"{\"mode\":"); json_string(out,binding->flag);
        append(out,",\"providers\":[");
    } else append(out,mode==VT_SINGLE?"단독 시작":binding->flag);
    for(int k=0;k<fn->params;k++) {
        VirtProvider source=binding->inputs[k];
        if(json) {
            if(k) append(out,",");
            json_string(out,keys[source]);
        } else {
            append(out,k?", ":" · "); append(out,labels[source]);
            if(fn->inputs[k]->name) { append(out," → "); append(out,fn->inputs[k]->name); }
        }
    }
    if(json) append(out,"]}");
}
static void target_entries(int json) {
    VirtTasks *tasks=target_view.tasks;
    if(json) fputs(",\"deviceEntries\":[",stdout);
    int count=tasks?tasks->count:1;
    for(int k=0;k<count;k++) {
        int slot=k+1;
        Function *fn=functions+(tasks?tasks->roots[k]:target_view.entry);
        VirtMode mode=tasks?vt_mode(tasks,slot):(fn->params?VT_BLOCK:VT_SINGLE);
        Buffer out={0};
        target_binding(&out,mode,fn,json);
        if(json) {
            printf("%s{\"slot\":%d",k?",":"",slot);
            target_field("name",fn->node->name);
            target_field("module",fn->node->module);
            target_field("functionId",fn->node->id);
            printf(",\"binding\":%s}",out.data);
        } else printf("시작 %d · %s · %s\n",slot,fn->name,out.data);
    }
    if(json) putchar(']');
}
static const char *target_guidance(const ReviewFailure *failure) {
    const char *code=failure->code;
    if(equal(code,"E_INPUT_SOURCE")&&app_source_count)
        return "이전 검토표와 현재 원문 목록을 대조하세요. 바뀐 입력은 check-target 또는 review-upgrade로 다시 검토하세요.";
    if(equal(code,"E_INPUT_LOCK")||equal(code,"E_INPUT_SOURCE"))
        return "review-upgrade로 해당 앱을 다시 검토하고 선택한 후보와 잠금 파일을 함께 확인하세요.";
    if(equal(code,"E_ENTRY") && target_view.rv64==5 && equal(target_view.phase,"target"))
        return "일반 시작 작업에는 입력을 전달하지 않습니다. entry-contract로 기기의 입력 방식 후보를 확인하세요.";
    if(equal(code,"E_VIRT_UART"))
        return "직렬 입출력에서 기기가 넘기는 값의 종류와 순서를 확인하세요.";
    if(equal(code,"E_VIRT_FILE")&&!strncmp(failure->message,"--",2))
        return "파일 조각은 읽기 권한을 받은 뒤 프로그램 안에서 읽습니다.";
    if(equal(code,"E_RV_RANGE")) return "이 대상의 정수 범위를 확인하세요. 큰 수가 필요하면 일반 실행기로 검사하세요.";
    if(equal(code,"E_RV_TYPE")||equal(code,"E_VIRT_TYPE")||equal(code,"E_VIRT_CHANNEL"))
        return "현재 대상의 자료형이나 사용 위치를 확인하세요. 일반 실행기와 시험 보드의 정확 계산 모드는 별도 대상입니다.";
    if(equal(code,"E_RV_OP")) return "이 연산은 선택한 기기에서 지원되지 않습니다. 일반 실행기로 검사하세요.";
    if(equal(code,"E_RESOURCE")) return "검사 중 자원 한도에 도달했습니다. 한도와 입력 규모를 확인하세요.";
    return NULL;
}
static int target_refusal(const ReviewFailure *failure) {
    /* Failure to match a log cannot invalidate a successfully built image.
       There is no source line to blame for a mismatched key or address. */
    if(equal(target_view.phase,"fault")) {
        if(target_view.json) {
            target_heading(1);
            fputs(",\"faultMatched\":false,\"error\":{\"code\":",stdout);
            print_core_string(failure->code);
            target_field("message",failure->message);
            puts("}}");
        } else printf("기기 오류 위치 확인 실패 · %s\n%s\n",failure->code,failure->message);
        return equal(failure->code,"E_RESOURCE")?3:2;
    }
    const char *tip=target_guidance(failure);
    const char *subject=target_view.subject?type_name(target_view.subject):NULL;
    if(target_view.json) {
        target_heading(0);
        fputs(",\"error\":{\"line\":",stdout); printf("%d",failure->line);
        target_field("code",failure->code); target_field("message",failure->message);
        target_field("file",failure->file); target_field("path",failure->path);
        target_field("id",failure->id); target_field("hint",tip);
        if(equal(failure->code,"E_INPUT_SOURCE")&&checked_app.files.length)
            printf(",\"sources\":[%s]",checked_app.files.data);
        target_field("declaredType",subject); target_field("operation",target_view.operation);
        if(failure->type_problem) printf(",\"typeProblem\":%s",failure->type_problem);
        if(failure->contract) {
            Buffer contract={0}; write_contract_site(&contract,failure->contract);
            printf(",\"contract\":%s",contract.data);
        }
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
        case RV_LIMIT: return json?"resource-limit":"실행 자원 한도 초과";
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
        target_field("condition",site->reason==RV_LIMIT?"budget-dependent":site->certain?"fails-if-reached":"value-dependent");
        putchar('}');
    } else {
        printf("%s:%d [%s] %s · %s · %s · %s\n",n->filename,i->line,n->path_text,
               owner->name,op,target_reason(site->reason,0),
               site->reason==RV_LIMIT?"실행 예산에 따라 중단":site->certain?"이 계산에 도달하면 중단":"값에 따라 중단 가능");
        if(n->id) printf("  고정 ID %s\n",n->id);
    }
}
/* Inspect the post-link bytecode plan before optional region analysis
   replaces the document. Use the bytecode verifier's reachability. */
static void target_bytecode(void) {
    VerifiedProgram program=current_program();
    for(int j=0;j<program.functions;j++) {
        CoreFunction *f=program.code+j;
        if(!f->source) continue;
        Allocation *base=allocations; size_t before=allocated;
        int *depth=om_alloc((size_t)f->count*sizeof(int));
        verify_depths(f,depth);
        TargetScan scan={&target_view,f,program.info,rv_jump_targets(f)};
        Allocation *end=allocations; size_t after=allocated;
        for(int pc=0;pc<f->count;pc++) if(depth[pc]>=0) {
            CoreInst *i=f->code+pc;
            target_state(&scan,i->type);
            target_exact_check(&scan,pc);
            if(i->op==IR_ITER_INIT&&i->type==TY_INTEGER) target_record(&scan,pc,RV_DOMAIN);
        }
        discard_between(base,before,end,after);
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
/* A lookup validates a reported location. It cannot prove that a supplied
   log was produced by this image or reconstruct a particular call stack. */
static int target_fault_result(size_t bytes,const char *sha) {
    TargetFault *f=&target_view.fault;
    TargetSite *s=f->site;
    const Node *owner=s->function->source;
    if(target_view.json) {
        target_heading(1);
        printf(",\"bytes\":%zu,\"sha256\":\"%s\",\"faultKey\":\"%s\","
               "\"faultMatched\":true,\"fault\":{\"code\":\"%02x\",\"address\":\"%016x\",",bytes,sha,f->key,
               (unsigned)f->reason,VIRT_BASE+f->offset);
        if(f->task) printf("\"task\":%d,",f->task);
        fputs("\"site\":",stdout); target_site_print(s); puts("}}");
    } else {
        if(f->task) printf("작업 %02x · ",(unsigned)f->task);
        printf("기기 오류 %02x · 명령 주소 %016x · 중간 명령 %d\n",
               (unsigned)f->reason,VIRT_BASE+f->offset,s->pc);
        if(owner->module) printf("모듈 %s · ",owner->module);
        target_site_print(s);
        if(owner->id) printf("  함수 ID %s\n",owner->id);
    }
    return 0;
}
#include "target_values.inc"
static int target_ready(size_t bytes,const char *sha) {
    target_view.phase="image";
    task_run->failure=NULL;
    if(target_view.fault.expected) return target_fault_result(bytes,sha);
    int json=target_view.json;
    if(json) {
        target_heading(1);
        target_field("faultKey",target_view.fault.key);
        target_field("inputKey",checked_app.key);
        if(checked_edit_view) printf(",\"editView\":%s",checked_edit_view);
        if(checked_app.files.length) printf(",\"sources\":[%s]",checked_app.files.data);
        if(target_view.rv64==5) target_entries(1);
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
        if(target_view.rv64==5) { target_entries(0); target_reader_leases(target_view.tasks,0); }
    }
    for(TargetSite *s=target_view.first;s;s=s->next) {
        if(json&&s!=target_view.first) putchar(',');
        if(!json&&target_view.layouts) printf("중간 명령 %d · ",s->pc);
        target_site_print(s);
    }
    if(json) printf("],\"limitCheckSites\":%d",target_view.limits);
    else if(!target_view.circuit) {
        printf("수치·범위 주의 지점 %d곳입니다. 실행 중 자원 고갈이나 장치 오류는 별도입니다.\n",
               target_view.count);
    }
    target_value_checks();
    if(json) puts("}");
    return 0;
}
