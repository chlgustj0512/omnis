/* QEMU virt, one RV64 hart, M-mode. No supervisor, system calls or host stubs.
   Use the normal two passes, Omnis relocation checks and call conventions.
   All labels below are code-relative. Only device and stack addresses are fixed. */
#define VIRT_BASE 0x80000000u
#define VIRT_STACK (VIRT_BASE+RV_RAM)
#define VIRT_UART 0x10000000u
#define VIRT_FINISH 0x100000u
enum { VT_BYTE=8, VT_FLAG=12, VT_VALUE=13, VT_COUNT=14 };
_Static_assert(RV_MAX_CODE<=RV_RAM && MAX_DEPTH*2032+16<=RV_RAM_SIZE,
               "boot stack must be disjoint from code and fit all call frames");

static int virt_byte(Type t) { return rv_unsigned(t) && fixed_bits[t]==8; }

static void virt_contract(RvEmit *e,CoreFunction *f) {
    location(f->source);
    if(e->boot->block) {
        const char *rule="--uart-block은 무부호정수<8> 한 개 또는 두 개를 받아 무부호정수<8> 한 개를 반환해야 합니다.";
        if(f->params!=1 && f->params!=2) om_fail("E_VIRT_UART","%s",rule);
        for(int slot=0;slot<f->params;slot++) if(!virt_byte(f->locals[slot])) {
            rv_input_location(f,slot);
            om_fail("E_VIRT_UART","%s",rule);
        }
        if(!virt_byte(f->result)) {
            rv_declaration(rv_output_node(f),f->result);
            om_fail("E_VIRT_UART","%s",rule);
        }
    }
    /* Local tag bits use the normal frame. The single-entry output
       protocol only has an E_RANGE failure marker, not an arbitrary
       reason symbol or a nested tag. Never relabel a user error. */
    if(e->rx || f->result==TY_TEXT || (rv_checked(f->result) && (e->states || !state_legacy(f->result)))) {
        rv_declaration(rv_output_node(f),f->result);
        om_fail("E_VIRT_TYPE","이 기기에서 시작 함수의 반환 형식을 내보낼 수 없습니다. 함수 안에서 상태를 대조해 지원하는 값으로 반환하세요.");
    }
}

static void virt_label(RvEmit *e,int *label) {
    if(e->code) core_require(*label==e->pc);
    else *label=e->pc;
}
static void virt_fence(RvEmit *e) { rv_i(e,15,0,0,0,255); } /* fence iorw,iorw */
static void virt_ready(RvEmit *e,int mask) {
    rv_li(e,T0,VIRT_UART);
    int poll=e->pc;
    virt_fence(e);
    rv_i(e,3,T1,4,T0,5); /* LBU line status */
    if(mask==1) {
        rv_i(e,19,T2,7,T1,30); /* overrun, parity, framing, break */
        RV_OVER(RV_SAME,T2,0,rv_stop(e,RV_BAD));
    }
    /* Reading status for transmit can also clear receive error bits.
       Do not silently consume an overrun while printing a trace. */
    if(mask==32 && e->boot->tasks && e->boot->tasks->uart_in) {
        rv_i(e,19,T1,7,T1,62);
        rv_addi(e,T0,0,32);
        rv_r(e,7,0,T0,T0,T1);
        RV_OVER(RV_SAME,T0,T1,rv_j(e,0,e->boot->tasks->fatal));
        rv_li(e,T0,VIRT_UART);
    }
    rv_i(e,19,T1,7,T1,mask);
    RV_OVER(RV_DIFFERENT,T1,0,rv_j(e,0,poll));
    virt_fence(e);
}
static void virt_put(RvEmit *e) { rv_j(e,RA,e->boot->tx); }
static void virt_string(RvEmit *e,const char *text) {
    while(*text) {
        rv_addi(e,VT_BYTE,0,*text++);
        virt_put(e);
    }
}
static void virt_hex(RvEmit *e,int reg,int digits) {
    rv_i(e,19,VT_VALUE,1,reg,64-4*digits);
    rv_addi(e,VT_COUNT,0,digits);
    int next=e->pc;
    rv_i(e,19,VT_BYTE,5,VT_VALUE,60);
    rv_i(e,19,T0,3,VT_BYTE,10);
    rv_addi(e,VT_BYTE,VT_BYTE,'0');
    RV_OVER(RV_DIFFERENT,T0,0,rv_addi(e,VT_BYTE,VT_BYTE,'a'-'0'-10));
    virt_put(e);
    rv_i(e,19,VT_VALUE,1,VT_VALUE,4);
    rv_addi(e,VT_COUNT,VT_COUNT,-1);
    RV_OVER(RV_SAME,VT_COUNT,0,rv_j(e,0,next));
}
static void virt_finish(RvEmit *e,int failed) {
    virt_ready(e,64); /* transmit shift register empty */
    rv_li(e,T0,VIRT_FINISH);
    rv_li(e,T1,failed?0x3333:0x5555);
    if(failed) {
        rv_i(e,19,T2,1,A1,16);
        rv_r(e,6,0,T1,T1,T2);
    }
    rv_fields(e,FORM_S,0,0,2,T0,T1,0);
    virt_fence(e);
    rv_j(e,0,e->pc);
}
static void virt_call(RvEmit *e,int entry) {
    rv_li(e,BUDGET,1000000-steps);
    rv_li(e,DEPTH,MAX_DEPTH);
    rv_j(e,RA,e->functions[entry].start);
}
static void virt_result(RvEmit *e,int entry) {
    Type t=core_functions[entry].result;
    const char *hex="0123456789abcdef";
    int tag=rv_type(t);
    core_require(tag>=0 && tag<=255);
    char kind[]={hex[tag>>4],hex[tag&15],' ',0};
    virt_call(e,entry);
    if(rv_checked(t)) {
        /* The checked failure is a valid return value. Its payload register
           may contain stale bits and must never be printed as a number. */
        rv_i(e,19,T0,3,VT_FLAG,2);
        rv_guard(e,RV_DIFFERENT,T0,0,RV_BAD);
        RV_OVER(RV_SAME,VT_FLAG,0,
            virt_string(e,"OMNIS FAIL "); virt_string(e,kind);
            virt_string(e,"E_RANGE\n"); virt_finish(e,0));
    }
    virt_string(e,"OMNIS OK ");
    virt_string(e,kind);
    virt_hex(e,A0,16);
    virt_string(e,"\n");
}
static void virt_stream(RvEmit *e,int entry) {
    /* Keep loop state outside user frames. The optional second parameter
       is the preceding output, initially zero. All 256 byte values are data. */
    int stateful=core_functions[entry].params==2;
    rv_addi(e,SP,SP,-16);
    rv_li(e,T0,(unsigned)e->boot->block);
    rv_sd(e,T0,0);
    if(stateful) rv_sd(e,0,1);
    int next=e->pc;
    virt_ready(e,1);
    rv_i(e,3,A0,4,T0,0);
    if(stateful) rv_ld(e,A1,1);
    virt_call(e,entry);
    if(stateful) rv_sd(e,A0,1);
    rv_addi(e,VT_BYTE,A0,0);
    virt_put(e);
    rv_ld(e,T0,0);
    rv_addi(e,T0,T0,-1);
    rv_sd(e,T0,0);
    RV_OVER(RV_SAME,T0,0,rv_j(e,0,next));
}
static void virt_tx(RvEmit *e) {
    virt_label(e,&e->boot->tx);
    virt_ready(e,32);
    rv_fields(e,FORM_S,0,0,0,T0,VT_BYTE,0);
    rv_i(e,0x67,0,0,RA,0);
}
#include "targets/virt/tasks.inc"
static void virt_start(RvEmit *e,int entry) {
    if(e->boot->tasks) { vt_kernel(e); return; }
    virt_contract(e,core_functions+entry);
    rv_li(e,SP,VIRT_STACK+RV_RAM_SIZE);
    if(e->boot->block) virt_stream(e,entry);
    else virt_result(e,entry);
    virt_finish(e,0);
    virt_label(e,&e->boot->fault);
    if(!e->boot->block) {
        virt_string(e,"OMNIS ERR ");
        virt_hex(e,A1,2);
        virt_string(e," ");
        rv_addi(e,VT_LINK,VT_LINK,-4);
        virt_hex(e,VT_LINK,16);
        virt_string(e,"\n");
    }
    virt_finish(e,1);
    virt_tx(e);
}
