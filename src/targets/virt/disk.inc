/* Single-hart virtio-mmio block transport, modern split queue. One
   in-flight read, no writes and no host calls. Descriptors, waiting
   serials, tags and pages are all outside the user PMP windows. */
#define VD_BASE 0x81000000u
#define VD_CONTROL 4096u
#define VD_CACHE (4u*VT_MAX_TASKS*FILE_CHUNK_LIMIT)
#define VD_LIMIT (UINT64_C(1)<<(64-VF_LENGTH))
#define VD_BUS 0x10001000u
enum { VD_Q=21, VD_DEV=22, VD_LINE=23, VD_NO=24, VD_VIEW=25, VD_STRICT=27, VD_TAG=29 };
/* Byte offsets in the control page. Words 21..63 hold monitor state. */
enum { VD_AVAIL=64, VD_USED=96, VD_HEADER=144, VD_STATUS=160, VD_META=512,
       VD_TAGS=1024, VD_WAIT=1536 };
enum { VD_PORT=21, VD_CAPACITY, VD_LENGTH, VD_BUSY, VD_DUE, VD_ACTIVE,
       VD_NUMBER, VD_OWNER, VD_SERIAL, VD_READS, VD_BAD, VD_PARKS, VD_OTHER, VD_SHARED, VD_END };
_Static_assert(4*16<=VD_AVAIL && VD_AVAIL+6+4*2<=VD_USED &&
               VD_USED+6+4*8<=VD_HEADER && VD_HEADER+16<=VD_STATUS &&
               VD_STATUS+8<=VD_PORT*8,"split queue overlaps request or control state");
_Static_assert(VT_STRIDE==512 && VT_MAX_TASKS==16 && FILE_CHUNK_LIMIT==4096 &&
               VD_END*8<=VD_META && VD_TAGS+4*VT_MAX_TASKS*8<=VD_WAIT &&
               VD_WAIT+8*VT_MAX_TASKS<=2048 &&
               VIRT_STACK+VT_MAX_TASKS*RV_RAM_SIZE<=VD_BASE &&
               VD_BASE+VD_CONTROL+VD_CACHE<=0x84000000u,"disk layout");

static void vd_require(RvEmit *e,enum RvTest relation,int a,int b) {
    RV_OVER(relation,a,b,rv_j(e,0,e->boot->tasks->disk_bad));
}
static void vd_get(RvEmit *e,int reg,int addr) {
    virt_fence(e);
    rv_i(e,3,reg,6,VD_DEV,addr);
}
static void vd_write(RvEmit *e,int addr,int reg) {
    virt_fence(e);
    rv_fields(e,FORM_S,0,0,2,VD_DEV,reg,addr);
}
static void vd_set(RvEmit *e,int addr,unsigned n) {
    rv_li(e,T0,n);
    vd_write(e,addr,T0);
}
static void vd_expect(RvEmit *e,int addr,unsigned n) {
    vd_get(e,T0,addr);
    rv_li(e,T1,n);
    vd_require(e,RV_SAME,T0,T1);
}
static void vd_count(RvEmit *e,int field) {
    vc_ld(e,T0,VD_Q,field);
    rv_addi(e,T0,T0,1);
    vc_sd(e,T0,VD_Q,field);
}
static void vd_descriptor(RvEmit *e,int i,unsigned addr,unsigned len,int flags,int next) {
    rv_li(e,T0,addr);
    vc_sd(e,T0,VD_Q,2*i);
    rv_li(e,T0,len|((uint64_t)flags<<32)|((uint64_t)next<<48));
    vc_sd(e,T0,VD_Q,2*i+1);
}

/* Discover exactly one block device. Other device IDs do not participate.
   Feature selectors 0 and 1 negotiate only RO and VERSION_1. */
static void vd_seed(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_li(e,VD_Q,VD_BASE);
    rv_addi(e,T0,VD_Q,0);
    rv_li(e,T1,VD_BASE+VD_CONTROL);
    vc_zero(e,T0,T1,8);
    rv_li(e,VD_DEV,VD_BUS);
    rv_li(e,16,4096);
    rv_li(e,17,VD_BUS+8*4096);
    int scan=e->pc;
    vd_get(e,T0,8);
    rv_addi(e,T1,0,2);
    RV_OVER(RV_DIFFERENT,T0,T1,
        vc_ld(e,T0,VD_Q,VD_PORT);
        vd_require(e,RV_SAME,T0,0);
        vc_sd(e,VD_DEV,VD_Q,VD_PORT));
    rv_r(e,0,0,VD_DEV,VD_DEV,16);
    RV_OVER(RV_SAME,VD_DEV,17,rv_j(e,0,scan));
    vc_ld(e,VD_DEV,VD_Q,VD_PORT);
    vd_require(e,RV_DIFFERENT,VD_DEV,0);
    vd_expect(e,0,0x74726976);
    vd_expect(e,4,2);
    vd_set(e,0x70,0);
    vd_expect(e,0x70,0);
    vd_set(e,0x70,1);
    vd_set(e,0x70,3);
    for(int i=0;i<2;i++) {
        int mask=i?1:32;
        vd_set(e,0x14,(unsigned)i);
        vd_get(e,T0,0x10);
        rv_i(e,19,T0,7,T0,mask);
        vd_require(e,RV_DIFFERENT,T0,0);
        vd_set(e,0x24,(unsigned)i);
        vd_set(e,0x20,(unsigned)mask);
    }
    vd_set(e,0x70,11);
    vd_expect(e,0x70,11);
    vd_set(e,0x30,0);
    vd_expect(e,0x44,0);
    vd_get(e,T0,0x34);
    rv_addi(e,T1,0,4);
    vd_require(e,RV_AT_LEAST,T0,T1);
    vd_set(e,0x38,4);
    vd_set(e,0x80,VD_BASE);          vd_set(e,0x84,0);
    vd_set(e,0x90,VD_BASE+VD_AVAIL); vd_set(e,0x94,0);
    vd_set(e,0xa0,VD_BASE+VD_USED);  vd_set(e,0xa4,0);
    vd_set(e,0x44,1);
    vd_expect(e,0x44,1);
    vd_set(e,0x70,15);
    vd_expect(e,0x70,15);
    vd_get(e,16,0xfc);
    vd_get(e,T0,0x100);
    vd_get(e,T1,0x104);
    rv_i(e,19,T1,1,T1,32);
    rv_r(e,6,0,17,T0,T1);
    vd_get(e,T0,0xfc);
    vd_require(e,RV_SAME,T0,16);
    vd_require(e,RV_DIFFERENT,17,0);
    vc_sd(e,17,VD_Q,VD_CAPACITY);

    /* All available entries select head zero. The first request reads
       just sector zero. Later requests also fill a private cache page. */
    rv_addi(e,T0,0,1);
    vc_sd(e,T0,VD_Q,VD_AVAIL/8); /* poll with NO_INTERRUPT */
    vd_descriptor(e,0,VD_BASE+VD_HEADER,16,1,1);
    vd_descriptor(e,1,VD_BASE+VD_META,512,3,3);
    vd_descriptor(e,3,VD_BASE+VD_STATUS,1,2,0);
    rv_j(e,RA,v->submit);
    int wait=e->pc;
    rv_j(e,RA,v->poll);
    vc_ld(e,T0,VD_Q,VD_BUSY);
    RV_OVER(RV_SAME,T0,0,rv_j(e,0,wait));

    vc_ld(e,T0,VD_Q,VD_META/8);
    rv_li(e,T1,UINT64_C(0x00314b5349444d4f)); /* OMDISK1 and NUL */
    vd_require(e,RV_SAME,T0,T1);
    vc_ld(e,16,VD_Q,VD_META/8+1);
    vc_ld(e,T0,VD_Q,VD_META/8+2);
    rv_i(e,19,T0,4,T0,-1);
    vd_require(e,RV_SAME,T0,16);
    rv_li(e,T0,VD_LIMIT);
    rv_r(e,3,0,T0,T0,16);
    vd_require(e,RV_SAME,T0,0);
    vc_sd(e,16,VD_Q,VD_LENGTH);
    rv_li(e,T0,4095);
    rv_r(e,0,0,T0,T0,16);
    rv_i(e,19,T0,5,T0,12);
    rv_i(e,19,T1,1,T0,3);
    rv_r(e,0,0,T0,T0,T1);
    rv_addi(e,T0,T0,1);
    vc_ld(e,T1,VD_Q,VD_CAPACITY);
    vd_require(e,RV_SAME,T0,T1);
    vd_descriptor(e,1,VD_BASE+VD_META,512,3,2);
    vd_descriptor(e,2,0,FILE_CHUNK_LIMIT,3,3);
    rv_li(e,SP,vt_context(v->file_in-1));
    rv_addi(e,T0,0,1);
    rv_sd(e,T0,A0);
}

/* The 16-bit ring index wraps independently of the 64-bit page number.
   There is only one head in flight, so the expected completion entry is
   always (avail.idx - 1) modulo four. */
static void vd_submit(RvEmit *e) {
    virt_label(e,&e->boot->tasks->submit);
    vc_ld(e,VD_DEV,VD_Q,VD_PORT);
    rv_li(e,T0,VT_MTIME);
    rv_i(e,3,T0,3,T0,0);
    rv_li(e,T1,30u*1000000u*VT_TICKS_US);
    rv_r(e,0,0,T0,T0,T1);
    vc_sd(e,T0,VD_Q,VD_DUE);
    rv_addi(e,T0,0,1);
    vc_sd(e,T0,VD_Q,VD_BUSY);
    rv_addi(e,T0,0,-1);
    vc_sd(e,T0,VD_Q,VD_STATUS/8);
    rv_i(e,3,T0,5,VD_Q,VD_AVAIL+2);
    rv_addi(e,T0,T0,1);
    virt_fence(e);
    rv_fields(e,FORM_S,0,0,1,VD_Q,T0,VD_AVAIL+2);
    vd_write(e,0x50,0);
    virt_fence(e);
    rv_i(e,0x67,0,0,RA,0);
}
/* Publish a page only after status, size, logical position and checksum
   agree. A negative tag remembers one failed read for its waiting caller.
   A cancelled request may complete after its slot has been reused. */
static void vd_complete(RvEmit *e) {
    vc_ld(e,VD_TAG,VD_Q,VD_ACTIVE);
    vc_ld(e,VD_NO,VD_Q,VD_NUMBER);
    rv_li(e,T1,4609);
    RvLocal short_read=rv_when(e,RV_DIFFERENT,17,T1);
    RvLocal failed=rv_when(e,RV_DIFFERENT,18,0);
    vc_ld(e,T0,VD_Q,VD_META/8);
    RvLocal wrong=rv_when(e,RV_DIFFERENT,T0,VD_NO);
    vc_ld(e,16,VD_Q,4); /* data address of descriptor 2 */
    rv_li(e,T0,FILE_CHUNK_LIMIT);
    rv_r(e,0,0,17,16,T0);
    rv_addi(e,18,0,1);
    rv_addi(e,19,0,0);
    int sum=e->pc;
    rv_i(e,3,T0,4,16,0);
    rv_r(e,0,0,18,18,T0);
    rv_r(e,0,0,19,19,18);
    rv_addi(e,16,16,1);
    RV_OVER(RV_SAME,16,17,rv_j(e,0,sum));
    rv_li(e,T0,65521);
    rv_r(e,7,1,18,18,T0);
    rv_r(e,7,1,19,19,T0);
    rv_i(e,19,19,1,19,16);
    rv_r(e,6,0,18,18,19);
    vc_ld(e,T0,VD_Q,VD_META/8+1);
    RvLocal valid=rv_when(e,RV_SAME,T0,18);
    rv_here(e,&wrong);
    rv_here(e,&failed);
    rv_here(e,&short_read);
    vd_count(e,VD_BAD);
    rv_i(e,19,VD_NO,4,VD_NO,-1);
    rv_here(e,&valid);
    vc_ld(e,T0,VD_Q,VD_OWNER);
    vc_ld(e,T0,T0,VC_SERIAL);
    vc_ld(e,T1,VD_Q,VD_SERIAL);
    RV_OVER(RV_DIFFERENT,T0,T1,vc_sd(e,VD_NO,VD_TAG,0));

    /* Wake only serials parked by this device. Channel and ticket
       sleepers share VC_SLEEP and must retain their own wakeup rules. */
    rv_li(e,16,VT_CONTEXT);
    rv_li(e,17,VC_GLOBAL);
    rv_addi(e,18,VD_Q,VD_WAIT);
    int wake=e->pc;
    vc_ld(e,T0,18,0);
    RvLocal skip=rv_when(e,RV_SAME,T0,0);
    vc_sd(e,0,18,0);
    vc_ld(e,T1,16,VC_SERIAL);
    RvLocal stale=rv_when(e,RV_DIFFERENT,T0,T1);
    vc_ld(e,T0,16,VT_DONE);
    rv_addi(e,T1,0,VC_SLEEP);
    RV_OVER(RV_DIFFERENT,T0,T1,vc_sd(e,0,16,VT_DONE));
    rv_here(e,&stale);
    rv_here(e,&skip);
    rv_addi(e,16,16,VT_STRIDE);
    rv_addi(e,18,18,8);
    RV_OVER(RV_SAME,16,17,rv_j(e,0,wake));
}

static void vd_poll(RvEmit *e) {
    virt_label(e,&e->boot->tasks->poll);
    rv_li(e,VD_Q,VD_BASE);
    vc_ld(e,T0,VD_Q,VD_BUSY);
    RV_OVER(RV_DIFFERENT,T0,0,rv_i(e,0x67,0,0,RA,0));
    virt_fence(e);
    rv_i(e,3,T0,5,VD_Q,VD_AVAIL+2);
    rv_i(e,3,T1,5,VD_Q,VD_USED+2);
    RvLocal ready=rv_when(e,RV_SAME,T0,T1);
    rv_li(e,T0,VT_MTIME);
    rv_i(e,3,T0,3,T0,0);
    vc_ld(e,T1,VD_Q,VD_DUE);
    rv_r(e,0,32,T0,T0,T1);
    RV_OVER(RV_AT_LEAST,T0,0,rv_i(e,0x67,0,0,RA,0));
    rv_j(e,0,e->boot->tasks->disk_bad);
    rv_here(e,&ready);
    virt_fence(e);
    rv_addi(e,T0,T0,-1);
    rv_i(e,19,T0,7,T0,3);
    rv_i(e,19,T0,1,T0,3);
    rv_r(e,0,0,T0,T0,VD_Q);
    rv_i(e,3,T1,6,T0,VD_USED+4);
    vd_require(e,RV_SAME,T1,0);
    rv_i(e,3,17,6,T0,VD_USED+8);
    rv_i(e,3,18,4,VD_Q,VD_STATUS);
    vc_ld(e,VD_DEV,VD_Q,VD_PORT);
    vd_get(e,T0,0x60);
    rv_i(e,19,T1,7,T0,2);
    vd_require(e,RV_SAME,T1,0); /* no live configuration changes */
    vd_write(e,0x64,T0);
    vd_expect(e,0x70,15);
    vc_sd(e,0,VD_Q,VD_BUSY);
    vc_ld(e,T0,VD_Q,VD_ACTIVE);
    RvLocal data=rv_when(e,RV_DIFFERENT,T0,0);
    rv_addi(e,T1,0,513);
    vd_require(e,RV_SAME,17,T1);
    vd_require(e,RV_SAME,18,0);
    rv_i(e,0x67,0,0,RA,0);
    rv_here(e,&data);
    vd_complete(e);
    rv_i(e,0x67,0,0,RA,0);
}

/* A suspended request retains its arguments at the same verified ECALL.
   Returning to that site costs no extra language fuel. A cache hit
   preserves the operand registers and never enters the scheduler. */
static void vd_ensure(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->ensure);
    rv_li(e,VD_Q,VD_BASE);
    rv_i(e,19,VD_TAG,1,VD_LINE,3);
    rv_r(e,0,0,VD_TAG,VD_TAG,VD_Q);
    rv_addi(e,VD_TAG,VD_TAG,VD_TAGS);
    vc_ld(e,T0,VD_TAG,0);
    RV_OVER(RV_DIFFERENT,T0,VD_NO,rv_i(e,0x67,0,0,RA,0));
    rv_i(e,19,T0,4,T0,-1);
    RV_OVER(RV_DIFFERENT,T0,VD_NO,
        vc_sd(e,0,VD_TAG,0);
        RV_OVER(RV_SAME,VD_STRICT,0,rv_j(e,0,v->disk_fault));
        vf_error(e,FILE_READ_FAILED));
    vc_ld(e,T0,VD_Q,VD_BUSY);
    vc_ld(e,T1,VD_Q,VD_ACTIVE);
    rv_r(e,4,0,T1,T1,VD_TAG);
    rv_i(e,19,T1,3,T1,1);
    rv_r(e,7,0,T0,T0,T1);
    RvLocal filling=rv_when(e,RV_DIFFERENT,T0,0);
    /* A different task can already hold this verified immutable page.
       Copy into our own window before returning so a later comparison
       cannot evict the first operand. Never touch an in-flight destination. */
    rv_addi(e,28,VD_Q,VD_TAGS);
    rv_addi(e,30,28,VT_MAX_TASKS*4*8);
    int scan=e->pc;
    vc_ld(e,T0,28,0);
    RvLocal miss=rv_when(e,RV_DIFFERENT,T0,VD_NO);
    rv_addi(e,T0,VD_Q,VD_TAGS);
    rv_r(e,0,32,28,28,T0);
    rv_i(e,19,28,1,28,9); /* byte offset in tag table times 512 */
    rv_i(e,19,30,1,VD_LINE,12);
    rv_li(e,T1,VD_BASE+VD_CONTROL);
    rv_r(e,0,0,28,28,T1);
    rv_r(e,0,0,30,30,T1);
    rv_li(e,31,FILE_CHUNK_LIMIT);
    rv_r(e,0,0,31,31,30);
    int copy=e->pc;
    for(int j=0;j<8;j++) {
        vc_ld(e,T0,28,j);
        vc_sd(e,T0,30,j);
    }
    rv_addi(e,28,28,64);
    rv_addi(e,30,30,64);
    RV_OVER(RV_SAME,30,31,rv_j(e,0,copy));
    vc_sd(e,VD_NO,VD_TAG,0);
    vd_count(e,VD_SHARED);
    rv_i(e,0x67,0,0,RA,0);
    rv_here(e,&miss);
    rv_addi(e,28,28,8);
    RV_OVER(RV_SAME,28,30,rv_j(e,0,scan));
    vc_ld(e,T0,VD_Q,VD_BUSY);
    RvLocal busy=rv_when(e,RV_DIFFERENT,T0,0);
    vc_sd(e,0,VD_TAG,0);
    vc_sd(e,VD_TAG,VD_Q,VD_ACTIVE);
    vc_sd(e,VD_NO,VD_Q,VD_NUMBER);
    vc_sd(e,SP,VD_Q,VD_OWNER);
    rv_ld(e,T0,VC_SERIAL);
    vc_sd(e,T0,VD_Q,VD_SERIAL);
    /* Page numbers start at one. Each record is one metadata sector
       followed by eight sectors of data. */
    rv_i(e,19,T0,1,VD_NO,3);
    rv_r(e,0,0,T0,T0,VD_NO);
    rv_addi(e,T0,T0,-8);
    vc_sd(e,T0,VD_Q,VD_HEADER/8+1);
    rv_i(e,19,T0,1,VD_LINE,12);
    rv_li(e,T1,VD_BASE+VD_CONTROL);
    rv_r(e,0,0,T0,T0,T1);
    vc_sd(e,T0,VD_Q,4);
    vd_count(e,VD_READS);
    rv_j(e,RA,v->submit);
    rv_here(e,&busy);
    rv_here(e,&filling);
    rv_li(e,T0,VT_CONTEXT);
    rv_r(e,0,32,T0,SP,T0);
    rv_i(e,19,T0,5,T0,6); /* context index times 8 */
    rv_r(e,0,0,T0,T0,VD_Q);
    rv_ld(e,T1,VC_SERIAL);
    vc_sd(e,T1,T0,VD_WAIT/8);
    vd_count(e,VD_PARKS);
    rv_addi(e,T0,0,VC_SLEEP);
    rv_sd(e,T0,VT_DONE);
    rv_j(e,0,v->select_next);
}

/* Each task has two independent windows so comparing two unaligned
   slices cannot evict the first operand while fetching the second.
   A single slice crosses at most one block boundary. */
static void vd_window(RvEmit *e,int offset,int length,int side,int strict) {
    VirtTasks *v=e->boot->tasks;
    rv_li(e,T0,VT_CONTEXT);
    rv_r(e,0,32,VD_LINE,SP,T0);
    rv_i(e,19,VD_LINE,5,VD_LINE,7);
    rv_i(e,19,VD_NO,5,offset,12);
    if(side<0) {
        /* Ordinary reads rotate across all four lines. A producer can get
           ahead of its receiver without immediately evicting the packet.
           A spanning read needs a contiguous pair and starts at line 0. */
        rv_addi(e,T0,offset,0);
        vr_slice(e,T0,0,12,0);
        rv_r(e,0,0,T0,T0,length);
        rv_li(e,T1,FILE_CHUNK_LIMIT+1);
        RV_OVER(RV_AT_LEAST,T0,T1,
            rv_i(e,19,T0,7,VD_NO,3);
            rv_r(e,0,0,VD_LINE,VD_LINE,T0));
    } else if(side) rv_addi(e,VD_LINE,VD_LINE,side);
    rv_addi(e,VD_NO,VD_NO,1);
    rv_addi(e,VD_STRICT,0,strict);
    rv_j(e,RA,v->ensure);
    rv_i(e,19,VD_VIEW,1,VD_LINE,12);
    rv_li(e,T0,VD_BASE+VD_CONTROL);
    rv_r(e,0,0,VD_VIEW,VD_VIEW,T0);
    rv_addi(e,T0,offset,0);
    vr_slice(e,T0,0,12,0);
    rv_r(e,0,0,VD_VIEW,VD_VIEW,T0);
    rv_r(e,0,0,T0,T0,length);
    rv_li(e,T1,FILE_CHUNK_LIMIT);
    RV_OVER(RV_AT_LEAST,T1,T0,
        rv_addi(e,VD_LINE,VD_LINE,1);
        rv_addi(e,VD_NO,VD_NO,1);
        rv_j(e,RA,v->ensure));
}
/* Negative tags describe a particular request, never a later task
   using the same physical slot. Valid immutable pages can be shared. */
static void vd_new_task(RvEmit *e) {
    rv_li(e,T0,VD_BASE+VD_TAGS);
    rv_i(e,19,T1,1,27,5);
    rv_r(e,0,0,T0,T0,T1);
    for(int i=0;i<4;i++) {
        vc_ld(e,T1,T0,i);
        RV_OVER(RV_AT_LEAST,T1,0,vc_sd(e,0,T0,i));
    }
}
static void vd_dispatch(RvEmit *e) {
    vc_ld(e,T0,VD_Q,VD_BUSY);
    RV_OVER(RV_SAME,T0,0,vd_count(e,VD_OTHER));
}
static void vd_summary(RvEmit *e) {
    virt_string(e,"OMNIS DISK");
    rv_li(e,VD_Q,VD_BASE);
    for(int key=VD_READS;key<VD_END;key++) {
        virt_string(e," ");
        vc_ld(e,T0,VD_Q,key);
        virt_hex(e,T0,16);
    }
    virt_string(e,"\n");
}
static void vd_monitor(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    vd_submit(e);
    vd_poll(e);
    vd_ensure(e);
    virt_label(e,&v->disk_fault);
    virt_string(e,"OMNIS ERR DISK_VALUE ");
    rv_ld(e,T0,VT_PC); virt_hex(e,T0,16);
    virt_string(e,"\n");
    rv_j(e,0,v->fatal);
    virt_label(e,&v->disk_bad);
    virt_string(e,"OMNIS ERR DISK_INPUT\n");
    rv_j(e,0,v->fatal);
}
