/* Seed services for the Omnis expression compiler. The seed expression
   lowerer is excluded from this translation unit. Statement lowering,
   type/name contracts, OBC checks and atomic publication are shared. */
#define OMNIS_BOOTSTRAP_EXPR 1
#define wmain seed_main
#include "bootstrap/portable/gates_seed.h"
#undef wmain

/* One immutable command per generator event. The generator releases its
   strings and index array at the end of a call. Own both in the same
   allocation as the command so a saved scan never borrows VM storage. */
typedef struct PlanCommand PlanCommand;
struct PlanCommand {
    PlanCommand *next;
    const char *op,*word;
    int count,indices[];
};

/* The page directory is cleared at the existing document boundaries.
   Sparse pages belong to the build arena, not to the AST or runtime image. */
enum { PLAN_PAGE=256, PLAN_PAGES=OM_ORIGIN_LIMIT/PLAN_PAGE };
_Static_assert(PLAN_PAGES*PLAN_PAGE==OM_ORIGIN_LIMIT,"plan page range");
static PlanCommand **programs[PLAN_PAGES];
static PlanCommand **plan_slot(PlanCommand ***pages,int index) {
    if(index<0||index>=node_count||index>=OM_ORIGIN_LIMIT)
        om_fail("E_LOWER_PROFILE","계획의 원문 위치가 문서 범위를 벗어났습니다.");
    PlanCommand **page=pages[index/PLAN_PAGE];
    if(!page) pages[index/PLAN_PAGE]=page=om_alloc(PLAN_PAGE*sizeof(*page));
    return page+index%PLAN_PAGE;
}
#define OM_PLAN_AT(table,index) (*plan_slot((table),(index)))

typedef const PlanCommand ExprPlanRow;
#include "../ir/expr_plan.inc"

static PlanCommand *plan_command(const char *op,const int *indices,int count,const char *word) {
    require_plan(count>=0 && count<=(word?128:3));
    size_t args=(size_t)count*sizeof(int),name=strlen(op)+1,spelling=word?strlen(word)+1:0;
    if(name>SIZE_MAX-sizeof(PlanCommand)-args || spelling>SIZE_MAX-sizeof(PlanCommand)-args-name)
        om_fail("E_RESOURCE","생성 명령의 크기가 한도를 넘습니다.");
    PlanCommand *cmd=om_alloc(sizeof(*cmd)+args+name+spelling);
    cmd->count=count;
    if(count) memcpy(cmd->indices,indices,args);
    char *text=(char *)(cmd->indices+count);
    cmd->op=memcpy(text,op,name);
    if(word) cmd->word=memcpy(text+name,word,spelling);
    return cmd;
}

static ExprPlanRow *first_expr_row(Node *n) {
    const PlanCommand *schedule=OM_PLAN_AT(programs,n->document_index);
    require_plan(schedule!=NULL);
    return schedule;
}
static ExprPlanStep read_expr_step(Expr *root,ExprPlanRow *cmd) {
    require_plan(cmd->word && cmd->count<=128);
    for(int i=0;i<cmd->count;++i) {
        require_plan(cmd->indices[i]>=0);
        root=operand(implicit_fixed(root)?root->left:root,cmd->indices[i]);
    }
    return (ExprPlanStep){root,cmd->op,cmd->word};
}
/* The current generator can send the unqualified unknown literal as a
   name. Only the already-bound logic value may be read as a constant. */
static int plan_name_is_constant(Expr *e) {
    return e->kind==EX_VALUE && e->keyword_candidate &&
           !e->ref.id && e->name && variant_word(canonical(e->name))==V_UNCONFIRMED &&
           e->value.type==TY_LOGIC && e->value.boolean==LOGIC_UNKNOWN;
}

#ifdef OMNIS_BOOTSTRAP_FLOW
#include "flow_link.inc"
#endif
#ifdef OMNIS_BOOTSTRAP_BIND
static void nullable_text(const char *s) { if(s) print_core_string(s); else fputs("null",stdout); }
typedef struct { Node *statement; int index,emitted; } CallView;

static int identified_type(Type t) {
    if(types[t].family==F_RECORD) return record_decls[t]->id!=NULL;
    if(types[t].family==F_PLAIN) return 1;
    return identified_type(types[t].first) && identified_type(types[t].second);
}
static void call_type(Buffer *out,Type t) {
    json_string(out,types[t].spelling);
    if(has_record_type(t) && identified_type(t)) {
        append(out,",\"canonicalType\":"); write_type(out,t);
    }
}
static void print_operator(Expr *e,void *context) {
    if(e->kind!=EX_BINARY && e->kind!=EX_UNARY && e->kind!=EX_STRUCTURE_EQUAL &&
       !(width_contracts && e->kind==EX_FIXED)) return;
    CallView *view=context;
    int index=view->index++;
    Allocation *before=allocations; size_t bytes=allocated;
    Buffer row={0};
    Node *owner=view->statement;
    while(owner->parent) owner=owner->parent;
    append(&row,"{\"function\":"); write_location(&row,owner,1);
    append(&row,",\"statement\":"); write_location(&row,view->statement,1);
    write_flow_index(&row,"index",index);
    append(&row,",\"op\":"); json_string(&row,operator_word(e));
    append(&row,",\"operands\":[{\"type\":"); call_type(&row,e->left->type);
    if(e->right) { append(&row,"},{\"type\":"); call_type(&row,e->right->type); }
    append(&row,"}],\"type\":"); call_type(&row,e->type); append(&row,"}");
    if(view->emitted++) putchar(',');
    fputs(row.data,stdout); release_since(before,bytes);
}
static int print_checked_view(int packed,const char *selector,const char *source,const char *field,
                              void (*visit)(Expr *,void *)) {
    Node *selected=NULL;
    if(selector) {
        for(int i=0;i<node_count;++i) {
            Node *n=nodes[i];
            if((!packed && !n->unit && equal(n->path_text,selector)) ||
               ((packed||active_lock) && n->id && equal(n->id,selector))) { selected=n; break; }
        }
        if(!selected) om_fail("E_VIEW",packed?"이 판본에 문장 고정 주소가 없습니다.":"원문에 문장 번호가 없습니다.");
    }
    fputs("{\"revision\":",stdout); nullable_text(loaded_revision);
    if(active_lock) {
        Buffer origins={0};
        append(&origins,",\"lockSha256\":"); json_string(&origins,revision_hash(active_lock->text,strlen(active_lock->text)));
        write_link_units(&origins,active_lock,source); fputs(origins.data,stdout);
    }
    putchar(','); print_core_string(field); fputs(":[",stdout);
    CallView view={0};
    for(int i=0;i<node_count;++i) if(!selected||nodes[i]==selected) {
        view.statement=nodes[i]; view.index=0;
        visit_expressions(nodes[i]->expr,visit,&view);
    }
    puts("]}"); return fflush(stdout)==EOF;
}
#endif

#ifdef OMNIS_BOOTSTRAP_BIND
static Buffer build_output(const char *input,const char *output,int circuit,int rv64,const char *entry,Net **net) {
    if(circuit) {
        int fn=find_callable(entry);
        *net=compile_net(fn);
        return net_hdl(*net,&core_functions[fn]);
    }
    if(rv64) {
        unsigned prefix=!output||rv_elf_name(output)?RV_ELF:0;
        RvEmit machine=rv_emit_entry(find_entry(*entry?entry:NULL),prefix,rv64-1);
        return (Buffer){.data=(char *)machine.file,.length=machine.file_size};
    }
    return encode_obc(input);
}
#endif
#ifdef OMNIS_BOOTSTRAP_NATIVE
#include "standalone.inc"
#endif

/* The historical JSON linker and --sites driver belong to
   bootstrap/lower/expr_link.c. This compiler always has a generator. */
int wmain(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) {
        puts("omnis-build build 원본 새파일 [--circuit 함수 | --rv64 [함수] [--exact | --exact-small | --exact-opt]] [--lock 잠금 --library 패키지 [--recheck-libraries] [--expect-inputs candidateInputKey]]\n"
             "                  [--generator 생성기.obc] [--checker 검사기.obc] [--stats] [--explain-results] [--review-tasks | --reject-dropped] [--task-entry 함수]\n"
             "omnis-build run 원본.omni|꾸러미.ons|실행파일.obc [함수] [--task-quantum 차례당명령수] [--arg 값 ...]\n"
             "omnis-build trace-tasks 원본.omni|꾸러미.ons|실행파일.obc [--turns] [함수] [--task-quantum 차례당명령수] [실행 옵션]\n"
             "omnis-build fold-file 프로그램 시작 누적 완료 --read-file 파일 [--arg 값 ...] [--require-ok] [--usage] [--unbox-inputs] [--pace-bytes 초당바이트] [--gc-growth-bytes 바이트] [--yield-every 조각수] [--lower-priority] [--trace-progress]\n"
             "  --unbox-inputs는 검증한 .obc의 입력 묶음에만 적용합니다. --usage로 생략한 횟수를 확인합니다.\n"
             "omnis-build fold-files 실행파일.obc 시작 누적 완료 --read-file 파일 ... --write-text 새파일\n"
             "omnis-build fold-rows 실행파일.obc 시작 누적 완료 --read-file 표 [--arg 값 ...] [--tsv] [--row-bytes 수] [--require-ok] [--usage | --review-rows]\n"
             "omnis-build check-tasks 실행파일.obc [시작 함수]\n"
             "omnis-build audit-tasks 실행파일.obc [--events] [--responsibility] [--require-read] [함수] [실행 옵션]\n"
             "omnis-build audit-tasks 실행파일.obc (--review [--stream] | --usage) 함수 [--arg 값 ...] [--task-quantum 수] [--channel-bytes 수]\n"
             "omnis-build audit-tasks 실행파일.obc (--review-files [--stream] | --usage-files) 함수 [--arg 값 | --read-file 파일]... [--chunk-bytes 예산] [실행 옵션]\n"
             "omnis-build review-upgrade 후보.ons [선언ID] --consumer 이름 잠금 원본 [--source 추가원문 ...] 라이브러리... [--consumer ...]\n"
             "  build와 check-target에서 --expect-inputs에 해당 앱의 candidateInputKey를 지정하면 원문과 후보 잠금 정보를 확인합니다.\n"
             "  check-target 첫원문 [--source 추가원문 ...] --json --edit-view로 앱의 문장·자료형·효과를 조회합니다.\n"
             "  --input-sites를 함께 지정하면 앱 함수의 호출과 입력을 바꿀 때 필요한 바이트 위치를 표시합니다.");
        puts("omnis-build review-readers 원본 [함수 구조번호 또는 고정ID]\n"
             "omnis-build review-readers-linked 함수 잠금 소비자 라이브러리...\n"
             "omnis-build trace-files 실행파일.obc [--effects] [함수] [--read-file 파일 | --arg 값]...\n"
             "omnis-build effects 원본 함수 [--summary | --route 연산 맥락 | --sites 연산 맥락]\n"
             "omnis-build effects-linked 함수 잠금 소비자 라이브러리... [효과 조회 옵션]\n"
               "omnis-build check 실행파일.obc\nomnis-build inspect-rv64 파일.elf\nomnis-build run-rv64 파일.elf|파일.bin [--stats]\n"
               "omnis-build map-rv64 원본 [시작함수] [--exact | --exact-small | --exact-opt] [--lock 잠금 --library 패키지]\n"
               "omnis-build profile-rv64 파일.elf|파일.bin 원본 [시작함수] [연산 옵션] [--lock 잠금 --library 패키지]\nomnis-build verify-rv64 파일.elf|파일.bin 원본 [시작함수] [--exact | --exact-small | --exact-opt] [--lock 잠금 --library 패키지] [--stats]\n"
               "omnis-build pack 새패키지 원본 [원본 ...]\nomnis-build show 패키지 [문장] [--lang ko|en|both]\n"
               "omnis-build locate 원본 [--declaration | --tokens | --type | --expr-types | --fields | --field 속성] [문장번호|고정ID ...] [--expect-sha256 파일지문]\n"
               "omnis-build inputs 패키지 함수 [--module 소속] [--input 입력] [--via 경로] [--paths] [--expect-revision 판본]\n"
               "omnis-build operators 원본\nomnis-build referrers 패키지 판본 고정ID [고정ID ...]\n"
               "omnis-build impact 패키지 판본 고정ID [[--summary] [--read 순번] | --why 도착ID]\n"
               "omnis-build read-refs 패키지 문장\n"
               "omnis-build review-results 패키지 판본\n"
               "omnis-build uses-of 패키지 판본 [--copies | --field 칸ID] 대입문장ID [대입문장ID ...]\n"
               "omnis-build find-reads 패키지 판본 호출자 field|input 소유자 이름 [--module 호출자소속] [--owner-module 소유자소속] [--list] [--choice 0부터]\n"
               "  같은 판본에서 더 찾으려면 --and 뒤에 호출자부터 반복");
        puts("omnis-build edit-members|verify-members 원본 판본 후보 호출자 field|input 소유자 이름 기존값이름 ref|int 새ID또는정수\n"
               "  [--module 호출자소속] [--owner-module 소유자소속] [--from-id 기존ID] [--and 호출자 ...] (검증만 --stats)\n"
               "  칸을 찾거나 바꿀 때 생성과 복사를 구별하려면 --form record 또는 --form copy\n"
               "  생성·복사·호출 결과를 직접 받는 상수 또는 변수를 지정하려면 --into 이름\n"
               "  --into와 함께 조회 전용 --writes, --branches, --history 또는 --uses, 조회·수정용 [--write init|set] [--site-id 문장ID]\n"
               "omnis-build verify-read 원본 판본 후보 문장ID 순번 기존ID ref|int 새ID또는정수\n"
               "omnis-build edit-reads 원본 판본 새후보 문장ID 순번 기존ID ref|int 새ID또는정수 [...]\n"
               "omnis-build verify-reads 원본 판본 후보 문장ID 순번 기존ID ref|int 새ID또는정수 [...] [--stats]\n"
               "  여러 변경은 모두 원본 순번 기준. 직전 문장ID나 기존ID를 반복하려면 = 사용\n"
               "omnis-build diff-args 이전 이전판본 현재 현재판본\n"
               "omnis-build plan-undo 이전 이전판본 현재 현재판본 목록확인값 번호 [번호 ...]\n"
               "omnis-build undo-args|verify-undo 이전 이전판본 현재 현재판본 목록확인값 후보 복구확인값 번호 [번호 ...]\n"
               "omnis-build arg-sites 패키지 판본 문장\n"
               "omnis-build plan-args 패키지 판본 문장 왼쪽|오른쪽 순번 입력 종류 기존값 새값 [...]\n"
               "omnis-build edit-args|verify-args 패키지 판본 후보 확인값 문장 방향 순번 입력 종류 기존값 새값 [...]\n"
               "  호출은 바깥부터 1번, 입력은 이름 또는 @고정ID. 종류는 정수, 글자, 판정. 해당 위치의 모든 실행에 적용\n"
               "omnis-build replace-task-int 패키지 판본 새후보 문장ID 명령위치 함수ID 입력ID 기존정수 새정수\n"
               "omnis-build replace-read-int 패키지 판본 새패키지 문장 순번 기존선언 정수\n"
               "omnis-build replace-ref 패키지 판본 새패키지 문장 순번 기존선언 새선언\n"
               "omnis-build edit 패키지 판본 새패키지 (move 문장 위치 기준 | insert 조각 위치 기준 | remove 문장 | wrap 시작 끝 반복머리) ... [--dense]\n"
               "omnis-build run-revisions 함수 원본 [다음판본 ...] (각 판본의 결과와 재사용 함수 수)\n"
               "omnis-build patch 패키지 판본 새패키지 고정ID 속성 값 [고정ID 속성 값 ...]");
        return 0;
    }
    if(argc>1 && !wcscmp(argv[1],L"check-target")) return target_check_command(argc,argv);
    if(argc>1 && (!wcscmp(argv[1],L"build")||!wcscmp(argv[1],L"map-rv64")||
                  !wcscmp(argv[1],L"verify-rv64")||!wcscmp(argv[1],L"explain-rv64")||
                  !wcscmp(argv[1],L"profile-rv64"))) return standalone_build(argc,argv);
    int image_review=argc>=3 && (!wcscmp(argv[1],L"audit-tasks")||!wcscmp(argv[1],L"check-tasks")||
                                  !wcscmp(argv[1],L"trace-files"));
    if(image_review || (argc>=4 && !wcscmp(argv[1],L"effects")) || (argc>=5 && !wcscmp(argv[1],L"effects-linked")) ||
       (argc>=4 && !wcscmp(argv[1],L"review-upgrade")) ||
       ((argc==3||argc==4) && !wcscmp(argv[1],L"review-readers")) ||
       (argc>=6 && !wcscmp(argv[1],L"review-readers-linked"))) {
        if(image_review) {
            const wchar_t *ext=wcsrchr(argv[2],L'.');
            if(!ext || _wcsicmp(ext,L".obc")) om_fail("E_ARGUMENT","작업 검토와 파일 추적에는 빌드한 .obc 파일을 지정하세요.");
            /* OBC is already compiled. Keep the verified binding contracts;
               the source generator is unused on this route. */
            om_source_open(sibling_image(L"contracts.obc"),0);
            return seed_main(argc,argv);
        }
        open_standalone_checker(NULL,NULL);
        return seed_main(argc,argv);
    }
      if(argc>=3 && !wcscmp(argv[1],L"locate")) return standalone_locate(argc,argv);
      if(argc>=4 && !wcscmp(argv[1],L"inputs")) return standalone_inputs(argc,argv);
      if(argc==3 && !wcscmp(argv[1],L"operators")) return standalone_operators(utf8(argv[2]));
      if(argc>=5 && !wcscmp(argv[1],L"referrers")) return standalone_referrers(argc,argv);
      if(argc>=5 && !wcscmp(argv[1],L"impact")) return standalone_impact(argc,argv);
      if(argc==4 && !wcscmp(argv[1],L"read-refs")) return om_run_image(argc,argv);
      if(!wcscmp(argv[1],L"find-reads")) return standalone_find_reads(argc,argv);
      if(!wcscmp(argv[1],L"review-results")) return standalone_review_results(argc,argv);
      if(!wcscmp(argv[1],L"uses-of")) return standalone_uses(argc,argv);
      if(argc==10 && !wcscmp(argv[1],L"verify-read")) return standalone_read_changes(argc,argv,0,1,0);
      if(!wcscmp(argv[1],L"verify-reads")) return standalone_read_changes(argc,argv,0,0,0);
      if(!wcscmp(argv[1],L"edit-reads")) return standalone_read_changes(argc,argv,1,0,0);
      if(!wcscmp(argv[1],L"verify-members")) return standalone_read_changes(argc,argv,0,0,1);
      if(!wcscmp(argv[1],L"edit-members")) return standalone_read_changes(argc,argv,1,0,1);
      if(!wcscmp(argv[1],L"diff-args")) return standalone_restore(argc,argv,RESTORE_LIST);
      if(!wcscmp(argv[1],L"plan-undo")) return standalone_restore(argc,argv,RESTORE_PLAN);
      if(!wcscmp(argv[1],L"undo-args")) return standalone_restore(argc,argv,RESTORE_EDIT);
      if(!wcscmp(argv[1],L"verify-undo")) return standalone_restore(argc,argv,RESTORE_VERIFY);
      if(!wcscmp(argv[1],L"arg-sites")) return standalone_arguments(argc,argv,ARG_LIST);
      if(!wcscmp(argv[1],L"plan-args")) return standalone_arguments(argc,argv,ARG_PLAN);
      if(!wcscmp(argv[1],L"edit-args")) return standalone_arguments(argc,argv,ARG_EDIT);
      if(!wcscmp(argv[1],L"verify-args")) return standalone_arguments(argc,argv,ARG_VERIFY);
      if(argc==11 && !wcscmp(argv[1],L"replace-task-int")) return om_run_image(argc,argv);
      if(argc==9 && (!wcscmp(argv[1],L"replace-ref") || !wcscmp(argv[1],L"replace-read-int"))) return om_run_image(argc,argv);
      if(argc>=7 && !wcscmp(argv[1],L"edit")) return om_run_image(argc,argv);
      if(argc>=4 && !wcscmp(argv[1],L"run-revisions")) return om_run_image(argc,argv);
      if(argc>=4 && !wcscmp(argv[1],L"pack")) return om_run_image(argc,argv);
      if(argc>=3 && !wcscmp(argv[1],L"show")) return om_run_image(argc,argv);
      if(argc>=8 && (argc-5)%3==0 && !wcscmp(argv[1],L"patch")) return om_run_image(argc,argv);
    if(argc==2 && !wcscmp(argv[1],L"--version")) { puts("omnis-build/1"); return 0; }
    DriverKind driver=argc>=2?file_driver(argv[1]):DRIVER_NONE;
    if(driver==DRIVER_FILE) return om_run_image(argc,argv);
    if(argc>=3 && (!wcscmp(argv[1],L"run") || !wcscmp(argv[1],L"trace-tasks") || !wcscmp(argv[1],L"check") || driver==DRIVER_ROWS || driver==DRIVER_FILES)) {
        const wchar_t *extension=wcsrchr(argv[2],L'.');
        if(!extension || _wcsicmp(extension,L".obc"))
            om_fail("E_ARGUMENT","실행이나 검사에는 빌드한 .obc 파일을 지정하세요.");
        return om_run_image(argc,argv);
    }
    if(argc==3 && !wcscmp(argv[1],L"run-rv64")) return om_run_image(argc,argv);
    if(argc==4 && !wcscmp(argv[1],L"run-rv64") && !wcscmp(argv[3],L"--stats")) return om_run_image(argc,argv);
    om_fail("E_ARGUMENT","사용 가능한 명령은 omnis-build --help 로 확인하세요.");
}
