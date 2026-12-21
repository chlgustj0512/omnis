/* A separate, immutable boot image. Only the monitor has access to this
   memory. A descriptor is relative to the checked payload, never an address.
   Nothing in a user stack can select a different memory region or file. */
#define VF_BASE 0x81000000u
#define VF_DATA (VF_BASE+16u)
_Static_assert(VIRT_STACK+VT_MAX_TASKS*RV_RAM_SIZE<=VF_BASE &&
               VF_DATA+VF_LIMIT<0x84000000u,"file image outside guest RAM");

static void vf_seed(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_li(e,16,VF_BASE);
    vc_ld(e,T0,16,0);
    rv_li(e,T1,UINT64_C(0x0031454c49464d4f)); /* OMFILE1 followed by NUL */
    RvLocal missing=rv_when(e,RV_DIFFERENT,T0,T1);
    rv_i(e,3,17,6,16,8); /* LWU byte count */
    rv_li(e,T0,VF_LIMIT);
    rv_r(e,3,0,T0,T0,17);
    RvLocal large=rv_when(e,RV_DIFFERENT,T0,0);
    rv_addi(e,18,16,16);
    rv_r(e,0,0,19,18,17);
    rv_i(e,3,T0,4,19,0);
    rv_addi(e,T1,0,0xa5);
    RvLocal short_file=rv_when(e,RV_DIFFERENT,T0,T1);

    /* Adler-32 detects accidental damage, not malicious replacement.
       At most 2^24 bytes, so even the unreduced second sum fits in 64 bits. */
    rv_addi(e,20,0,1);
    rv_addi(e,21,0,0);
    RvLocal empty=rv_when(e,RV_SAME,18,19);
    int loop=e->pc;
    rv_i(e,3,T0,4,18,0);
    rv_r(e,0,0,20,20,T0);
    rv_r(e,0,0,21,21,20);
    rv_addi(e,18,18,1);
    RV_OVER(RV_SAME,18,19,rv_j(e,0,loop));
    rv_here(e,&empty);
    rv_li(e,T0,65521);
    rv_r(e,7,1,20,20,T0);
    rv_r(e,7,1,21,21,T0);
    rv_i(e,19,21,1,21,16);
    rv_r(e,6,0,20,20,21);
    rv_i(e,3,T1,6,16,12);
    RvLocal valid=rv_when(e,RV_SAME,20,T1);
    rv_here(e,&short_file);
    rv_here(e,&large);
    rv_here(e,&missing);
    virt_string(e,"OMNIS ERR FILE_INPUT\n");
    rv_j(e,0,v->fatal);
    rv_here(e,&valid);
    rv_li(e,SP,vt_context(v->file_in-1));
    rv_addi(e,T0,0,1);
    rv_sd(e,T0,A0);
}

static void vf_error(RvEmit *e,int code) {
    rv_li(e,T0,(unsigned)vc_symbol(e->boot->tasks->io,file_error_code(code),0));
    vc_result(e,T0,1);
}

#include "targets/virt/disk.inc"

/* Only images with an explicit move need distinct leases for two opens
   by the same scope. Keep this private table below the serial log. The
   guest receives the versioned slot number, never the owner address. */
enum { VF_SLOTS=64, VF_STRIDE=32, VF_KEY=0, VF_BINDING, VF_LIFETIME };
#define VF_LEASES (VU_LOG-VF_SLOTS*VF_STRIDE)
_Static_assert(VF_SLOTS==64 && VF_STRIDE==32 &&
               VI_END+VC_CAP*8*(2*VR_EXTRA+1)<=VF_LEASES,"reader table overlaps records");

static void vf_init_leases(RvEmit *e) {
    rv_li(e,VC_CELL,VF_LEASES);
    rv_li(e,T1,VU_LOG);
    rv_addi(e,T0,0,0);
    int loop=e->pc;
    vc_sd(e,T0,VC_CELL,VF_KEY);
    vc_sd(e,0,VC_CELL,VF_BINDING);
    rv_addi(e,T0,T0,1);
    rv_addi(e,VC_CELL,VC_CELL,VF_STRIDE);
    RV_OVER(RV_SAME,VC_CELL,T1,rv_j(e,0,loop));
}

/* A host close runs just before the newest cleanup already registered
   at open or transfer. Immutable inputs need no scheduled close: the
   lifetime ends when that cleanup leaves the queue, or at scope exit
   if there was none. Newer cleanups can still borrow this reader. */
static int vf_binding(RvEmit *e) {
    if(!e->boot->tasks->io->ordered_readers) return VC_OWNER;
    vc_ld(e,17,VC_OWNER,VS_DEFER);
    RV_OVER(RV_DIFFERENT,17,0,rv_addi(e,17,VC_OWNER,0));
    return 17;
}

/* vc_slot keeps the high bit free. A running cleanup may open readers
   of its own without reviving the reader that expired on its entry.
   Only queued bindings have negative keys. */
static void vf_lifetime(RvEmit *e,int binding,int dest) {
    vc_ld(e,dest,binding,VC_SERIAL);
    if(!e->boot->tasks->io->ordered_readers) return;
    vc_ld(e,14,binding,VT_DONE);
    rv_addi(e,14,14,-VS_QUEUED);
    RV_OVER(RV_DIFFERENT,14,0,rv_i(e,19,dest,4,dest,-1));
}

/* Resolve x17 only after validating the key against the current slot. */
static void vf_resolve_owner(RvEmit *e,int key) {
    if(e->boot->tasks->io->ordered_readers)
        RV_OVER(RV_AT_LEAST,key,0,vc_ld(e,17,17,VS_OWNER));
}

/* Return the owner's context in x17 or zero. Completed owners release
   their immutable snapshot slots lazily. A recycled context must also
   match its issuing serial, even if it is active again. */
static void vf_live_owner(RvEmit *e) {
    vc_ld(e,17,VC_CELL,VF_BINDING);
    RvLocal unused=rv_when(e,RV_SAME,17,0);
    vc_ld(e,T0,VC_CELL,VF_LIFETIME);
    vf_lifetime(e,17,T1);
    RvLocal reused=rv_when(e,RV_DIFFERENT,T0,T1);
    vf_resolve_owner(e,T0);
    vc_ld(e,T0,17,VT_DONE);
    RvLocal live=rv_when(e,RV_SAME,T0,0);
    rv_addi(e,T1,0,VC_SLEEP);
    RvLocal sleeping=rv_when(e,RV_SAME,T0,T1);
    rv_addi(e,T1,0,VS_DRAIN);
    RvLocal draining=rv_when(e,RV_SAME,T0,T1);
    rv_here(e,&reused);
    rv_addi(e,17,0,0);
    rv_here(e,&draining);
    rv_here(e,&sleeping);
    rv_here(e,&live);
    rv_here(e,&unused);
}

/* The single-hart monitor cannot be interrupted during commit. Check
   for exhaustion before the first store. No allocation or I/O on move. */
static void vf_issue(RvEmit *e) {
    vc_ld(e,16,VC_CELL,VF_KEY);
    rv_addi(e,18,16,VF_SLOTS);
    rv_r(e,3,0,T0,18,16); /* unsigned carry */
    RV_OVER(RV_SAME,T0,0,vf_error(e,FILE_NO_ROOM));
    int binding=vf_binding(e);
    vf_lifetime(e,binding,T0);
    vc_sd(e,T0,VC_CELL,VF_LIFETIME);
    vc_sd(e,binding,VC_CELL,VF_BINDING);
    vc_sd(e,18,VC_CELL,VF_KEY);
    vc_result(e,18,0);
}

static void vf_open_slot(RvEmit *e) {
    rv_li(e,VC_CELL,VF_LEASES);
    rv_li(e,19,VU_LOG);
    int loop=e->pc;
    vf_live_owner(e);
    RvLocal available=rv_when(e,RV_SAME,17,0);
    rv_addi(e,VC_CELL,VC_CELL,VF_STRIDE);
    RV_OVER(RV_SAME,VC_CELL,19,rv_j(e,0,loop));
    vf_error(e,FILE_NO_ROOM);
    rv_here(e,&available);
    vf_issue(e);
}

/* A valid lease names a live owner in this file root. Programs with
   no move instruction use a single lifetime key without a lease table. */
static void vf_reader(RvEmit *e) {
    if(e->boot->tasks->io->moves) {
        rv_ld(e,16,A0);
        rv_i(e,19,VC_CELL,7,16,VF_SLOTS-1);
        rv_i(e,19,VC_CELL,1,VC_CELL,5);
        rv_li(e,T0,VF_LEASES);
        rv_r(e,0,0,VC_CELL,VC_CELL,T0);
        vc_ld(e,T0,VC_CELL,VF_KEY);
        RV_OVER(RV_SAME,T0,16,vf_error(e,FILE_EXPIRED));
        vf_live_owner(e);
        RV_OVER(RV_DIFFERENT,17,0,vf_error(e,FILE_EXPIRED));
        vc_ld(e,T0,17,VC_ROOT);
        rv_ld(e,T1,VC_ROOT);
        RV_OVER(RV_SAME,T0,T1,vf_error(e,FILE_EXPIRED));
        return;
    }
    rv_ld(e,16,A0);
    rv_li(e,17,VT_CONTEXT);
    rv_li(e,18,VC_GLOBAL);
    int scan=e->pc;
    vf_lifetime(e,17,T0);
    RvLocal found=rv_when(e,RV_SAME,T0,16);
    rv_addi(e,17,17,VT_STRIDE);
    RV_OVER(RV_SAME,17,18,rv_j(e,0,scan));
    vf_error(e,FILE_EXPIRED);
    rv_here(e,&found);
    vf_resolve_owner(e,T0);
    vc_ld(e,T0,17,VC_ROOT);
    rv_ld(e,T1,VC_ROOT);
    RV_OVER(RV_SAME,T0,T1,vf_error(e,FILE_EXPIRED));
    vc_ld(e,T0,17,VS_KIND);
    RV_OVER(RV_DIFFERENT,T0,0,vf_error(e,FILE_EXPIRED));
    vc_ld(e,T0,17,VT_DONE);
    RvLocal live=rv_when(e,RV_SAME,T0,0);
    rv_addi(e,T1,0,VC_SLEEP);
    RvLocal waiting=rv_when(e,RV_SAME,T0,T1);
    rv_addi(e,T1,0,VS_DRAIN);
    RV_OVER(RV_SAME,T0,T1,vf_error(e,FILE_EXPIRED));
    rv_here(e,&waiting);
    rv_here(e,&live);
}

/* The same rules as file_can_handoff: allow an active scope, including
   one blocked on a child. Neither cleanup nor cancellation can acquire
   a new obligation. VS_EXIT is set while draining existing obligations. */
static void vf_can_handoff(RvEmit *e,int error) {
    RV_OVER(RV_DIFFERENT,VC_OWNER,0,vf_error(e,error));
    vc_ld(e,T0,VC_OWNER,VS_KIND);
    rv_addi(e,T1,0,VS_SCOPE);
    RV_OVER(RV_SAME,T0,T1,vf_error(e,error));
    vc_ld(e,T0,VC_OWNER,VS_EXIT);
    RV_OVER(RV_SAME,T0,0,vf_error(e,error));
    vc_ld(e,T0,VC_OWNER,VW_CANCEL);
    RV_OVER(RV_SAME,T0,0,vf_error(e,error));
}

static void vf_move(RvEmit *e) {
    /* Error order matters. Failure must leave the old key valid. */
    vf_reader(e);
    vs_owner(e,VC_OWNER);
    RV_OVER(RV_SAME,VC_OWNER,17,vf_error(e,FILE_NOT_OWNER));
    vf_can_handoff(e,FILE_NOT_OWNER);
    rv_ld(e,16,A1);
    int parent=e->pc;
    vc_ld(e,VC_OWNER,VC_OWNER,VS_OWNER);
    RV_OVER(RV_DIFFERENT,VC_OWNER,0,vf_error(e,FILE_NO_RECEIVER));
    vc_ld(e,T0,VC_OWNER,VC_SERIAL);
    RV_OVER(RV_SAME,T0,16,rv_j(e,0,parent));
    vf_can_handoff(e,FILE_NO_RECEIVER);
    vf_issue(e);
}

static void vf_read(RvEmit *e,CoreOp op) {
    vf_reader(e);
    rv_ld(e,16,A1);
    RV_OVER(RV_AT_LEAST,16,0,vf_error(e,FILE_BAD_OFFSET));
    if(op==IR_FILE_CHUNK_MAX) {
        /* Validate before the EOF test, in the same order as the host. */
        rv_ld(e,T1,A0+2);
        rv_addi(e,T0,0,1);
        RV_OVER(RV_AT_LEAST,T1,T0,vf_error(e,FILE_BAD_LENGTH));
    }
    int disk=e->boot->tasks->disk;
    if(disk) {
        rv_li(e,VD_Q,VD_BASE);
        vc_ld(e,18,VD_Q,VD_LENGTH);
    } else {
        rv_li(e,17,VF_DATA);
        rv_i(e,3,18,6,17,-8);
    }
    rv_r(e,3,0,T0,16,18);
    RV_OVER(RV_DIFFERENT,T0,0,vc_result(e,0,2)); /* ok(none) */
    if(op!=IR_FILE_BYTE) {
        rv_r(e,0,32,18,18,16);
        rv_li(e,T0,FILE_CHUNK_LIMIT);
        RV_OVER(RV_AT_LEAST,T0,18,rv_addi(e,18,T0,0));
        if(op==IR_FILE_CHUNK_MAX) {
            rv_ld(e,T1,A0+2);
            RV_OVER(RV_AT_LEAST,T1,18,rv_addi(e,18,T1,0));
        }
        if(disk) vd_window(e,16,18,-1,0);
        rv_i(e,19,16,1,16,VF_LENGTH);
        rv_r(e,6,0,T0,16,18);
    } else {
        if(disk) {
            rv_addi(e,18,0,1);
            vd_window(e,16,18,-1,0);
            rv_i(e,3,T0,4,VD_VIEW,0);
        } else {
            rv_r(e,0,0,17,17,16);
            rv_i(e,3,T0,4,17,0);
        }
    }
    vc_result(e,T0,0);
}

/* Check both ends before touching any byte, even for a malformed value.
   A right shift leaves at most 51 offset bits, so end cannot wrap. */
static void vf_slice(RvEmit *e,int arg,int start,int length) {
    int deny=e->boot->tasks->io->deny;
    rv_ld(e,length,arg);
    rv_i(e,19,start,5,length,VF_LENGTH);
    vr_slice(e,length,0,VF_LENGTH,0);
    RV_OVER(RV_DIFFERENT,length,0,rv_j(e,0,deny));
    rv_li(e,T0,FILE_CHUNK_LIMIT);
    RV_OVER(RV_AT_LEAST,T0,length,rv_j(e,0,deny));
    if(e->boot->tasks->disk) {
        rv_li(e,T0,VD_BASE);
        vc_ld(e,T1,T0,VD_LENGTH);
    } else {
        rv_li(e,T0,VF_DATA);
        rv_i(e,3,T1,6,T0,-8);
    }
    rv_r(e,0,0,20,start,length);
    RV_OVER(RV_AT_LEAST,T1,20,rv_j(e,0,deny));
    if(!e->boot->tasks->disk) rv_r(e,0,0,start,start,T0);
}

/* Pure byte access resumes with the original timer deadline. It cannot
   starve other tasks by resetting its time slice on every element. */
static void vf_value(RvEmit *e,int value,int absent) {
    rv_sd(e,value,A0);
    rv_addi(e,T0,0,absent);
    rv_sd(e,T0,VT_FLAG);
    vc_advance(e,SP);
    rv_addi(e,T2,0,1);
    rv_j(e,0,e->boot->tasks->resume);
}
static void vf_request(RvEmit *e,CoreInst *i) {
    VirtTasks *v=e->boot->tasks;
    rv_ld(e,T0,VC_ROOT);
    rv_li(e,T1,vt_context(v->file_in-1));
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->io->deny));
    if(i->op==IR_FILE_OPEN) {
        rv_ld(e,T0,A0);
        rv_addi(e,T1,0,1);
        RV_OVER(RV_SAME,T0,T1,rv_j(e,0,v->io->deny));
        vs_owner(e,VC_OWNER);
        RV_OVER(RV_DIFFERENT,VC_OWNER,0,vf_error(e,FILE_NO_SCOPE));
        if(v->io->moves) vf_open_slot(e);
        else {
            vf_lifetime(e,vf_binding(e),T0);
            vc_result(e,T0,0);
        }
    } else if(i->op==IR_FILE_RECEIVE) {
        vs_owner(e,VC_OWNER);
        vf_can_handoff(e,FILE_NO_SCOPE);
        vc_ld(e,T0,VC_OWNER,VC_SERIAL);
        vc_result(e,T0,0);
    } else if(i->op==IR_FILE_MOVE) {
        rv_j(e,0,v->io->move);
    } else if(i->op==IR_FILE_BYTE||i->op==IR_FILE_CHUNK||i->op==IR_FILE_CHUNK_MAX) {
        vf_read(e,i->op);
    } else {
        vf_slice(e,A0,16,17);
        if(i->op==IR_CHUNK_AT) {
            rv_ld(e,18,A1);
            rv_r(e,3,0,T0,18,17); /* unsigned also rejects negative indexes */
            RV_OVER(RV_DIFFERENT,T0,0,vf_value(e,0,1));
            rv_r(e,0,0,16,16,18);
            if(v->disk) {
                rv_addi(e,17,0,1);
                vd_window(e,16,17,-1,1);
                rv_i(e,3,T0,4,VD_VIEW,0);
            } else rv_i(e,3,T0,4,16,0);
            vf_value(e,T0,0);
        } else {
            core_require(i->op==IR_BINARY);
            int same=equal(i->primitive,"=");
            if(!same&&!equal(i->primitive,"!="))
                om_fail("E_VIRT_FILE","조각은 같음과 다름만 비교할 수 있습니다.");
            vf_slice(e,A1,18,19);
            RvLocal lengths=rv_when(e,RV_DIFFERENT,17,19);
            if(v->disk) {
                vd_window(e,16,17,0,1);
                rv_addi(e,16,VD_VIEW,0);
                vd_window(e,18,19,2,1);
                rv_addi(e,18,VD_VIEW,0);
            }
            int loop=e->pc;
            rv_i(e,3,T0,4,16,0);
            rv_i(e,3,T1,4,18,0);
            RvLocal mismatch=rv_when(e,RV_DIFFERENT,T0,T1);
            rv_addi(e,16,16,1);
            rv_addi(e,18,18,1);
            rv_addi(e,17,17,-1);
            RV_OVER(RV_SAME,17,0,rv_j(e,0,loop));
            vc_constant(e,same,0);
            rv_here(e,&mismatch);
            rv_here(e,&lengths);
            vc_constant(e,!same,0);
        }
    }
}
