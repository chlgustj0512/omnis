/* Portable command entry point. The frozen comparison build remains independently reproducible. */
#define OMNIS_BOOTSTRAP_FLOW 1
#define OMNIS_BOOTSTRAP_BIND 1
#define OMNIS_BOOTSTRAP_NATIVE 1
#include "embedded.h"
#if defined(OMNIS_SOURCE_COMPILER)
#include "compiler/expr_link.c"
#elif defined(OMNIS_ARCHIVED_LINK)
#include "stage/bootstrap/lower/expr_link.c"
#else
#include "../lower/expr_link.c"
#endif
#undef wmain
#include "go.inc"
#define wmain legacy_omnis_main
#include "renew.inc"
#undef wmain
#include "units.inc"
#include "goals.inc"
#include "equivalence.inc"
#include "quantities.inc"
#include "project_units.inc"
#include "successor.inc"
#include "batch.inc"
#include "spans.inc"
#include "contrast.inc"
#include "board.inc"
#ifdef OMNIS_WIRING_BOARD
#define wmain previous_board_main
#endif

int wmain(int argc,wchar_t **argv) {
    if(argc>=2) {
        SetConsoleOutputCP(CP_UTF8);
        for(size_t i=0;i<sizeof(board_commands)/sizeof(*board_commands);i++) {
            if(wcscmp(argv[1],board_commands[i].name)) continue;
            atexit(cleanup);
            return board_cli(&board_commands[i],argc,argv);
        }
        if(!wcscmp(argv[1],L"unpack")) {
            if(argc<4) om_fail("E_ARGUMENT","omnis unpack 꾸러미 새원본 [--lang ko|en|both] [--compact|--explicit]");
            return om_run_image(argc,argv);
        }
        /* Keep the verified image reader for .obc. A source file takes the
           same compile-in-memory route as go, including its input checks. */
        if(argc>=3&&!wcscmp(argv[1],L"run")) {
            const wchar_t *ext=wcsrchr(argv[2],L'.');
            if(ext&&(!_wcsicmp(ext,L".omni")||!_wcsicmp(ext,L".ons"))) return portable_go(argc,argv);
        }
        static const struct { const wchar_t *name; int (*run)(int,wchar_t **); } simple[]={
            {L"contrast",portable_contrast}, {L"spans",portable_spans},
            {L"run-many",portable_batch}, {L"quantities",portable_quantities},
            {L"project-units",portable_project_units}, {L"compare-literals",portable_comparison},
            {L"units",portable_units}
        };
        for(size_t i=0;i<sizeof(simple)/sizeof(*simple);i++) {
            if(wcscmp(argv[1],simple[i].name)) continue;
            atexit(cleanup);
            return simple[i].run(argc,argv);
        }
        if(!wcscmp(argv[1],L"preview-linked")||!wcscmp(argv[1],L"save-linked")) {
            atexit(cleanup);
            return portable_successor(argc,argv,!wcscmp(argv[1],L"save-linked"));
        }
        int list=!wcscmp(argv[1],L"goals")||!wcscmp(argv[1],L"find-goals");
        int write=!wcscmp(argv[1],L"save-goals");
        if(list||write||!wcscmp(argv[1],L"preview-goals")) {
            atexit(cleanup);
            return portable_goals(argc,argv,list?PROJECT_LIST:write?PROJECT_WRITE:PROJECT_PLAN,!wcscmp(argv[1],L"find-goals"));
        }
    }
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) {
        SetConsoleOutputCP(CP_UTF8);
        puts("omnis netlist 원본 함수 | sim-circuit 원본 함수 [0b입력 ...]\n"
             "omnis build-circuit 원본 함수 새파일.v | verify-circuit 원본 함수 파일.v\n"
             "omnis map-clock 원본 설정.clock | sim-clock 원본 설정.clock 입력.wave\n"
             "omnis build-clock 원본 설정.clock 새파일.v | verify-clock 원본 설정.clock 파일.v\n"
             "회로 명령에는 원본.omni 또는 꾸러미.ons를 쓸 수 있습니다. 연결할 때는 끝에 --lock 잠금 --library 꾸러미 ... 를 붙이세요.\n"
             "omnis unpack 꾸러미 새원본 [--lang ko|en|both] [--compact|--explicit]\n"
             "omnis run 원본.omni 또는 꾸러미.ons [함수] [go 옵션 ...]\n"
             "omnis contrast 실행파일.obc [--expect 지문] --fn 함수 --fn 함수 ... --case [--arg 값 ...] ...\n"
             "omnis spans (파일 | --text 원문) [--within 문장] (--find 구절 [--limit 개수] [--from 위치] | --quote 시작 끝 구절 ...) [--expect-sha256 지문] [--context 글자수]\n"
             "omnis run-many 실행파일.obc [--expect 파일지문] --case 함수 [--arg 값 ...] [--case 함수 ...]\n"
             "omnis preview-linked | save-linked 앱 --app 앱단위표 --check 단위표 ... --edit <정수 변경과 검산> [--expect 검토지문 --out 새폴더]\n"
             "omnis project-units 앱 --lock 잠금 --library 꾸러미 ... (--template 새앱단위표 | --app 앱단위표 --check 꾸러미단위표 ...)\n"
             "omnis quantities 꾸러미.ons --check 단위표 --words 이름표 --basis 적용구절 [--expect 이름표지문]\n"
             "omnis compare-literals 원본 --lock 잠금 --library 꾸러미 ... --session 지문 (--set 문장 기존정수 새정수 --at 순번) ...  [각각의 대안을 비교]\n"
             "omnis goals 원본 [--lock 잠금 --library 꾸러미 ...] --case 함수 [--arg 값 ...] (--by 목표함수 [--with 값 ...] | --keep | --protect) ...\n"
             "omnis find-goals 원본 --basis 목표지문 --replace 이전값 새값 --lock 잠금 --library 꾸러미 ... --case ...\n"
             "omnis preview-goals | save-goals 원본 --basis 목표지문 <정수 변경 옵션> --case ...\n"
             "omnis units 원본.ons --template 새단위표 | --check 단위표 [--expect-unit 문장ID 식경로 단위] [--out 새파일.obc]");
    }
    return legacy_omnis_main(argc,argv);
}
