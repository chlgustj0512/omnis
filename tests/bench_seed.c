/* The review driver times the same native front end and evaluator as run.
   Build separately, without changing the release executable or its output. */
#define wmain seed_command
#include "../src/seed/main.c"
#undef wmain
#include <psapi.h>

static double elapsed_ms(LARGE_INTEGER a,LARGE_INTEGER b,LARGE_INTEGER freq) {
    return (double)(b.QuadPart-a.QuadPart)*1000.0/(double)freq.QuadPart;
}
static unsigned long long process_cpu(void) {
    FILETIME start,end,kernel,user;
    if(!GetProcessTimes(GetCurrentProcess(),&start,&end,&kernel,&user)) exit(4);
    return (((uint64_t)kernel.dwHighDateTime<<32)|kernel.dwLowDateTime)+
           (((uint64_t)user.dwHighDateTime<<32)|user.dwLowDateTime);
}
int wmain(int argc,wchar_t **argv) {
    if(argc>=4 && (!wcscmp(argv[1],L"--series-cache")||!wcscmp(argv[1],L"--series-cold"))) {
        atexit(cleanup);
        char **args=om_alloc((size_t)argc*sizeof(*args));
        for(int i=0;i<argc;++i) args[i]=utf8(argv[i]);
        return run_revisions(argc,args,!wcscmp(argv[1],L"--series-cache"));
    }
    int all_core=argc==4 && wcscmp(argv[3],L"--all-ir")==0;
    int use_core=all_core || (argc==4 && wcscmp(argv[3],L"--ir")==0);
    int saved=argc==4 && wcscmp(argv[3],L"--obc")==0;
    if(argc!=3&&!use_core&&!saved) return 2;
    atexit(cleanup);
    tool_document_location(utf8(argv[1])); const char *entry=utf8(argv[2]);
    size_t bytes=0;
    char *source=saved?read_file_bytes(task_run->site.file,ONS_LIMIT,&bytes):read_source(task_run->site.file);
    LARGE_INTEGER frequency,start,tree,checked,compiled,ran;
    if(!QueryPerformanceFrequency(&frequency)) return 4;
    unsigned long long cpu0=process_cpu();
    QueryPerformanceCounter(&start);
    if(saved) {
        tree=start;
        load_obc(source,bytes);
    } else {
        parse_document(source);
        QueryPerformanceCounter(&tree);
        check_document();
    }
    QueryPerformanceCounter(&checked);
    size_t front_bytes=allocated;
    int fn=find_entry(entry);
    if(fn<0||functions[fn].params) return 2;
    if(use_core) compile_core(all_core?-1:fn);
    size_t compiled_bytes=allocated;
    QueryPerformanceCounter(&compiled);
    Value result=execute_entry(fn,use_core||saved);
    QueryPerformanceCounter(&ran);
    unsigned long long cpu1=process_cpu();
    PROCESS_MEMORY_COUNTERS memory;
    if(!GetProcessMemoryInfo(GetCurrentProcess(),&memory,sizeof(memory))) return 4;
    size_t eval_bytes=allocated-compiled_bytes;
    Buffer output={0}; render_value(&output,result,0);
    Buffer escaped={0}; json_string(&escaped,output.data);
    printf("{\"tree_ms\":%.6f,\"fields_and_check_ms\":%.6f,\"core_ms\":%.6f,\"eval_ms\":%.6f,"
           "\"cpu_ms\":%.6f,\"peak_working_set\":%llu,\"arena_front\":%zu,\"arena_core\":%zu,\"arena_eval\":%zu,"
           "\"gc_cycles\":%zu,\"gc_reclaimed\":%zu,\"gc_eval_peak\":%zu,\"lowered_functions\":%d,\"value\":%s}\n",
           elapsed_ms(start,tree,frequency),elapsed_ms(tree,checked,frequency),elapsed_ms(checked,compiled,frequency),
           elapsed_ms(compiled,ran,frequency),(double)(cpu1-cpu0)/10000.0,(unsigned long long)memory.PeakWorkingSetSize,
           front_bytes,compiled_bytes-front_bytes,eval_bytes,task_run->gc.cycles,task_run->gc.reclaimed,task_run->gc.peak,core_function_count,escaped.data);
    return 0;
}
