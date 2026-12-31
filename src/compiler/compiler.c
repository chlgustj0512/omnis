#include "diagnostic_state.h"
#define OM_LINKED_VALUE 1
#include "bootstrap/portable/board.c"
#undef wmain

static void gate_report(Net *n,Buffer h) {
    const char *actions[]={"constant","forward","cancelInversion","reuse","create","expand"};
    const char *names[]={"and","or","xor","mux"};
    printf("{\"format\":\"omnis-gates/1\",\"states\":%d,\"rulesSha256\":\"%s\",",
           n->four_state?4:2,gate_rules_sha);
    printf("\"sha256\":\"%s\",\"live\":%d,\"groups\":[",revision_hash(h.data,h.length),n->live);
    int first=1;
    for(int j=0;j<4;j++) for(int k=0;k<G_ACTIONS;k++) {
        GateExample *g=&gate_examples[j][k];
        if(!g->count) continue;
        printf("%s{\"op\":\"%s\",\"action\":\"%s\",\"count\":%d,\"first\":{\"inputs\":[",
               first?"":",",names[j],actions[k],g->count);
        if(j==3) printf("%d,",g->s);
        printf("%d,%d],\"pin\":%d,\"used\":%s,\"origin\":",g->a,g->b,g->pin,
               n->gates[g->pin].live?"true":"false");
        if(g->at && g->at->source) {
            printf("{\"unit\":%d,",g->at->source->unit);
            print_origin(g->at->source,g->at->line);
            putchar('}');
        } else fputs("null",stdout);
        fputs("}}",stdout);
        first=0;
    }
    puts("]}");
}
static void gate_table(void) {
    printf("{\"format\":\"omnis-gate-plan/1\",\"rulesSha256\":\"%s\",\"words\":[",gate_rules_sha);
    for(int i=0;i<G_ROWS;i++) {
        fputs(i?",[":"[",stdout);
        for(int j=0;j<gate_widths[i];j++) printf("%s%u",j?",":"",(unsigned)gate_words[i][j]);
        putchar(']');
    }
    puts("]}");
}
#include "doctor.inc"
#include "scalar.inc"
#include "revision.inc"
#include "compare.inc"
#include "examples.inc"
#include "roles.inc"
#include "diagnostic.inc"
#include "value_sources.inc"
#include "memory_cli.inc"
#include "front/blocks.inc"
#include "front/board_runs.inc"
#include "front/entry_contract.inc"
#include "front/app_readers.inc"
#include "front/read_source.inc"
int wmain(int argc,wchar_t **argv) {
    int checked=om_startup(argc,argv);
    if(checked>=0) return checked;
    om_memory_cli(&argc,argv);
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) {
        puts("omnis check-target 원본 --rv64-virt [빌드 옵션] --fault faultKey \"기기 오류 한 줄\" [--json]");
        puts("omnis check-target 원본 [--rv64 [함수] [--exact | --exact-small | --exact-opt] | --rv64-virt [함수] | --circuit 함수] [빌드 옵션] [--json]");
        puts("omnis build 첫원문 새파일.obc --source 추가원문 ... [--lock 잠금 --library 패키지 ...]\nomnis check-target 첫원문 --source 추가원문 ... [--lock 잠금 --library 패키지 ...] [--json]");
        puts(RV_RUNS_USAGE);
        puts(IMAGE_RUNS_USAGE);
        puts("omnis build 파일.obc 새파일.elf --from-obc --rv64 [함수] [--exact | --exact-small | --exact-opt]");
        puts("omnis check-target 파일.obc --from-obc --rv64 [함수] [--json]");
        puts(OM_ENTRY_USAGE);
        puts("omnis run|go|trace-tasks 첫원문.omni [함수] --source 추가원문 ... [--lock 잠금 --library 패키지 ...] [--expect-inputs inputKey] [실행 옵션]");
        puts("omnis build --inputs 입력목록 새파일.obc [빌드 옵션]\nomnis check-target --inputs 입력목록 [--json]\nomnis run|go|trace-tasks --inputs 입력목록 [함수] [실행 옵션]");
        puts(OM_READERS_USAGE);
        puts(OM_READ_SOURCE_USAGE);
        puts(OM_LINKED_VALUE_USAGE);
        puts("omnis build 앱 새파일.obc --lock 잠금 --library 패키지 --linked-value 함수 값이름|반환[.칸] ...");
        puts("omnis check-driver 프로그램 (fold-file | fold-files | fold-rows | plan-stream | save-stream | verify-stream) 시작 처리 완료 [--arg 값 ...] [--json]");
        puts("omnis check-driver 프로그램.obc (plan-stream | save-stream | verify-stream) --result 함수 [--arg 값 ...] [--json]");
        puts("omnis check-driver 프로그램.obc (plan-stream | save-stream | verify-stream) (--csv | --tsv) 시작 처리 완료 [--arg 값 ...] [--json]");
        puts("omnis plan-stream|save-stream|verify-stream 프로그램.obc (--csv | --tsv) 시작 처리 완료 --read-file 표 --out 새파일 [--expect 확인표] [--arg 값 ...]");
        puts("omnis plan-stream|save-stream|verify-stream 프로그램.obc 시작 변환 완료 --read-file 원본 [--read-file 원본 ...] [--out 새파일 --expect 확인표] [--arg 값 ...]\n"
             "omnis plan-stream|save-stream|verify-stream 프로그램.obc --result 함수 --out 새파일 [--expect 확인표] [--arg 값 ...]\n"
             "  일반 조각은 같은 길이, 선택 조각은 1번부터 원본을 지정해 읽습니다.\n"
             "  plan-stream의 조각·표 변환은 --read-file 원본 뒤에 --review-stream [--usage]로 편집 비교 (출력 파일·확인표 없음)\n"
             "  조각 처리의 plan-stream에서는 --read-file 대신 --read-exact 실제경로로 열린 파일의 위치 대조");
        puts(OM_BLOCK_USAGE);
    }
    if(argc>=2 && (!wcscmp(argv[1],L"check-driver") || stream_driver(file_driver(argv[1]))))
        return om_run_image(argc,argv);
    if(argc>=2 && !wcscmp(argv[1],L"read-source")) return read_source_command(argc,argv);
    if(argc>=2 && !wcscmp(argv[1],L"value-linked")) return om_linked_value(argc,argv);
    if(argc>=2 && !wcscmp(argv[1],L"entry-contract")) return om_entry_contract(argc,argv);
    if(argc>=3 && !wcscmp(argv[1],L"review-readers") &&
       (!wcscmp(argv[2],L"--inputs")||argc>4||(argc==4&&!wcsncmp(argv[3],L"--",2))))
        return app_reader_review(argc,argv);
    if(argc>=3 && !wcscmp(argv[2],L"--inputs") &&
       (!wcscmp(argv[1],L"run")||!wcscmp(argv[1],L"trace-tasks"))) {
        SetConsoleOutputCP(CP_UTF8);
        return portable_go(argc,argv);
    }
    if(argc>=3 && !wcscmp(argv[1],L"trace-tasks")) {
        const wchar_t *ext=wcsrchr(argv[2],L'.');
        if(ext&&(!_wcsicmp(ext,L".omni")||!_wcsicmp(ext,L".ons"))) {
            SetConsoleOutputCP(CP_UTF8);
            return portable_go(argc,argv);
        }
    }
    if(argc>=2 && !wcscmp(argv[1],L"run-images")) return om_run_image(argc,argv);
    if(argc>=2 && !wcscmp(argv[1],L"run-blocks")) return om_run_blocks(argc,argv);
    if(argc>=2 && !wcscmp(argv[1],L"inspect-region")) return om_region_inspect(argc,argv);
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) puts("omnis build 원본 새파일.elf --rv64-virt [함수] [--uart-block 바이트수] [--stats]\nomnis build 원본 새파일.elf --rv64-virt (--task 함수 | --file-in 파일함수 | --disk-in 파일함수 | --uart-in 입력함수 | --uart-out 출력함수 | --uart-io 입출력함수) ... [--slice-us 마이크로초] [--list-reserve 칸수] [--trace-switches] [--stats]\nomnis inspect-region 실행파일.obc 함수 [--expect 파일지문]\nomnis build 원본 새파일.obc [--require-region 함수 ...]\nomnis run-many 파일.obc [--expect 파일지문] [--usage] --region --case 함수 [--arg 값 ...]");
    int sources=value_sources_command(argc,argv); if(sources>=0) return sources;
    int diag=diagnostic_command(argc,argv); if(diag>=0) return diag;
    int roles=roles_command(argc,argv); if(roles>=0) return roles;
    int examples=examples_command(argc,argv); if(examples>=0) return examples;
    int compared=compare_command(argc,argv); if(compared>=0) return compared;
    int revisionStatus=revision_command(argc,argv); if(revisionStatus>=0) return revisionStatus;
    int scalarStatus=scalar_command(argc,argv); if(scalarStatus>=0) return scalarStatus;
    if(argc>=2 && !wcscmp(argv[1],L"profile-rv64")) {
        if(argc<4 || !*argv[2] || !*argv[3] || !wcsncmp(argv[2],L"--",2) || !wcsncmp(argv[3],L"--",2)) {
            SetConsoleOutputCP(CP_UTF8);
            om_fail("E_ARGUMENT","profile-rv64 파일 원본 [함수]를 지정하세요.");
        }
        rv_profile=1;
        argv[1]=L"verify-rv64";
        return previous_board_main(argc,argv);
    }
    int inspect=argc==3 && !wcscmp(argv[1],L"inspect-rv64");
    int board=argc>=3 && !wcscmp(argv[1],L"run-rv64");
    int single=board && (argc==3 || (argc==4 && !wcscmp(argv[3],L"--stats")));
    int together=board && !single && !wcscmp(argv[2],L"--slice-instructions");
    if(inspect || single || together) {
        SetConsoleOutputCP(CP_UTF8);
        atexit(cleanup);
        int result=together?rv_run_group(argc,argv):inspect?rv_inspect_image(utf8(argv[2])):
                   rv_run(utf8(argv[2]),argc==4,NULL,NULL,0);
        if(ferror(stdout)||fflush(stdout)) om_fail("E_IO","보드 결과를 출력하지 못했습니다.");
        return result;
    }
    if(argc>=2 && !wcscmp(argv[1],L"explain-rv64")) {
        if(argc<3 || !(argc=rv_show_args(argc,argv))) {
            SetConsoleOutputCP(CP_UTF8);
            om_fail("E_RV_PAGE","explain-rv64 [--page 페이지] 원본 [함수]를 확인하세요.");
        }
        return previous_board_main(argc,argv);
    }
    int show=argc>=2 && (!wcscmp(argv[1],L"explain-circuit") || !wcscmp(argv[1],L"explain-clock"));
    int trace=argc>=2 && (!wcscmp(argv[1],L"trace-circuit") || !wcscmp(argv[1],L"trace-clock"));
    if(argc>=2 && (show||trace||!wcscmp(argv[1],L"gate-plan"))) {
        SetConsoleOutputCP(CP_UTF8);
        atexit(cleanup);
        if(!show&&!trace) {
            if(argc!=2) om_fail("E_ARGUMENT","gate-plan에는 인자가 필요 없습니다.");
            gate_table();
        } else {
            if(argc<4 || (show && (!*argv[2] || !*argv[3] || !wcsncmp(argv[2],L"--",2) || !wcsncmp(argv[3],L"--",2))))
                om_fail("E_ARGUMENT","회로를 추적하려면 원본과 함수 또는 설정을 지정하세요.");
            board_source(argc,argv,4);
            gate_explaining=show;
            Net *net;
            CoreFunction *f;
            ClockDesign d,*clocked=NULL;
            if(!wcscmp(argv[1],L"trace-clock") || !wcscmp(argv[1],L"explain-clock")) {
                d=board_clock(utf8(argv[3]));
                net=d.net; f=d.step; clocked=&d;
            } else {
                int entry=find_callable(utf8(argv[3]));
                net=compile_net(entry); f=&core_functions[entry];
            }
            Buffer h=logic_generate(net,f,clocked,trace);
            if(show) gate_report(net,h);
        }
        if(ferror(stdout)||fflush(stdout)) om_fail("E_IO","회로 원문 대조 결과를 출력하지 못했습니다.");
        return 0;
    }
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) {
        SetConsoleOutputCP(CP_UTF8);
        puts("omnis trace-circuit 원본 함수 | trace-clock 원본 설정.clock [--lock 잠금 --library 꾸러미 ...]");
        puts("omnis explain-circuit 원본 함수 | explain-clock 원본 설정.clock [--lock 잠금 --library 꾸러미 ...] | gate-plan");
    }
    return previous_board_main(argc,argv);
}
