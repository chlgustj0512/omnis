/* Selected by explicit task or device entries. A repeated root requests
   another execution with a fresh context, not another copy of the code. */
enum { VT_MAX_TASKS=16, VT_LINK=9, VT_LIST_CAP=64 };
typedef struct {
    const char *names[VT_MAX_TASKS];
    int roots[VT_MAX_TASKS],count,slice_us,trace;
    int list_reserve,list_initial;
    unsigned char *list_writers;
    int fatal,trap,dispatch,report,complete,select_next;
    int uart_in,uart_out,file_in,claim,resume; /* one-based root slot, monitor routine */
    int disk,submit,poll,ensure,disk_fault,disk_bad;
    struct VirtIO *io;
} VirtTasks;
typedef struct {
    int block,tx,fault;
    VirtTasks *tasks;
} VirtBoot;

static void vt_option(VirtTasks *v,const char *name) {
    if(!*name || v->count==VT_MAX_TASKS)
        om_fail("E_ARGUMENT","작업 이름을 지정하세요. 이 기기에서는 최대 16개까지 실행합니다.");
    v->names[v->count++]=name;
}
static void vt_port(VirtTasks *v,const char *name,int input,int output) {
    if((input && v->uart_in)||(output && v->uart_out))
        om_fail("E_ARGUMENT","직렬 입력과 출력은 방향마다 시작 작업 하나에만 연결할 수 있습니다.");
    vt_option(v,name);
    if(input) v->uart_in=v->count;
    if(output) v->uart_out=v->count;
}
static void vt_file(VirtTasks *v,const char *name,int disk) {
    if(v->file_in) om_fail("E_ARGUMENT","--file-in 또는 --disk-in 중 하나만 한 시작 작업에 지정하세요.");
    v->disk=disk;
    vt_option(v,name);
    v->file_in=v->count;
}
static int vt_serial(const VirtTasks *v) { return v->uart_in || v->uart_out; }
static int vt_wires(const VirtTasks *v) { return !!v->uart_in + !!v->uart_out; }
static int vt_list_reserve(const char *text) {
    int n=0;
    for(const char *s=text;*s;s++) {
        if(*s<'0'||*s>'9'||(n=n*10+(*s-'0'))>VT_LIST_CAP)
            om_fail("E_ARGUMENT","--list-reserve는 작업마다 1부터 64까지의 목록 칸을 지정합니다.");
    }
    if(!n) om_fail("E_ARGUMENT","목록을 예약하지 않으려면 --list-reserve를 생략하세요.");
    return n;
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
