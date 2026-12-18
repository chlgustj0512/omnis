/* Single-hart QEMU virt. Machine code and the context table belong to the
   monitor. User functions share RX instructions, never writable data. */
#define VT_CONTEXT (VIRT_BASE+RV_MAX_CODE)
#define VT_MTIME 0x0200bff8u
#define VT_CMP   0x02004000u
enum { VT_STRIDE=512, VT_CFG=0x1b0d00, VT_TICKS_US=10 };
enum {
    VT_STATUS=0x300, VT_EDELEG=0x302, VT_IDELEG=0x303, VT_IE=0x304, VT_VEC=0x305,
    VT_SCRATCH=0x340, VT_EPC=0x341, VT_CAUSE=0x342, VT_PMP=0x3a0,
    VT_LOW=0x3b0, VT_HIGH=0x3b1, VT_LOCAL=0x3b2, VT_SATP=0x180
};
/* x1..x31 retain their register numbers as slots. No state is saved onto
   a stack supplied by the interrupted program. */
enum {
    VT_PC=32, VT_DONE, VT_REASON, VT_AT, VT_TICKS, VT_SWITCHES, VT_NEXT,
    VT_WINDOW, VT_TYPE, VT_CHECKED, VT_END
};
enum { VT_OK=1, VT_FAIL, VT_ERROR, VT_TRAP };
_Static_assert(VT_END*8<=VT_STRIDE && VT_CONTEXT+VT_STRIDE*VT_MAX_TASKS<=VIRT_STACK,
               "the task table must fit between text and stacks");
_Static_assert(!(VIRT_STACK&(RV_RAM_SIZE-1)) && !(RV_RAM_SIZE&(RV_RAM_SIZE-1)),
               "PMP requires a naturally aligned power of two");

static unsigned vt_stack(int k) { return VIRT_STACK+(unsigned)k*RV_RAM_SIZE; }
static unsigned vt_context(int k) { return VT_CONTEXT+(unsigned)k*VT_STRIDE; }
static unsigned vt_end(unsigned size) { return (size+RV_ELF-1)&~(RV_ELF-1); }
static void vt_read(RvEmit *e,int reg,int csr) { rv_i(e,115,reg,2,0,csr); }
static void vt_write(RvEmit *e,int csr,int reg) { rv_i(e,115,0,1,reg,csr); }
static void vt_system(RvEmit *e,int imm) { rv_i(e,115,0,0,0,imm); }

/* Forward addresses are unknown on pass one. Always reserve exactly five
   instructions, including when a middle or low chunk happens to be zero. */
static void vt_address(RvEmit *e,int reg,int offset) {
    unsigned addr=VIRT_BASE+(unsigned)offset;
    rv_addi(e,reg,0,(int)(addr>>22));
    for(int shift=11;shift>=0;shift-=11) {
        rv_i(e,19,reg,1,reg,11);
        rv_addi(e,reg,reg,(int)((addr>>shift)&2047));
    }
}
static void vt_vector(RvEmit *e,int label) {
    vt_address(e,T0,label);
    vt_write(e,VT_VEC,T0);
}
static void vt_verified_write(RvEmit *e,int csr) {
    vt_write(e,csr,T0);
    vt_read(e,T1,csr);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,e->boot->tasks->fatal));
}
static void vt_code_bound(RvEmit *e,int csr,int offset) {
    vt_address(e,T0,offset);
    rv_i(e,19,T0,5,T0,2);
    vt_verified_write(e,csr);
}
#include "targets/virt/channels.inc"

static void vt_seed(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_li(e,SP,VT_CONTEXT);
    rv_li(e,T1,v->io?(v->io->issues?VI_END:v->io->tickets?VW_END:VC_END):vt_context(v->count));
    int clear=e->pc;
    rv_sd(e,0,0);
    rv_addi(e,SP,SP,8);
    RV_OVER(RV_SAME,SP,T1,rv_j(e,0,clear));
    if(v->io) {
        rv_li(e,VC_BASE,VC_GLOBAL);
        rv_addi(e,T0,0,v->count);
        vc_sd(e,T0,VC_BASE,VC_TASKS);
        vc_sd(e,T0,VC_BASE,VC_SLOTS);
        if(v->io->lists) vl_seed(e);
        if(v->io->issues) vi_seed(e);
        if(v->io->tickets) {
            rv_addi(e,T0,0,-1);
            vc_sd(e,T0,VC_BASE,VW_FREE);
        }
    }

    for(int k=0;k<v->count;k++) {
        int fn=v->roots[k];
        CoreFunction *f=core_functions+fn;
        unsigned stack=vt_stack(k);
        rv_li(e,SP,vt_context(k));
        vt_address(e,T0,e->functions[fn].start); rv_sd(e,T0,VT_PC);
        vt_address(e,T0,v->complete); rv_sd(e,T0,RA);
        rv_li(e,T0,stack+RV_RAM_SIZE); rv_sd(e,T0,SP);
        rv_li(e,T0,(stack>>2)|((RV_RAM_SIZE>>3)-1)); rv_sd(e,T0,VT_WINDOW);
        rv_li(e,T0,vt_context((k+1)%v->count)); rv_sd(e,T0,VT_NEXT);
        rv_li(e,T0,1000000-steps); rv_sd(e,T0,BUDGET);
        rv_li(e,T0,MAX_DEPTH); rv_sd(e,T0,DEPTH);
        if(v->io) {
            rv_sd(e,SP,VC_ROOT);
            if(vs_leaf(f->result)) {
                rv_addi(e,T0,0,vs_leaf(f->result));
                rv_sd(e,T0,VS_LEAF);
            }
            if(vc_shape(f->result)==VC_NESTED) {
                rv_li(e,T0,vc_layers(f->result));
                rv_sd(e,T0,VW_LAYERS);
            }
            unsigned levels=vc_levels(f->result);
            if(levels) {
                rv_li(e,T0,levels);
                rv_sd(e,T0,VW_LEVELS);
            }
            rv_addi(e,T0,0,k+1); rv_sd(e,T0,VC_SERIAL);
            rv_li(e,T0,16000000); rv_sd(e,T0,VC_FUEL);
        }
        vc_load_tag(e,v->io?vc_tag(f->result):rv_type(f->result)); rv_sd(e,T0,VT_TYPE);
        rv_addi(e,T0,0,v->io?vc_shape(f->result):rv_checked(f->result)); rv_sd(e,T0,VT_CHECKED);
    }
    if(vt_serial(v)) vu_seed(e);
    if(v->disk) vd_seed(e);
    else if(v->file_in) vf_seed(e);
    rv_li(e,SP,VT_CONTEXT);
}

static void vt_window(RvEmit *e) {
    rv_ld(e,T0,VT_WINDOW);
    vt_verified_write(e,VT_LOCAL);
    vt_system(e,0x120); /* sfence.vma x0,x0 after PMP updates */
}
static void vt_timer(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    /* Rearm even after a spurious timer interrupt or early completion. */
    rv_li(e,T0,VT_MTIME);
    rv_li(e,T1,(unsigned)v->slice_us*VT_TICKS_US);
    rv_li(e,T2,VT_CMP);
    virt_fence(e);
    rv_i(e,3,T0,3,T0,0);
    rv_r(e,0,0,T0,T0,T1);
    rv_fields(e,FORM_S,0,0,3,T2,T0,0);
    virt_fence(e);
    if(vt_serial(v)) rv_li(e,T0,VU_MEIE|128);
    else rv_addi(e,T0,0,128);
    vt_write(e,VT_IE,T0);
}
static void vt_dispatch(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->dispatch);
    if(v->io && v->io->scopes) {
        rv_ld(e,T0,VS_EXIT);
        RV_OVER(RV_SAME,T0,0,rv_j(e,0,v->io->drain));
    }
    if(v->io && (v->io->cancels||v->io->scopes)) {
        rv_ld(e,T0,VW_CANCEL);
        RV_OVER(RV_SAME,T0,0,
            rv_addi(e,T0,0,VW_CANCELLED);
            rv_sd(e,T0,VT_DONE);
            rv_j(e,0,v->io->finish));
    }
    vt_window(e);
    if(vt_serial(v)||v->file_in||(v->io&&v->io->lists)) {
        rv_addi(e,T2,0,0);
        virt_label(e,&v->resume);
    }
    vt_write(e,VT_SCRATCH,SP);
    rv_ld(e,T0,VT_PC); vt_write(e,VT_EPC,T0);
    vt_write(e,VT_STATUS,0); /* MPP=U, MIE=0 inside the monitor */
    for(int r=1;r<32;r++) if(r!=SP && r!=T0 && r!=T1 && r!=T2) rv_ld(e,r,r);

    /* Resume after an interrupt or a pure slice lookup with the original
       deadline. Rearming on every byte could starve other computations. */
    RvLocal remaining={0};
    if(vt_serial(v)||v->file_in||(v->io&&v->io->lists)) remaining=rv_when(e,RV_DIFFERENT,T2,0);
    vt_timer(e);
    if(vt_serial(v)||v->file_in||(v->io&&v->io->lists)) rv_here(e,&remaining);
    vt_vector(e,v->trap);
    rv_ld(e,T0,T0); rv_ld(e,T1,T1); rv_ld(e,T2,T2);
    rv_ld(e,SP,SP);
    vt_system(e,0x302); /* mret */
}

static void vt_done(RvEmit *e,int state) {
    rv_addi(e,T1,0,state);
    rv_sd(e,T1,VT_DONE);
    VirtTasks *v=e->boot->tasks;
    rv_j(e,0,v->io?v->io->finish:v->select_next);
}
/* Root results use the same low-bit-first discriminants as state_open.
   An inner error under outer success must never be reported as success. */
static void vw_terminal(RvEmit *e) {
    rv_ld(e,VC_ID,VW_LAYERS);
    rv_addi(e,VC_MASK,VT_FLAG,0);
    int layer=e->pc;
    RvLocal direct=rv_when(e,RV_SAME,VC_ID,0);
    rv_addi(e,T1,0,1);
    RV_OVER(RV_DIFFERENT,VC_MASK,T1,vt_done(e,VT_FAIL));
    rv_i(e,19,T1,7,VC_MASK,1);
    RvLocal outer=rv_when(e,RV_DIFFERENT,T1,0);
    rv_i(e,19,VC_MASK,5,VC_MASK,1);
    rv_i(e,19,VC_ID,5,VC_ID,2);
    rv_j(e,0,layer);
    rv_here(e,&direct);
    rv_ld(e,T0,VW_LEVELS);
    RvLocal plain=rv_when(e,RV_SAME,T0,0);
    /* Besides the low error bit, at most one bit may identify the
       level where the producer stopped. Reject impossible shapes. */
    rv_addi(e,VC_MASK,VC_MASK,-1);
    rv_i(e,19,T1,7,VC_MASK,1);
    RvLocal invalid=rv_when(e,RV_DIFFERENT,T1,0);
    rv_addi(e,T1,VC_MASK,-1);
    rv_r(e,7,0,T1,T1,VC_MASK);
    RvLocal multiple=rv_when(e,RV_DIFFERENT,T1,0);
    rv_r(e,3,0,T1,T0,VC_MASK); /* unsigned upper bound */
    RV_OVER(RV_DIFFERENT,T1,0,vt_done(e,VT_FAIL));
    rv_here(e,&multiple);
    rv_here(e,&invalid);
    rv_here(e,&outer);
    rv_here(e,&plain);
}
/* A state value has zero or one choice bit. A stop reason also
   sets a bit deeper in the word, but always keeps its error bit.
   Leave all errors to the existing result/reason decoder. */
static RvLocal vt_other_type(RvEmit *e) {
    rv_ld(e,T0,VT_TYPE);
    rv_i(e,19,T1,7,T0,255);
    rv_addi(e,VC_ID,0,VC_STATE_TAG);
    return rv_when(e,RV_DIFFERENT,T1,VC_ID);
}
static void vt_state_success(RvEmit *e) {
    RvLocal other=vt_other_type(e);
    rv_addi(e,T1,VT_FLAG,-1);
    rv_r(e,7,0,T1,T1,VT_FLAG);
    RvLocal multiple=rv_when(e,RV_DIFFERENT,T1,0);
    /* RV64 variable shifts take the low six bits of each byte. */
    rv_i(e,19,T1,5,T0,8);
    rv_r(e,5,0,VC_MASK,VT_FLAG,T1);
    RvLocal below=rv_when(e,RV_SAME,VC_MASK,0);
    rv_i(e,19,T1,5,T0,16);
    rv_r(e,5,0,VC_MASK,VT_FLAG,T1);
    RV_OVER(RV_DIFFERENT,VC_MASK,0,vt_done(e,VT_OK));
    rv_here(e,&below);
    rv_here(e,&multiple);
    rv_here(e,&other);
}
static void vt_trap(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->trap);
    rv_i(e,115,SP,1,SP,VT_SCRATCH); /* csrrw sp,mscratch,sp */
    rv_sd(e,T0,T0);
    vt_vector(e,v->fatal);
    for(int r=1;r<32;r++) if(r!=SP && r!=T0) rv_sd(e,r,r);
    vt_read(e,T0,VT_SCRATCH); rv_sd(e,T0,SP);
    vt_read(e,T2,VT_EPC); rv_sd(e,T2,VT_PC);
    if(v->io&&v->io->list_peers) vg_intercept(e);
    vt_read(e,T0,VT_CAUSE);
    rv_li(e,T1,UINT64_C(0x8000000000000007));
    RV_OVER(RV_DIFFERENT,T0,T1,
        rv_ld(e,T1,VT_TICKS); rv_addi(e,T1,T1,1); rv_sd(e,T1,VT_TICKS);
        rv_j(e,0,v->select_next));

    if(vt_serial(v)) {
        rv_li(e,T1,UINT64_C(0x800000000000000b));
        RV_OVER(RV_DIFFERENT,T0,T1,
            rv_li(e,VC_BASE,VC_GLOBAL);
            vu_count(e,VU_INTERRUPTS);
            rv_j(e,RA,v->claim);
            rv_addi(e,T2,0,1);
            rv_j(e,0,v->resume));
    }

    /* Accept only compiled ecall sites. No call takes a user pointer. */
    rv_addi(e,T1,0,8);
    RvLocal unexpected=rv_when(e,RV_DIFFERENT,T0,T1);
    vt_address(e,T1,v->complete);
    RvLocal guard=rv_when(e,RV_DIFFERENT,T2,T1);
    if(v->io && (v->io->state_roots||v->io->state_workers)) vt_state_success(e);
    rv_ld(e,T1,VT_CHECKED);
    RV_OVER(RV_DIFFERENT,T1,0,vt_done(e,VT_OK));
    RV_OVER(RV_DIFFERENT,VT_FLAG,0,vt_done(e,VT_OK));
    rv_addi(e,T1,0,1);
    RV_OVER(RV_DIFFERENT,VT_FLAG,T1,vt_done(e,VT_FAIL));
    if(v->io && v->io->reports) {
        rv_ld(e,T0,VT_CHECKED);
        rv_addi(e,T1,0,VC_REPORT);
        RV_OVER(RV_DIFFERENT,T0,T1,
            rv_addi(e,T1,0,2);
            RV_OVER(RV_DIFFERENT,VT_FLAG,T1,vt_done(e,VT_OK)));
    }
    if(v->io && (v->io->extended||v->io->tickets)) vw_terminal(e);
    rv_addi(e,A1,0,RV_BAD);
    rv_sd(e,A1,VT_REASON); rv_sd(e,T2,VT_AT);
    vt_done(e,VT_ERROR);
    rv_here(e,&guard);
    vt_address(e,T1,e->boot->fault);
    RV_OVER(RV_DIFFERENT,T2,T1,
        rv_addi(e,T1,VT_LINK,-4); rv_sd(e,T1,VT_AT);
        rv_sd(e,A1,VT_REASON); vt_done(e,VT_ERROR));
    if(v->io) rv_j(e,0,v->io->serve);
    rv_here(e,&unexpected);
    rv_sd(e,T0,VT_REASON); rv_sd(e,T2,VT_AT);
    vt_done(e,VT_TRAP);
}

/* Visit each slot at most once. A timer that resumes the same task is
   recorded as an interrupt, but is not counted as a context switch. */
static void vt_choose(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->select_next);
    if(v->disk) rv_j(e,RA,v->poll);
    if(vt_serial(v)) vu_listen(e);
    rv_addi(e,16,SP,0);
    int scan=e->pc;
    rv_ld(e,SP,VT_NEXT);
    rv_ld(e,T0,VT_DONE);
    RvLocal live=rv_when(e,RV_SAME,T0,0);
    RV_OVER(RV_SAME,SP,16,rv_j(e,0,scan));
    if(v->disk) {
        /* A device completion can wake a sleeping task. While all are
           asleep, keep servicing the disk before cycle detection or WFI. */
        rv_li(e,T0,VD_BASE);
        vc_ld(e,T0,T0,VD_BUSY);
        RV_OVER(RV_SAME,T0,0,rv_j(e,0,v->select_next));
    }
    rv_j(e,0,v->io?v->io->cycle:v->report);
    rv_here(e,&live);
    if(v->disk) vd_dispatch(e);
    if(v->io) {
        vt_read(e,T0,VT_CAUSE);
        rv_addi(e,T1,0,8);
        RV_OVER(RV_DIFFERENT,T0,T1,rv_j(e,0,v->dispatch));
    }
    rv_i(e,3,T0,3,16,8*VT_DONE);
    RV_OVER(RV_SAME,SP,16,
        RV_OVER(RV_DIFFERENT,T0,0,
            rv_i(e,3,T1,3,16,8*VT_SWITCHES);
            rv_addi(e,T1,T1,1);
            rv_fields(e,FORM_S,0,0,3,16,T1,8*VT_SWITCHES)));
    rv_j(e,0,v->dispatch);
}

static void vt_field(RvEmit *e,int slot,int digits) {
    rv_ld(e,T0,slot);
    virt_hex(e,T0,digits);
}
static void vt_state_prefix(RvEmit *e) {
    RvLocal other=vt_other_type(e);
    rv_ld(e,T1,VT_FLAG);
    rv_i(e,19,T0,5,T0,8);
    rv_r(e,5,0,VC_MASK,T1,T0);
    virt_string(e," ");
    virt_hex(e,VC_MASK,16);
    rv_here(e,&other);
}
static void vt_report(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->report);
    vt_write(e,VT_IE,0);
    rv_li(e,SP,VT_CONTEXT);
    rv_addi(e,16,0,1);
    rv_addi(e,17,0,0);
    int line=e->pc;
    virt_string(e,"OMNIS TASK ");
    virt_hex(e,16,2);
    rv_ld(e,T0,VT_DONE);
    rv_addi(e,T1,0,VT_OK);
    RV_OVER(RV_DIFFERENT,T0,T1,
        virt_string(e," OK "); vt_field(e,VT_TYPE,2);
        if(v->io && v->io->lists) {
            rv_ld(e,T0,VT_TYPE);
            rv_addi(e,T1,0,VL_TAG);
            RV_OVER(RV_DIFFERENT,T0,T1,rv_j(e,0,v->io->list_report));
        }
        if(v->io && v->io->state_roots) vt_state_prefix(e);
        if(v->io && v->io->reports) vi_report_value(e);
        else { virt_string(e," "); vr_prefix(e); vt_field(e,A0,16); }
        if(v->io && v->io->lists) virt_label(e,&v->io->list_printed); );
    rv_ld(e,T0,VT_DONE);
    rv_addi(e,T1,0,VT_FAIL);
    RV_OVER(RV_DIFFERENT,T0,T1,
        if(v->uart_out) RV_OVER(RV_DIFFERENT,17,0,rv_addi(e,17,0,1));
        virt_string(e," FAIL "); vt_field(e,VT_TYPE,2);
        if(v->io) vc_reason(e); else virt_string(e," E_RANGE"));
    rv_ld(e,T0,VT_DONE);
    rv_addi(e,T1,0,VT_FAIL);
    RvLocal skip=rv_when(e,RV_AT_LEAST,T1,T0);
    rv_addi(e,T1,0,VT_ERROR);
    rv_addi(e,17,0,v->uart_out?RV_BAD:1);
    RV_OVER(RV_DIFFERENT,T0,T1,virt_string(e," ERR "));
    rv_ld(e,T0,VT_DONE);
    rv_addi(e,T1,0,VT_TRAP);
    RV_OVER(RV_DIFFERENT,T0,T1,virt_string(e," TRAP "));
    vt_field(e,VT_REASON,2);
    virt_string(e," "); vt_field(e,VT_AT,16);
    rv_here(e,&skip);
    virt_string(e,"\n");
    if(v->trace) {
        virt_string(e,"OMNIS SCHED "); virt_hex(e,16,2);
        virt_string(e," "); vt_field(e,VT_TICKS,16);
        virt_string(e," "); vt_field(e,VT_SWITCHES,16);
        virt_string(e,"\n");
    }
    rv_ld(e,SP,VT_NEXT);
    rv_addi(e,16,16,1);
    rv_addi(e,T0,0,v->count+1);
    RV_OVER(RV_SAME,16,T0,rv_j(e,0,line));
    if(v->io && v->trace) vc_summary(e);
    RV_OVER(RV_DIFFERENT,17,0,virt_finish(e,0));
    if(v->uart_out) {
        rv_addi(e,A1,17,0);
        virt_finish(e,1);
    }
    virt_label(e,&v->fatal);
    rv_addi(e,A1,0,RV_BAD);
    virt_finish(e,1);
}

static void vt_kernel(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    for(int k=0;k<v->count;k++) {
        CoreFunction *f=core_functions+v->roots[k];
        if(v->io) {
            if(k+1==v->file_in && (f->params!=1 || types[f->locals[0]].family!=F_FILE_SOURCE)) {
                if(f->params==1) rv_input_location(f,0);
                else location(f->source);
                om_fail("E_VIRT_FILE","%s 시작 함수에는 파일.읽기권한 입력 한 개가 필요합니다.",v->disk?"--disk-in":"--file-in");
            }
            if(k+1==v->uart_in || k+1==v->uart_out) vu_contract(f,k+1==v->uart_in,k+1==v->uart_out);
            rv_declaration(rv_output_node(f),f->result);
            Type payload=f->result;
            while(types[payload].family==F_RESULT) payload=types[payload].first;
            if(types[payload].family==F_FILE_READER)
                om_fail("E_VIRT_FILE","시작 작업은 읽기표를 외부로 내보낼 수 없습니다. 구역 안에서 읽은 값을 반환하세요.");
            if(vc_shape(f->result)>VC_CHECKED) v->io->extended=1;
            if(vc_state_layout(f->result)) v->io->state_roots=1;
            target_view.subject=0;
            if(vs_leaf(f->result)) v->io->causes=1;
            if(vi_report(f->result)) v->io->reports=1;
        } else virt_contract(e,f);
        if(types[f->result].family==F_ARRAY) {
            rv_declaration(rv_output_node(f),f->result);
            om_fail("E_RV_TYPE","독립 작업의 반환값으로 배열의 한 칸을 선택하세요.");
        }
    }
    vt_write(e,VT_IE,0);
    vt_vector(e,v->fatal);
    vt_write(e,VT_STATUS,0);
    vt_write(e,VT_EDELEG,0);
    vt_write(e,VT_IDELEG,0);
    vt_write(e,VT_SATP,0);
    /* Entry 0 supplies the lower bound. Entry 1 is RX TOR across the
       user text only. Entry 2 is a movable, non-executable RW NAPOT stack. */
    vt_write(e,VT_PMP,0);
    vt_code_bound(e,VT_LOW,v->complete);
    vt_code_bound(e,VT_HIGH,e->code?(int)vt_end(e->fixups->total):0);
    rv_li(e,T0,(VIRT_STACK>>2)|((RV_RAM_SIZE>>3)-1));
    vt_write(e,VT_LOCAL,T0);
    rv_li(e,T0,VT_CFG);
    vt_verified_write(e,VT_PMP);
    vt_seed(e);
    vt_dispatch(e);
    vt_trap(e);
    vt_choose(e);
    vt_report(e);
    if(v->io) {
        v->io->cursor=v->io->first;
        v->io->pending=v->io->roots;
        vc_monitor(e);
        vc_table(e);
    }
    if(v->uart_out) vu_diagnostic(e); else virt_tx(e);
    /* Keep each 4 KiB page under exactly one permission. Padding decodes
       as illegal instructions and can never contain kernel or stack bytes. */
    while(e->pc%RV_ELF) rv_word(e,0);
    virt_label(e,&v->complete);
    vt_system(e,0); /* normal return */
    virt_label(e,&e->boot->fault);
    vt_system(e,0); /* checked machine guard */
}
