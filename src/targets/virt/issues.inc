/* Links in the private table are one-based. User values carry a list/item
   tag, the issuing root's task serial and a zero-based slot. A recycled
   slot alone can never name its new contents. */
enum { VI_MAX=256, VI_ROOT=0, VI_ID, VI_KIND, VI_TYPE, VI_FLAG, VI_VALUE, VI_HEAD, VI_NEXT };
enum { VI_SEQUENCE=VS_LINK, VI_SERIAL=VS_LEAF };
#define VI_BASE VW_END
#define VI_STACK (VI_BASE+VI_MAX*64)
#define VI_END (VI_STACK+VT_MAX_TASKS*8)
_Static_assert(VI_END<=VIRT_STACK && VI_NEXT==7,"issue links and report stack");

static void vw_values(RvEmit *e);
static void vw_right(RvEmit *e,int arg,Type type);
static void vi_index(RvEmit *e,int index) {
    rv_i(e,19,VC_CELL,1,index,6);
    rv_li(e,T0,VI_BASE-64);
    rv_r(e,0,0,VC_CELL,VC_CELL,T0);
}
static void vi_read(RvEmit *e,int deny) {
    rv_addi(e,T0,0,1);
    RV_OVER(RV_AT_LEAST,VC_ID,T0,rv_j(e,0,deny));
    rv_addi(e,T0,0,VI_MAX);
    RV_OVER(RV_AT_LEAST,T0,VC_ID,rv_j(e,0,deny));
    vi_index(e,VC_ID);
    vc_ld(e,T0,VC_CELL,VI_ROOT);
    rv_ld(e,T1,VC_ROOT);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,deny));
}

enum { VI_LIST_TAG=2, VI_ITEM_TAG=3 };
_Static_assert(VI_MAX==256, "eight bit report slot");

/* Decode an external handle into VC_ID and VC_CELL. A scan tests both
   tags, then treats a matching word as a possible reference only. */
static void vi_decode(RvEmit *e,int frame,int tag,int deny) {
    rv_i(e,19,T0,5,VC_ID,62);
    rv_addi(e,T1,0,tag?tag:VI_LIST_TAG);
    RV_OVER(tag?RV_SAME:RV_AT_LEAST,T0,T1,rv_j(e,0,deny));
    rv_i(e,19,VC_MASK,1,VC_ID,2);
    rv_i(e,19,VC_MASK,5,VC_MASK,10);
    rv_i(e,19,VC_ID,7,VC_ID,255);
    rv_addi(e,VC_ID,VC_ID,1);
    vi_index(e,VC_ID);
    vc_ld(e,T0,VC_CELL,VI_ROOT);
    vc_ld(e,T1,frame,VC_ROOT);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,deny));
    vc_ld(e,T0,VC_CELL,VI_ID);
    RV_OVER(RV_SAME,T0,VC_MASK,rv_j(e,0,deny));
}
static void vi_export(RvEmit *e,int tag) {
    RvLocal empty=rv_when(e,RV_SAME,VC_ID,0);
    vi_read(e,e->boot->tasks->fatal);
    vc_ld(e,T0,VC_CELL,VI_ID);
    rv_i(e,19,T0,1,T0,8);
    rv_addi(e,VC_ID,VC_ID,-1);
    rv_r(e,6,0,VC_ID,VC_ID,T0);
    rv_li(e,T0,(uint64_t)tag<<62);
    rv_r(e,6,0,VC_ID,VC_ID,T0);
    rv_here(e,&empty);
    vc_result(e,VC_ID,0);
}

/* Every admission under a scope reserves one link. Success releases the
   reservation. A failure turns it into an immutable, ordered record. */
static void vi_record(RvEmit *e) {
    rv_addi(e,T0,0,VT_OK);
    RvLocal failed=rv_when(e,RV_DIFFERENT,16,T0);
    vc_ld(e,T0,VC_BASE,VS_RESERVED);
    rv_addi(e,T0,T0,-1);
    vc_sd(e,T0,VC_BASE,VS_RESERVED);
    RvLocal done=rv_when(e,RV_SAME,0,0);
    rv_here(e,&failed);
    vc_ld(e,VC_ID,VC_BASE,VI_FREE);
    RV_OVER(RV_DIFFERENT,VC_ID,0,rv_j(e,0,e->boot->tasks->fatal));
    vi_index(e,VC_ID);
    vc_ld(e,T0,VC_CELL,VI_NEXT);
    vc_sd(e,T0,VC_BASE,VI_FREE);
    vc_sd(e,0,VC_CELL,VI_NEXT);
    rv_ld(e,T0,VC_ROOT); vc_sd(e,T0,VC_CELL,VI_ROOT);
    rv_ld(e,T0,VI_SERIAL); vc_sd(e,T0,VC_CELL,VI_ID);
    rv_ld(e,T0,VS_KIND);
    rv_addi(e,T0,T0,-VS_CLEANUP);
    rv_i(e,19,T0,3,T0,1);
    vc_sd(e,T0,VC_CELL,VI_KIND);
    rv_ld(e,T0,VS_TYPE); vc_sd(e,T0,VC_CELL,VI_TYPE);
    rv_ld(e,T0,VS_HEAD); vc_sd(e,T0,VC_CELL,VI_HEAD);
    vw_values(e);
    vc_sd(e,T0,VC_CELL,VI_VALUE);
    vc_sd(e,T1,VC_CELL,VI_FLAG);
    vc_ld(e,T1,VC_OWNER,VS_TAIL);
    RV_OVER(RV_DIFFERENT,T1,0,vc_sd(e,VC_ID,VC_OWNER,VS_HEAD));
    RV_OVER(RV_SAME,T1,0,vi_index(e,T1); vc_sd(e,VC_ID,VC_CELL,VI_NEXT));
    vc_sd(e,VC_ID,VC_OWNER,VS_TAIL);
    rv_here(e,&done);
}

static void vi_query(RvEmit *e,CoreInst *i) {
    VirtIO *io=e->boot->tasks->io;
    if(i->op==IR_ISSUES && types[i->a].family==F_TASK) {
        vw_right(e,A0,i->a);
        vc_ld(e,T0,VC_CELL,VW_READY);
        RV_OVER(RV_DIFFERENT,T0,0,vc_constant(e,0,1)); /* none until ready */
        vc_ld(e,VC_ID,VC_CELL,VW_PRODUCER);
        vi_export(e,VI_LIST_TAG); /* some(empty) has a zero head */
        return;
    }
    rv_ld(e,VC_ID,A0);
    if(i->op==IR_BINARY||i->op==IR_UNARY) {
        RV_OVER(RV_SAME,VC_ID,0,vi_decode(e,SP,VI_LIST_TAG,io->deny));
        rv_addi(e,VC_MATCH,0,0);
        if(i->op==IR_BINARY) rv_ld(e,VC_OWNER,A1);
        int next=e->pc;
        RvLocal end=rv_when(e,RV_SAME,VC_ID,0);
        vi_read(e,io->deny);
        rv_addi(e,VC_MATCH,VC_MATCH,1);
        if(i->op==IR_BINARY) RV_OVER(RV_DIFFERENT,VC_MATCH,VC_OWNER,vi_export(e,VI_ITEM_TAG));
        vc_ld(e,VC_ID,VC_CELL,VI_NEXT);
        rv_j(e,0,next);
        rv_here(e,&end);
        if(i->op==IR_BINARY) vc_constant(e,0,1);
        else vc_result(e,VC_MATCH,0);
        return;
    }
    vi_decode(e,SP,VI_ITEM_TAG,io->deny);
    if(i->op==IR_ISSUES) {
        vc_ld(e,VC_ID,VC_CELL,VI_HEAD);
        vi_export(e,VI_LIST_TAG);
    } else if(i->op==IR_REASON) {
        /* Stop reasons are independent of E. All execution failures
           require the exact error type, including nested task reasons. */
        vc_ld(e,T2,VC_CELL,VI_FLAG);
        rv_addi(e,T1,0,3);
        RV_OVER(RV_SAME,T2,T1,
            vc_ld(e,T0,VC_CELL,VI_TYPE);
            rv_li(e,T1,(unsigned)types[types[i->type].first].first);
            RV_OVER(RV_SAME,T0,T1,vc_constant(e,0,1)));
        rv_addi(e,T2,T2,-1); /* err(reason) -> some(reason) */
        rv_sd(e,T2,VT_FLAG);
        vc_ld(e,T0,VC_CELL,VI_VALUE);
        rv_sd(e,T0,A0);
        rv_j(e,0,io->reply);
    } else {
        vc_ld(e,T0,VC_CELL,i->op==IR_ISSUE_ID?VI_ID:VI_KIND);
        vc_result(e,T0,0);
    }
}

/* Print only the selected tree, in publication order. Every nested
   owner remained live while its member ran, so depth <= VT_MAX_TASKS.
   The scratch stack contains pending siblings, never user addresses. */
static void vi_report_value(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    rv_ld(e,T0,VT_CHECKED);
    rv_addi(e,T1,0,VC_REPORT);
    RvLocal report=rv_when(e,RV_SAME,T0,T1);
    virt_string(e," ");
    vr_prefix(e);
    rv_ld(e,T0,A0); virt_hex(e,T0,16);
    RvLocal skip=rv_when(e,RV_SAME,0,0);
    rv_here(e,&report);
    rv_ld(e,T0,VT_FLAG);
    RvLocal list=rv_when(e,RV_SAME,T0,0);
    virt_string(e," NONE");
    RvLocal none=rv_when(e,RV_SAME,0,0);
    rv_here(e,&list);
    virt_string(e," LIST");
    rv_ld(e,VC_ID,A0);
    rv_li(e,VC_BASE,VC_GLOBAL);
    RV_OVER(RV_SAME,VC_ID,0,vi_decode(e,SP,VI_LIST_TAG,v->fatal));
    rv_li(e,VC_MATCH,VI_STACK);
    int next=e->pc;
    RvLocal visit=rv_when(e,RV_DIFFERENT,VC_ID,0);
    rv_li(e,T0,VI_STACK);
    RvLocal done=rv_when(e,RV_SAME,VC_MATCH,T0);
    rv_addi(e,VC_MATCH,VC_MATCH,-8);
    vc_ld(e,VC_ID,VC_MATCH,0);
    rv_j(e,0,next);
    rv_here(e,&visit);
    vi_read(e,v->fatal);
    virt_string(e,"\nOMNIS ISSUE ");
    virt_hex(e,16,2);
    virt_string(e," "); virt_hex(e,VC_ID,4);
    for(int k=VI_ID;k<=VI_NEXT;k++) {
        virt_string(e," ");
        vc_ld(e,T0,VC_CELL,k);
        virt_hex(e,T0,k==VI_KIND?2:k>=VI_HEAD?4:16);
    }
    vc_ld(e,VC_ID,VC_CELL,VI_NEXT);
    vc_ld(e,T1,VC_CELL,VI_HEAD);
    RV_OVER(RV_SAME,T1,0,
        rv_li(e,T0,VI_END);
        RV_OVER(RV_DIFFERENT,VC_MATCH,T0,rv_j(e,0,v->fatal));
        vc_sd(e,VC_ID,VC_MATCH,0);
        rv_addi(e,VC_MATCH,VC_MATCH,8);
        rv_addi(e,VC_ID,T1,0));
    rv_j(e,0,next);
    rv_here(e,&done);
    rv_here(e,&none);
    rv_here(e,&skip);
}
