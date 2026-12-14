/* Checked change contracts are an optional layer on the same portable VM. */
#define OMNIS_BOOTSTRAP_FLOW 1
#define OMNIS_BOOTSTRAP_BIND 1
#define OMNIS_BOOTSTRAP_NATIVE 1
#include "embedded.h"
#include "../lower/expr_link.c"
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

int wmain(int argc,wchar_t **argv) {
    if(argc>=2 && !wcscmp(argv[1],L"contrast")) {
        SetConsoleOutputCP(CP_UTF8);
        atexit(cleanup);
        return portable_contrast(argc,argv);
    }
    if(argc>=2 && !wcscmp(argv[1],L"spans")) {
        SetConsoleOutputCP(CP_UTF8);
        atexit(cleanup);
        return portable_spans(argc,argv);
    }
    if(argc>=2 && !wcscmp(argv[1],L"run-many")) {
        SetConsoleOutputCP(CP_UTF8);
        atexit(cleanup);
        return portable_batch(argc,argv);
    }
    if(argc>=2) {
        if(!wcscmp(argv[1],L"preview-linked")||!wcscmp(argv[1],L"save-linked")) {
            SetConsoleOutputCP(CP_UTF8);
            atexit(cleanup);
            return portable_successor(argc,argv,!wcscmp(argv[1],L"save-linked"));
        }
        if(!wcscmp(argv[1],L"project-units")) {
            SetConsoleOutputCP(CP_UTF8);
            atexit(cleanup);
            return portable_project_units(argc,argv);
        }
        if(!wcscmp(argv[1],L"quantities")) {
            SetConsoleOutputCP(CP_UTF8);
            atexit(cleanup);
            return portable_quantities(argc,argv);
        }
        if(!wcscmp(argv[1],L"compare-literals")) {
            SetConsoleOutputCP(CP_UTF8);
            atexit(cleanup);
            return portable_comparison(argc,argv);
        }
        int list=!wcscmp(argv[1],L"goals");
        int write=!wcscmp(argv[1],L"save-goals");
        int search=!wcscmp(argv[1],L"find-goals");
        if(list||search||write||!wcscmp(argv[1],L"preview-goals")||!wcscmp(argv[1],L"units")) {
            SetConsoleOutputCP(CP_UTF8);
            atexit(cleanup);
            if(!wcscmp(argv[1],L"units")) return portable_units(argc,argv);
            return portable_goals(argc,argv,list||search?PROJECT_LIST:write?PROJECT_WRITE:PROJECT_PLAN,search);
        }
    }
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) {
        SetConsoleOutputCP(CP_UTF8);
        puts("omnis contrast 실행파일.obc [--expect 지문] --fn 함수 --fn 함수 ... --case [--arg 값 ...] ...\n"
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
