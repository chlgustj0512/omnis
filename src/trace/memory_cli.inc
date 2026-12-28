/* Only consume a prefix. In particular, never reinterpret a user argument,
   file name or string literal following the command. */
static _Noreturn void om_memory_usage(void) {
    SetConsoleOutputCP(CP_UTF8);
    om_fail("E_ARGUMENT","명령 앞에 [--build-memory 크기] [--run-memory 크기] [--memory-stats]를 한 번씩만 쓰세요. "
            "크기는 1바이트부터 1GiB까지 양의 정수와 선택 단위 KiB, MiB, GiB입니다. build, read-source와 inspect-region은 준비 예산만 받습니다. 실행은 run, go, run-many, run-images, run-blocks, run-rv64, fold-file, fold-files, fold-rows, plan-stream, save-stream, verify-stream과 audit-tasks의 작업 비교를 지원합니다.");
}
static size_t om_memory_size(const wchar_t *s) {
    const size_t max=(size_t)1<<30;
    size_t n=0, unit=1;
    while(*s>=L'0' && *s<=L'9') {
        unsigned d=(unsigned)(*s++-L'0');
        if(n>(max-d)/10) om_memory_usage();
        n=n*10+d;
    }
    if(!wcscmp(s,L"KiB")) unit=1024;
    else if(!wcscmp(s,L"MiB")) unit=1024*1024;
    else if(!wcscmp(s,L"GiB")) unit=max;
    else if(*s) om_memory_usage();
    if(!n || n>max/unit) om_memory_usage();
    return n*unit;
}
static void om_memory_report(void) {
    fprintf(stderr,"{\"format\":\"omnis-memory/1\",\"split\":%s,\"buildLimitBytes\":%zu,"
            "\"runLimitBytes\":%zu,\"buildPeakBytes\":%zu,\"runPeakBytes\":%zu,\"runsStarted\":%u}\n",
            om_memory.split?"true":"false",om_memory.build_limit,om_memory.run_limit,
            om_memory.build_peak,om_memory.run_peak,om_memory.runs);
}
static void om_memory_cli(int *argc,wchar_t **argv) {
    int i=1;
    if(*argc<2 || (*argc==2 && !wcscmp(argv[1],L"--help")))
        puts("omnis [--build-memory 크기] [--run-memory 크기] [--memory-stats] run|go|run-many|run-images|run-blocks|run-rv64|fold-file|fold-files|fold-rows|plan-stream|save-stream|verify-stream ...\n"
             "omnis [--build-memory 크기] [--run-memory 크기] [--memory-stats] audit-tasks 파일 --review|--review-files|--usage|--usage-files ...\n"
             "omnis [--build-memory 크기] [--memory-stats] build ... (바이트 또는 KiB/MiB/GiB, 최대 1GiB)");
    while(i<*argc) {
        size_t *limit;
        if(!wcscmp(argv[i],L"--build-memory")) limit=&om_memory.build_limit;
        else if(!wcscmp(argv[i],L"--run-memory")) limit=&om_memory.run_limit;
        else if(!wcscmp(argv[i],L"--memory-stats")) {
            if(om_memory.report) om_memory_usage();
            om_memory.report=1;
            ++i;
            continue;
        } else break;
        if(*limit || ++i>=*argc) om_memory_usage();
        *limit=om_memory_size(argv[i++]);
    }
    if(i==1) return;
    if(i==*argc) om_memory_usage();
    if(!wcscmp(argv[i],L"build") || !wcscmp(argv[i],L"read-source") || !wcscmp(argv[i],L"inspect-region")) {
        if(om_memory.run_limit) om_memory_usage();
    } else if(!wcscmp(argv[i],L"audit-tasks")) {
        if(*argc-i<4 || (wcscmp(argv[i+2],L"--review") && wcscmp(argv[i+2],L"--usage") &&
                         wcscmp(argv[i+2],L"--review-files") && wcscmp(argv[i+2],L"--usage-files")))
            om_memory_usage();
    } else if(wcscmp(argv[i],L"run") && wcscmp(argv[i],L"go") && wcscmp(argv[i],L"run-many") &&
              wcscmp(argv[i],L"run-images") &&
              wcscmp(argv[i],L"run-blocks") && wcscmp(argv[i],L"run-rv64") && file_driver(argv[i])==DRIVER_NONE)
        om_memory_usage();
    om_memory.split=om_memory.build_limit || om_memory.run_limit;
    if(!om_memory.build_limit) om_memory.build_limit=MEMORY_LIMIT;
    if(!om_memory.run_limit) om_memory.run_limit=MEMORY_LIMIT;
    if(om_memory.report && atexit(om_memory_report)) om_fail("E_RESOURCE","메모리 측정을 준비할 수 없습니다.");
    memmove(argv+1,argv+i,(size_t)(*argc-i+1)*sizeof(*argv));
    *argc-=i-1;
    om_memory.enabled=1;
    om_policy=&om_memory;
}
