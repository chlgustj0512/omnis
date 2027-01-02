/* A PC is local to one compilation. Bind both source and callee identities
   after re-lowering the exact package, including calls nested in arguments. */
static int replace_task_integer(char **argv) {
    (void)edit_base(argv[2],argv[3]);
    portable_core=1;
    Node *n=locate_instruction(argv[5],argv[6]);
    Expr *call=read_location.launch;
    if(!n->id||!equal(n->id,argv[5])||!call)
        om_fail("E_PATCH","작업 시작 문장의 고정 번호와 명령 위치를 확인하세요.");
    Node *target=call->ref.declaration;
    if(!target||!target->id||!equal(target->id,argv[7]))
        om_fail("E_PATCH","검토한 작업 함수와 실행 대상이 다릅니다.");
    for(int k=0;k<call->argc;++k) {
        Argument arg=call->arguments[k];
        Node *input=arg.site.declaration;
        if(input&&input->kind==K_INPUT&&input->id&&equal(input->id,argv[8]))
            return change_argument_literal(arg.value,argv[9],argv[10],argv[2],argv[4]);
    }
    om_fail("E_PATCH","선택한 작업의 입력과 고정 번호가 다릅니다.");
    return 2;
}
static int read_at_pc(const char *file,const char *selector,const char *pc) {
    int packed=0; (void)load_checked(file,&packed);
    if(!packed) om_fail("E_VIEW","실행 위치를 편집 주소로 연결하려면 정규 패키지가 필요합니다.");
    Node *n=locate_instruction(selector,pc);
    if(!read_location.read) om_fail("E_VIEW","이 문장에 해당하는 값 읽기 명령이 없습니다.");
    ReadSites sites={.index=-1,.needle=read_location.read}; value_reads(&sites,n->expr);
    if(sites.index<0) om_fail("E_VIEW","이 명령은 문장의 편집 가능한 읽기에 대응하지 않습니다.");
    Buffer out={0}; write_location(&out,read_location.read->ref.declaration,0);
    printf("{\"revision\":\"%s\",\"statement\":\"%s\",\"pc\":%d,\"index\":%d,\"target\":%s,\"type\":",
           loaded_revision,n->id,read_location.pc,sites.index,out.data);
    Buffer type={0}; write_type(&type,read_location.read->type); fputs(type.data,stdout); puts("}"); return 0;
}
static int call_at_pc(const char *file,const char *selector,const char *pc,int with_bindings) {
    if(with_bindings) context_selector=selector;
    int packed=0; (void)load_checked(file,&packed);
    if(!packed) om_fail("E_VIEW","호출을 조회하려면 정규 패키지가 필요합니다.");
    Node *n=locate_instruction(selector,pc);
    Expr *call=read_location.call;
    if(!call) om_fail("E_VIEW","이 문장과 명령 위치에 일반 함수 호출이 없습니다.");
    Buffer out={0};
    append(&out,"{\"revision\":"); json_string(&out,loaded_revision);
    append(&out,",\"statement\":"); json_string(&out,n->id);
    write_flow_index(&out,"pc",read_location.pc);
    append(&out,",\"target\":"); write_location(&out,call->ref.declaration,0);
    append(&out,",\"type\":"); write_type(&out,call->type);
    append(&out,",\"expression\":"); write_expression(&out,call);
    if(with_bindings) {
        append(&out,",\"bindings\":[");
        for(int k=0;k<context_count;++k) {
            Binding b=context_bindings[k];
            if(k) append(&out,",");
            append(&out,"{\"id\":"); json_string(&out,b.node->id);
            append(&out,",\"name\":"); json_string(&out,b.node->name);
            append(&out,",\"type\":"); write_type(&out,b.type); append(&out,"}");
        }
        append(&out,"]");
    }
    append(&out,"}");
    puts(out.data); return 0;
}
/* Wrap one ordinary call, leaving its argument order, callee and evaluation
   intact. The old program counter is scoped to the checked source revision. */
static int wrap_call(int argc,char **argv) {
    (void)edit_base(argv[2],argv[3]);
    (void)locate_instruction(argv[5],argv[6]);
    Expr *call=read_location.call;
    Node *expected=selected_declaration(argv[7]),*adapter=selected_declaration(argv[8]);
    if(!call||!expected||call->ref.declaration!=expected)
        om_fail("E_PATCH","확인한 문장·명령 위치·호출 대상이 일치하지 않습니다.");
    int fn=0; while(fn<function_count&&functions[fn].node!=adapter) ++fn;
    if(fn==function_count) om_fail("E_ID","결과에 적용할 함수의 고정 번호를 확인하세요.");
    Function *wrapper=&functions[fn];
    if(wrapper->params!=argc-8||wrapper->inputs[0]->declared!=call->type||wrapper->result!=call->type)
        om_fail("E_TYPE","첫 입력과 출력은 원래 반환 자료형이어야 하고, 나머지 입력마다 연결할 값 선언이 필요합니다.");
    Expr *inner=new_expr(EX_CALL,call->line);
    *inner=*call; inner->next_element=NULL;
    Argument *args=om_alloc(sizeof(*args)*(size_t)wrapper->params);
    args[0]=(Argument){.value=inner,.site={.declaration=wrapper->inputs[0]}};
    for(int k=1;k<wrapper->params;++k) {
        Node *source=selected_declaration(argv[8+k]);
        if(!source||!source->binding_type) om_fail("E_ID","더 전달할 값의 선언을 확인하세요.");
        if(source->binding_type!=wrapper->inputs[k]->declared)
            om_fail("E_TYPE","전달할 값과 입력의 자료형이 다릅니다.");
        Expr *ref=new_expr(EX_REF,inner->line);
        ref->type=source->binding_type; ref->ref.declaration=source;
        args[k]=(Argument){.value=ref,.site={.declaration=wrapper->inputs[k]},.slot=k};
    }
    /* Reloading the candidate checks lexical scope, result ownership and
       visibility for every ID, including names in sibling or later blocks. */
    *call=(Expr){.kind=EX_CALL,.line=inner->line,.ref={.declaration=adapter},.fn=fn,
                 .type=inner->type,.arguments=args,.argc=wrapper->params,.next_element=call->next_element};
    return commit_edit(argv[4]);
}
static Node *select_watch(const char *label,const char *slot_label) {
    if(slot_label) {
        for(int k=0;k<function_count;++k) {
            Node *fn=functions[k].node;
            if(!equal(fn->path_text,label)&&(!fn->id||!equal(fn->id,label))) continue;
            if(watch_function>=0) om_fail("E_VIEW","함수 번호가 여러 단위에 있습니다. 고정 주소로 선택하세요.");
            watch_function=k;
        }
        if(watch_function<0) om_fail("E_VIEW","지정한 함수가 없습니다.");
        int limit=uses_obc(task_run)?core_functions[watch_function].slots:functions[watch_function].slots;
        unsigned long slot=strtoul(slot_label,NULL,10);
        if(!*slot_label||strspn(slot_label,"0123456789")!=strlen(slot_label)||slot>=(unsigned long)limit)
            om_fail("E_VIEW","이 함수에 있는 저장 칸 번호를 지정하세요.");
        watch_slot=(int)slot;
        return NULL;
    }
    if(uses_obc(task_run)) om_fail("E_VIEW","실행 파일은 --slot 함수번호 칸번호로 조회하세요.");
    Node *binding=selected_declaration(label);
    if(!binding||!binding->binding_type) om_fail("E_VIEW","관찰할 입력·지역 변수·상수·패턴·반복 원소 선언을 지정하세요.");
    Node *fn=binding;
    while(fn->parent) fn=fn->parent;
    for(int k=0;k<function_count;++k) if(functions[k].node==fn) {
        watch_function=k; watch_slot=binding->slot; return binding;
    }
    om_fail("E_VIEW","함수 안의 선언을 지정하세요.");
}
static void usage(void) {
    puts("Omnis seed 0.23.0-dev\n"
         "  omnis run|trace-tasks <프로그램> [시작 함수] [--task-quantum <차례당 명령 수>] [--arg <값> | --read-file <파일>]... [--channel-bytes <예산>] [--chunk-bytes <예산>]\n"
         "  omnis trace-tasks <프로그램> --turns [시작 함수] [실행 옵션]  (매 차례와 재개할 위치, 기본 32명령)\n"
         "  omnis check-tasks <실행파일.obc> [시작 함수]  (실행 전 작업표 경로)\n"
         "  omnis audit-tasks <프로그램> [--events] [--responsibility] [--require-read] [시작 함수] [실행 옵션]\n"
         "  omnis trace-waits <프로그램> [시작 함수] [--channel-bytes <칸 예산>] [--chunk-bytes <조각 보관 예산>] [--read-file <읽을 파일>]...  (기다림과 원문 위치)\n"
         "  omnis trace-files <프로그램> [시작 함수] [--chunk-bytes <예산>] [--read-file <읽을 파일>]...  (읽기 결과와 원문 위치)\n"
         "  omnis trace-files <프로그램> --effects [시작 함수] [입력 옵션]  (열기·읽기·인계·닫기 순서와 반환값)\n"
         "  omnis trace-value <프로그램> <선언번호/UUID 또는 --slot 함수번호/UUID 칸번호> [시작 함수] [실행 옵션]  (실제 대입과 읽기)\n"
         "  omnis trace-operands <프로그램> [--members [--call-sites]] [시작 함수] [실행 옵션]  (계산·칸·호출 위치)\n"
         "  omnis result-at <프로그램> [시작 함수] --member <목록 순번/배열 오프셋/칸 이름> [--member ...] [실행 옵션]\n"
         "  omnis result-tree <프로그램> [시작 함수] [실행 옵션]  (자료형과 갈래를 포함한 반환값)\n"
         "  omnis build-clock <원본 또는 패키지> <클록 설정> <새 파일.v>\n"
         "  omnis verify-clock <원본 또는 패키지> <클록 설정> <파일.v>\n"
         "  omnis sim-clock <원본 또는 패키지> <클록 설정> <파형 파일>\n"
         "  omnis map-clock <원본 또는 패키지> <클록 설정>\n"
         "  omnis build-circuit <원본 또는 패키지> <함수> <새 파일.v>\n"
         "  omnis verify-circuit <원본 또는 패키지> <함수> <파일.v>\n"
         "  omnis netlist <원본 또는 패키지> <함수>\n"
         "  omnis sim-circuit <원본 또는 패키지> <함수> [0b입력 ...]\n"
         "  omnis build-rv64 <원본 또는 패키지> <새 파일.elf 또는 .bin> [시작 함수] [--exact | --exact-small | --exact-opt]\n"
         "  omnis map-rv64 <원본 또는 패키지> [시작 함수] [--exact | --exact-small | --exact-opt]\n"
         "  omnis run-rv64 <파일.elf 또는 .bin> [--stats]\n"
         "  omnis verify-rv64 <파일.elf 또는 .bin> <원본 또는 패키지> [시작 함수] [--exact | --exact-small | --exact-opt]\n"
         "  omnis lock <새 잠금파일> <라이브러리.ons> <모듈> <별명> [파일 모듈 별명 ...]\n"
         "  omnis link <새 실행파일.obc> <잠금파일> <소스.omni> <라이브러리.ons> [파일 ...]\n"
         "  omnis verify-link <실행파일.obc> <잠금파일> <소스.omni> <라이브러리.ons> [파일 ...]\n"
         "  omnis bind <새 소스.omni> <잠금파일> <소스.omni> <라이브러리.ons> [파일 ...]\n"
         "  omnis imports <실행파일.obc>  (확인 후 포함된 의존 판본 표시)\n"
         "  omnis exports <라이브러리.ons> [모듈] [--ids]  (공개 함수·자료형)\n"
         "  omnis show-linked <잠금파일> <소스.omni> <라이브러리.ons> [파일 ...] [보기 옵션]\n"
         "  omnis impact-linked <고정 ID 또는 소비자 구조번호> <잠금파일> <소비자.omni> <라이브러리.ons> [파일 ...] [--consumer-only]\n"
         "  omnis review-upgrade <후보.ons> <선언 ID> --consumer <이름> <잠금파일> <소비자.omni> <라이브러리.ons> [파일 ...] [--consumer ...]");
    puts("  omnis effects <원본.omni 또는 패키지.ons> <함수 구조번호 또는 ID> [--summary | --route/--sites <연산> <맥락>]\n"
         "  omnis review-readers <원본.omni 또는 패키지.ons> [함수 구조번호 또는 ID]\n"
         "  omnis review-readers-linked <함수 ID 또는 소비자 구조번호> <잠금파일> <소비자.omni> <라이브러리.ons> [파일 ...]\n"
         "  omnis effects-linked <함수 ID 또는 소비자 구조번호> <잠금파일> <소비자.omni> <라이브러리.ons> [파일 ...] [--summary | --route/--sites <연산> <맥락>]\n"
         "  omnis run <파일.omni, .ons 또는 .obc> [함수 이름]\n"
#ifdef OMNIS_ROWS_DRIVER
         "  omnis fold-files <프로그램> <시작> <누적> <완료> --read-file <파일> ... --write-text <새파일>\n"
         "  omnis fold-rows <프로그램> <시작> <누적> <완료> --read-file <표> [--arg 값 ...] [--tsv] [--row-bytes 수] [--require-ok] [--usage | --review-rows]\n"
#endif
         "  omnis fold-file <프로그램> <시작 함수> <누적 함수> <완료 함수> --read-file <파일> [--arg 값 ...] [--usage] [--unbox-inputs] [--require-ok]  (실패값이면 선택적으로 종료값 1)\n"
         "  omnis build <파일.omni 또는 .ons> <새 파일.obc>  (자체 바이트코드 제작)\n"
         "  omnis run-ir <파일.omni 또는 .ons> [함수 이름]  (공통 중간 명령으로 실행)\n"
         "  omnis run-revisions <함수 이름> <판본 파일> [다음 판본 ...]  (판본별 결과와 함수 재사용 수)\n"
         "  omnis ir <파일.omni 또는 .ons>  (검사한 중간 명령을 JSON으로 표시)\n"
         "  omnis check <파일.omni, .ons 또는 .obc>\n"
         "  omnis pack <새 패키지.ons> <원본.omni> [추가 원본...]\n"
         "  omnis unpack <패키지.ons> <새 원본.omni>\n"
         "  omnis stamp <원본> <새 파일>");
    puts("  omnis rename <원본> <선언 줄번호 또는 UUID> <새 이름> <새 파일>\n"
         "  omnis rename-module <패키지> <기준 판본> <새 패키지> <소속> <새 이름>\n"
         "  omnis show <파일> [구조번호 또는 UUID]  (선택한 문장과 자식 읽기)\n"
         "  omnis show <파일> <구조번호 또는 UUID> --deps  (소속 선언과 필요한 선언 함께 읽기)\n"
         "  omnis find <파일> [--name 이름 | --prefix 접두어] [--module 모듈] [--kind 종류] [--within 구조번호또는UUID] [--dense]\n"
         "  omnis replace-int <패키지> <기준판본> <새패키지> <범위번호또는UUID> <기존정수> <새정수>\n"
         "  omnis read-refs <패키지> <문장번호또는UUID>  (문장 안의 값 읽기와 선언)\n"
         "  omnis read-at-pc <패키지> <문장번호또는UUID> <명령위치>  (실제로 실행한 값 읽기의 편집 주소)\n"
         "  omnis call-at-pc <패키지> <문장번호또는UUID> <명령위치> [--bindings]  (호출 대상·인자·접근 가능한 값)\n"
         "  omnis value-flow <패키지> [--file-offset|--downstream] <번호또는UUID>  (값의 출처와 사용처)\n"
         "  omnis replace-read-int <패키지> <기준판본> <새패키지> <문장> <읽기순번> <기존선언> <새정수>\n"
         "  omnis wrap-call <패키지> <기준판본> <새패키지> <호출문장> <명령위치> <원래함수> <적용할함수> [값선언 ...]\n"
         "  omnis guard-function <패키지> <기준판본> <새패키지> <정정함수번호또는UUID> <새함수이름>\n"
         "  omnis replace-task-int <패키지> <기준판본> <새패키지> <문장ID> <명령위치> <함수ID> <입력ID> <기존정수> <새정수>\n"
         "  omnis replace-arg-int <패키지> <기준판본> <새패키지> <문장> <호출순번> <입력선언> <기존정수> <새정수>\n"
         "  omnis replace-ref <패키지> <기준판본> <새패키지> <문장> <읽기순번> <기존선언> <새선언>\n"
         "  omnis impact <파일> <구조번호 또는 UUID>  (직접 참조와 영향 범위)\n"
         "  omnis patch <패키지> <기준 판본> <새 패키지> <UUID> <속성> <새 값> [UUID 속성 값 ...]\n"
         "  omnis edit <패키지> <기준 판본> <새 패키지> <변경> [변경 ...]\n"
         "    move 문장 위치 기준문장 | insert 조각.omni 위치 기준문장 | remove 문장\n"
         "    위치는 before(앞), after(뒤), first(첫 자식), last(마지막 자식)\n"
         "    wrap 첫문장 끝문장 반복머리.omni  (선택 구간을 반복 본문으로 묶기)\n"
         "    최상위 선언 추가는 insert 조각.omni last roots\n"
         "  show, impact, edit 끝에 --dense를 붙이면 빈칸 없이 매긴 구조번호를 사용합니다.\n"
         "  show, unpack에 --lang ko|en|both 및 --compact 또는 --explicit을 붙일 수 있습니다.\n"
         "  omnis --version\n"
         "기본 시작 함수: main 또는 주함수 (둘 다 있으면 이름을 지정하세요).\n"
         "지원 범위와 임시 제한은 README.md를 확인하세요.");
}
