/* Input slots supplied by a virt boot mode. This matches the declaration
   only. Code generation still checks the body, return protocol and limits. */
typedef enum { VT_SINGLE, VT_TASK, VT_FILE_IN, VT_DISK_IN, VT_UART_IN, VT_UART_OUT,
               VT_UART_IO, VT_BLOCK, VT_MODES } VirtMode;
typedef enum { VT_UNBOUND, VT_FILE_GRANT, VT_DISK_GRANT, VT_RX, VT_TX,
               VT_BYTE_IN, VT_PREVIOUS } VirtProvider;
typedef struct { const char *flag; int min,max; VirtProvider inputs[2]; } VirtBinding;
static const VirtBinding vt_bindings[VT_MODES]={
    [VT_SINGLE]={"single",0,0,{0}},
    [VT_TASK]={"--task",0,0,{0}},
    [VT_FILE_IN]={"--file-in",1,1,{VT_FILE_GRANT}},
    [VT_DISK_IN]={"--disk-in",1,1,{VT_DISK_GRANT}},
    [VT_UART_IN]={"--uart-in",1,1,{VT_RX}},
    [VT_UART_OUT]={"--uart-out",1,1,{VT_TX}},
    [VT_UART_IO]={"--uart-io",2,2,{VT_RX,VT_TX}},
    [VT_BLOCK]={"--uart-block",1,2,{VT_BYTE_IN,VT_PREVIOUS}}
};
static VirtMode vt_mode(const VirtTasks *v,int slot) {
    if(slot==v->file_in) return v->disk?VT_DISK_IN:VT_FILE_IN;
    if(slot==v->uart_in) return slot==v->uart_out?VT_UART_IO:VT_UART_IN;
    return slot==v->uart_out?VT_UART_OUT:VT_TASK;
}
enum { VT_MATCH=-1, VT_ARITY=-2 };
static int vt_mismatch(VirtMode mode,int count,const Type *types_in,Type result) {
    const VirtBinding *spec=&vt_bindings[mode];
    if(count<spec->min || count>spec->max) return VT_ARITY;
    for(int i=0;i<count;i++) {
        Type t=types_in[i];
        switch(spec->inputs[i]) {
            case VT_FILE_GRANT: case VT_DISK_GRANT:
                if(types[t].family!=F_FILE_SOURCE) return i;
                break;
            case VT_RX: case VT_TX:
                if(types[t].family!=(spec->inputs[i]==VT_RX?F_CHANNEL_RX:F_CHANNEL_TX) ||
                   !fixed_byte(types[t].first)) return i;
                break;
            case VT_BYTE_IN: case VT_PREVIOUS:
                if(!fixed_byte(t)) return i;
                break;
            case VT_UNBOUND: om_fail("E_INTERNAL","기기 입력 위치가 비어 있습니다.");
        }
    }
    return mode==VT_BLOCK && !fixed_byte(result)?count:VT_MATCH;
}
static void vt_check_inputs(CoreFunction *f,VirtMode mode) {
    int bad=vt_mismatch(mode,f->params,f->locals,f->result);
    if(bad==VT_MATCH) return;
    if(bad==VT_ARITY) location(f->source);
    else if(bad==f->params) rv_declaration(rv_output_node(f),f->result);
    else rv_input_location(f,bad);
    switch(mode) {
        case VT_FILE_IN: case VT_DISK_IN:
            om_fail("E_VIRT_FILE","%s 시작 함수에는 파일.읽기권한 입력 한 개가 필요합니다.",vt_bindings[mode].flag);
        case VT_UART_IO:
            om_fail("E_VIRT_UART","--uart-io 함수에는 무부호정수<8>의 수신끝과 송신끝을 순서대로 지정하세요.");
        case VT_UART_OUT:
            om_fail("E_VIRT_UART","--uart-out 함수에는 연결.송신끝<무부호정수<8>> 입력 하나가 필요합니다.");
        case VT_UART_IN:
            om_fail("E_VIRT_UART","--uart-in 함수에는 연결.수신끝<무부호정수<8>> 입력 하나가 필요합니다.");
        case VT_BLOCK:
            om_fail("E_VIRT_UART","--uart-block은 무부호정수<8> 한 개 또는 두 개를 받아 무부호정수<8> 한 개를 반환해야 합니다.");
        default: om_fail("E_ENTRY","시작 함수에는 입력이 없어야 합니다.");
    }
}
