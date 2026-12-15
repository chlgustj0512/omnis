/* Selected only by explicit --task entries. A repeated root requests
   another execution with a fresh context, not another copy of the code. */
enum { VT_MAX_TASKS=16, VT_LINK=9 };
typedef struct {
    const char *names[VT_MAX_TASKS];
    int roots[VT_MAX_TASKS],count,slice_us,trace;
    int fatal,trap,dispatch,report,complete,select_next;
    struct VirtIO *io;
} VirtTasks;
typedef struct {
    int block,tx,fault;
    VirtTasks *tasks;
} VirtBoot;

static void vt_option(VirtTasks *v,const char *name) {
    if(!*name || v->count==VT_MAX_TASKS)
        om_fail("E_ARGUMENT","--task에는 입력 없는 시작 함수를 지정하세요. 이 기기에서는 최대 16개까지 실행합니다.");
    v->names[v->count++]=name;
}
static int vt_slice(const char *text) {
    int us=0;
    for(const char *s=text;*s;s++) {
        if(*s<'0'||*s>'9'||(us=us*10+(*s-'0'))>1000000)
            om_fail("E_ARGUMENT","--slice-us는 100부터 1000000까지의 정수입니다.");
    }
    if(us<100) om_fail("E_ARGUMENT","--slice-us의 최솟값은 100마이크로초입니다.");
    return us;
}
