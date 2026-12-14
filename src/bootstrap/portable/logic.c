#include "stage/bootstrap/portable/board.c"
#undef wmain

int wmain(int argc,wchar_t **argv) {
    if(argc>=2 && (!wcscmp(argv[1],L"trace-circuit")||!wcscmp(argv[1],L"trace-clock"))) {
        SetConsoleOutputCP(CP_UTF8);
        atexit(cleanup);
        if(argc<4) om_fail("E_ARGUMENT","회로를 추적하려면 원본과 함수 또는 설정을 지정하세요.");
        board_source(argc,argv,4);
        if(!wcscmp(argv[1],L"trace-clock")) {
            ClockDesign d=board_clock(utf8(argv[3]));
            logic_generate(d.net,d.step,&d,1);
        } else {
            int entry=find_callable(utf8(argv[3]));
            Net *net=compile_net(entry);
            logic_generate(net,&core_functions[entry],NULL,1);
        }
        if(ferror(stdout)||fflush(stdout)) om_fail("E_IO","회로 원문 대조 결과를 출력하지 못했습니다.");
        return 0;
    }
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) {
        SetConsoleOutputCP(CP_UTF8);
        puts("omnis trace-circuit 원본 함수 | trace-clock 원본 설정.clock [--lock 잠금 --library 꾸러미 ...]");
    }
    return previous_board_main(argc,argv);
}
