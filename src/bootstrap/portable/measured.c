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

int wmain(int argc,wchar_t **argv) {
    if(argc>=2 && !wcscmp(argv[1],L"units")) {
        SetConsoleOutputCP(CP_UTF8);
        atexit(cleanup);
        return portable_units(argc,argv);
    }
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help")))
        puts("omnis units 원본.ons --template 새단위표 | --check 단위표 [--expect-unit 문장ID 식경로 단위] [--out 새파일.obc]");
    return legacy_omnis_main(argc,argv);
}
