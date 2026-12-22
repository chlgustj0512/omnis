/* All shared state stays in the monitor's PMP-excluded table. A user value
   is a checked serial and slot, never a load/store address. Each side
   uses a grant mask revoked at reclamation before the slot is reissued. */
#define VC_GLOBAL (VT_CONTEXT+VT_MAX_TASKS*VT_STRIDE)
enum { VC_CAP=64, VC_STRIDE=128, VC_SLEEP=5, VW_CANCELLED=6 };
enum { VC_RX=VT_END, VC_TX, VC_ROOT, VC_RETRY, VC_SERIAL, VW_GRANT, VW_OUTPUT, VW_PENDING,
       VW_LEVELS, VW_LAYERS, VW_CANCEL,
       VS_OWNER, VS_KIND, VS_COUNT, VS_ERRORS, VS_EXIT, VS_DEFER, VS_LINK,
       VS_HEAD, VS_TAIL, VS_TYPE, VS_LEAF, VC_TASK_END };
enum { VC_USED, VC_TASKS, VC_ACCEPT, VC_HANDOFF, VC_READ, VC_PARKS, VC_STATS_END,
       VC_SLOTS=VC_STATS_END, VC_FREE, VW_FREE, VW_READS, VW_SLEEPS,
       VW_REQUESTS, VW_ACCEPTED, VW_STOPPED, VS_RESERVED, VI_FREE, VC_GLOBAL_END };
enum {
    VC_ELEMENT, VC_DIRECT, VC_SENDER, VC_RECEIVER, VC_SEND_WAIT, VC_RECV_WAIT,
    VC_PERMIT, VC_FULL, VC_ITEM, VC_CLOSED, VC_TOKEN, VC_FAMILY, VC_CELL_END
};
enum { VC_CHILD=20, VC_ID=21, VC_MATCH=22, VC_OWNER=23, VC_MASK=24, VC_CELL=25, VC_BASE=26 };
#define VC_END (VC_GLOBAL+(VC_CAP+1)*VC_STRIDE)
_Static_assert(VC_END<VIRT_STACK && VC_TASK_END*8<=VT_STRIDE && VC_CAP==64 &&
               VC_CELL_END*8<=VC_STRIDE && VC_GLOBAL_END*8<=VC_STRIDE &&
               VT_STRIDE==512 && VC_STRIDE==128 && RV_RAM_SIZE==(1u<<17),
               "channel storage and address shifts");

static void vc_ld(RvEmit *e,int dest,int base,int slot) { rv_i(e,3,dest,3,base,8*slot); }
static void vc_sd(RvEmit *e,int reg,int base,int slot) { rv_fields(e,FORM_S,0,0,3,base,reg,8*slot); }
static void vc_count(RvEmit *e,int key) {
    vc_ld(e,T0,VC_BASE,key);
    rv_addi(e,T0,T0,1);
    vc_sd(e,T0,VC_BASE,key);
}
static void vc_result(RvEmit *e,int value,int failed) {
    rv_sd(e,value,A0);
    rv_addi(e,T1,0,failed);
    rv_sd(e,T1,VT_FLAG);
    rv_j(e,0,e->boot->tasks->io->reply);
}
static void vc_constant(RvEmit *e,int value,int failed) {
    rv_addi(e,T0,0,value);
    vc_result(e,T0,failed);
}
static void vc_failure(RvEmit *e,int reason) { vc_constant(e,reason,1); }
static void vc_advance(RvEmit *e,int task) {
    vc_ld(e,T0,task,VT_PC);
    rv_addi(e,T0,T0,4);
    vc_sd(e,T0,task,VT_PC);
}
static void vc_index(RvEmit *e) {
    rv_i(e,19,VC_CELL,7,VC_ID,VC_CAP-1);
    rv_i(e,19,VC_CELL,1,VC_CELL,7);
    rv_r(e,0,0,VC_CELL,VC_CELL,VC_BASE);
    rv_addi(e,VC_CELL,VC_CELL,VC_STRIDE);
    rv_addi(e,VC_MASK,0,1);
    rv_r(e,1,0,VC_MASK,VC_MASK,VC_ID); /* RV64 SLL uses the low six bits */
}
static void vc_right(RvEmit *e,Type endpoint) {
    VirtIO *io=e->boot->tasks->io;
    vc_index(e);
    vc_ld(e,T0,VC_CELL,VC_TOKEN);
    RV_OVER(RV_SAME,T0,VC_ID,rv_j(e,0,io->deny));
    /* No grant can survive a free slot. */
    rv_ld(e,T0,types[endpoint].family==F_CHANNEL_RX?VC_RX:VC_TX);
    rv_r(e,7,0,T0,T0,VC_MASK);
    RV_OVER(RV_DIFFERENT,T0,0,rv_j(e,0,io->deny));
    vc_ld(e,T0,VC_CELL,VC_ELEMENT);
    rv_li(e,T1,(unsigned)types[endpoint].first);
    RV_OVER(RV_SAME,T0,T1,rv_j(e,0,io->deny));
}

/* Park at the ecall itself. Re-entry uses the saved operands, not the
   expressions that computed them. A direct handoff advances both PCs. */
static void vc_park(RvEmit *e,int side) {
    vc_sd(e,SP,VC_CELL,side);
    rv_sd(e,SP,VC_RETRY);
    rv_addi(e,T0,0,VC_SLEEP); rv_sd(e,T0,VT_DONE);
    vc_count(e,VC_PARKS);
    rv_j(e,0,e->boot->tasks->select_next);
}
static void vc_wake(RvEmit *e,int side) {
    vc_ld(e,T0,VC_CELL,side);
    RV_OVER(RV_SAME,T0,0,
        vc_sd(e,0,T0,VT_DONE);
        vc_sd(e,0,VC_CELL,side));
}
static void vc_shut(RvEmit *e,int reason) {
    vc_sd(e,reason,VC_CELL,VC_CLOSED);
    vc_sd(e,0,VC_CELL,VC_PERMIT);
    vc_wake(e,VC_SEND_WAIT);
    vc_wake(e,VC_RECV_WAIT);
}

/* The first close wins. A committed buffered value outlives either peer.
   x17 holds the close reason, x18 the owner's serial. */
static void vc_close_owned(RvEmit *e) {
    rv_addi(e,VC_CELL,VC_BASE,VC_STRIDE);
    rv_li(e,VC_CHILD,VC_END);
    int cell=e->pc;
    vc_ld(e,T0,VC_CELL,VC_CLOSED);
    RvLocal closed=rv_when(e,RV_DIFFERENT,T0,0);
    vc_ld(e,T0,VC_CELL,VC_SENDER);
    vc_ld(e,T1,VC_CELL,VC_RECEIVER);
    RvLocal mine=rv_when(e,RV_SAME,T0,18);
    RvLocal other=rv_when(e,RV_DIFFERENT,T1,18);
    rv_here(e,&mine);
    vc_shut(e,17);
    rv_here(e,&other);
    rv_here(e,&closed);
    rv_addi(e,VC_CELL,VC_CELL,VC_STRIDE);
    RV_OVER(RV_SAME,VC_CELL,VC_CHILD,rv_j(e,0,cell));
}

#define VW_BASE VC_END
#define VW_END (VW_BASE+VC_CAP*64)
enum { VW_TOKEN, VW_ROOT, VW_TYPE, VW_READY, VW_VALUE, VW_FLAG, VW_FIELDS, VW_PRODUCER=VW_FIELDS, VS_UNREAD };
_Static_assert(VW_END<VIRT_STACK && VS_UNREAD<8,"ticket storage");
static void vw_index(RvEmit *e) {
    rv_i(e,19,VC_CELL,7,VC_ID,VC_CAP-1);
    rv_i(e,19,VC_CELL,1,VC_CELL,6);
    rv_li(e,T0,VW_BASE);
    rv_r(e,0,0,VC_CELL,VC_CELL,T0);
    rv_addi(e,VC_MASK,0,1);
    rv_r(e,1,0,VC_MASK,VC_MASK,VC_ID);
}
enum { VS_DRAIN=7, VS_QUEUED=8, VS_CHILD_FAILED=9 };
enum { VS_TASK, VS_SCOPE, VS_CLEANUP };
#include "targets/virt/input.inc"
#include "targets/virt/reuse.inc"
static void vr_prefix(RvEmit *e);
#include "targets/virt/issues.inc"
#include "targets/virt/record_transfer.inc"
_Static_assert(VI_END<=VU_LOG,"the diagnostic ring cannot overlap problem records");
#include "targets/virt/history.inc"
static void vb_release(RvEmit *e,int task);
#include "targets/virt/scopes.inc"
#include "targets/virt/tickets.inc"
#include "targets/virt/file.inc"
#include "targets/virt/lists.inc"

static void vc_open(RvEmit *e) {
    vc_allocate(e);
    vc_sd(e,VC_MATCH,VC_CELL,VC_ELEMENT);
    vc_sd(e,VC_OWNER,VC_CELL,VC_DIRECT);
    vc_count(e,VC_USED);
    for(int side=VC_RX;side<=VC_TX;side++) {
        rv_ld(e,T0,side);
        rv_r(e,6,0,T0,T0,VC_MASK); rv_sd(e,T0,side);
    }
    vc_result(e,VC_ID,0);
}
static void vc_take(RvEmit *e) {
    vr_channel(e,VR_TAKE);
    if(e->boot->tasks->io->channel_choices) {
        /* Bit zero marks delivery. The remaining bits already have
           the position required by a successful receive or recovery. */
        vc_ld(e,T0,VC_CELL,VC_FULL);
        rv_addi(e,T0,T0,-1);
        rv_sd(e,T0,VT_FLAG);
    }
    vc_sd(e,0,VC_CELL,VC_FULL);
    vc_count(e,VC_READ);
    vc_ld(e,T0,VC_CELL,VC_ITEM);
    vc_sd(e,0,VC_CELL,VC_ITEM);
    if(e->boot->tasks->io->channel_choices) {
        rv_sd(e,T0,A0);
        rv_j(e,0,e->boot->tasks->io->reply);
    } else vc_result(e,T0,0);
}
static void vc_receive(RvEmit *e) {
    vc_ld(e,T0,VC_CELL,VC_FULL);
    RV_OVER(RV_SAME,T0,0,vc_take(e));
    vc_ld(e,T0,VC_CELL,VC_CLOSED);
    RV_OVER(RV_SAME,T0,0,vc_result(e,T0,1));
    rv_ld(e,T0,VC_SERIAL); vc_sd(e,T0,VC_CELL,VC_RECEIVER);
    vc_ld(e,T0,VC_CELL,VC_DIRECT);
    RV_OVER(RV_DIFFERENT,T0,0,
        rv_addi(e,T0,0,1);
        vc_sd(e,T0,VC_CELL,VC_PERMIT));
    vc_wake(e,VC_SEND_WAIT);
    vc_park(e,VC_RECV_WAIT);
}
static void vc_send(RvEmit *e) {
    rv_ld(e,T0,VC_SERIAL); vc_sd(e,T0,VC_CELL,VC_SENDER);
    if(e->boot->tasks->uart_out) vu_offer(e);
    vc_ld(e,T0,VC_CELL,VC_DIRECT);
    RvLocal buffered=rv_when(e,RV_SAME,T0,0);
    vc_ld(e,VC_CHILD,VC_CELL,VC_RECV_WAIT);
    RV_OVER(RV_DIFFERENT,VC_CHILD,0,vc_park(e,VC_SEND_WAIT));
    vr_channel(e,VR_DIRECT);
    rv_ld(e,T0,A1);
    vc_sd(e,T0,VC_CHILD,A0);
    if(e->boot->tasks->io->channel_choices) {
        rv_ld(e,T0,VT_FLAG);
        vc_sd(e,T0,VC_CHILD,VT_FLAG);
    } else vc_sd(e,0,VC_CHILD,VT_FLAG);
    vc_sd(e,0,VC_CHILD,VC_RETRY);
    vc_advance(e,VC_CHILD);
    vc_wake(e,VC_RECV_WAIT);
    vc_count(e,VC_HANDOFF);
    vc_count(e,VC_READ);
    vc_constant(e,1,0);

    rv_here(e,&buffered);
    vc_ld(e,T0,VC_CELL,VC_PERMIT);
    RV_OVER(RV_DIFFERENT,T0,0,vc_park(e,VC_SEND_WAIT));
    vc_ld(e,T0,VC_CELL,VC_FULL);
    RV_OVER(RV_SAME,T0,0,vc_park(e,VC_SEND_WAIT));
    vr_channel(e,VR_SEND);
    rv_ld(e,T0,A1);
    vc_sd(e,T0,VC_CELL,VC_ITEM);
    vc_sd(e,0,VC_CELL,VC_PERMIT);
    if(e->boot->tasks->io->channel_choices) {
        rv_ld(e,T0,VT_FLAG);
        rv_addi(e,T0,T0,1);
    } else rv_addi(e,T0,0,1);
    vc_sd(e,T0,VC_CELL,VC_FULL);
    vc_wake(e,VC_RECV_WAIT);
    vc_count(e,VC_ACCEPT);
    vc_constant(e,1,0);
}

static void vc_spawn_value(RvEmit *e,CoreFunction *child,int slot) {
    if(slot<RV_REG_ARGS) rv_ld(e,VC_ID,A0+slot);
    else {
        vr_private(e,VR_SRC,SP);
        vc_ld(e,VC_ID,VR_SRC,vr_spawn_offset(e,child,slot));
    }
}

/* Validate every grant before acquiring a new or reclaimed context. */
static void vc_spawn(RvEmit *e,CoreInst *i) {
    VirtTasks *v=e->boot->tasks;
    CoreFunction *child=core_functions+i->a;
    if(i->c) {
        rv_ld(e,T0,VC_OFFER);
        rv_i(e,19,T0,5,T0,32);
        RV_OVER(RV_SAME,T0,0,vc_failure(e,1));
    }
    if(v->io->scopes) vs_check(e,i);
    int reserve=v->list_reserve && v->list_writers[i->a];
    if(reserve) rv_j(e,RA,v->io->list_admit);
    if(v->io->tickets) {
        if(i->op!=IR_CLEANUP) rv_j(e,RA,v->io->reserve);
        rv_addi(e,13,0,0);
    }
    rv_addi(e,14,0,0);
    rv_addi(e,15,0,0);
    for(int j=0;j<i->b;j++) {
        Type t=child->locals[j];
        if(types[t].family==F_TASK) {
            core_require(v->io->tickets);
            vc_spawn_value(e,child,j);
            vw_validate_right(e,t);
            rv_r(e,6,0,13,13,VC_MASK);
            continue;
        }
        if(!channel_end(types[t].family)) continue;
        vc_spawn_value(e,child,j);
        vc_right(e,t);
        rv_r(e,6,0,15,15,VC_MASK);
        if(types[t].family==F_CHANNEL_RX) rv_r(e,6,0,14,14,VC_MASK);
    }
    rv_j(e,RA,v->io->slot);
    if(reserve) vb_grant(e);
    if(v->disk) vd_new_task(e);
    if(v->io->tickets) vc_sd(e,13,VC_CHILD,VW_GRANT);
    vc_sd(e,14,VC_CHILD,VC_RX);
    vc_sd(e,15,VC_CHILD,VC_TX);
    /* Saved user registers live in the context table. The monitor can
       use the same register numbers for its own pointers and masks. */
    for(int j=0;j<i->b && j<RV_REG_ARGS;j++) {
        RvArgRegisters arg=rv_arg_registers(e->functions+i->a,j);
        rv_ld(e,T0,arg.value); vc_sd(e,T0,VC_CHILD,arg.value);
        if(arg.tag) {
            rv_ld(e,T0,arg.tag); vc_sd(e,T0,VC_CHILD,arg.tag);
        }
    }
    vr_spawn(e,child);
    vt_address(e,T0,e->functions[i->a].start); vc_sd(e,T0,VC_CHILD,VT_PC);
    vt_address(e,T0,v->complete); vc_sd(e,T0,VC_CHILD,RA);
    rv_li(e,T0,VIRT_STACK+RV_RAM_SIZE);
    rv_i(e,19,T1,1,27,17);
    rv_r(e,0,0,T0,T0,T1);
    RvLayout *target=e->functions+i->a;
    if(child->params>RV_REG_ARGS) rv_addi(e,T0,T0,-target->frame);
    vc_sd(e,T0,VC_CHILD,SP);
    if(child->params>RV_REG_ARGS) {
        vr_private(e,VR_SRC,SP);
        vc_ld(e,VR_DST,VC_CHILD,SP);
        for(int j=RV_REG_ARGS;j<child->params;j++) {
            const int *in=target->entry+5+4*j;
            int offset=vr_spawn_offset(e,child,j);
            vc_ld(e,T0,VR_SRC,offset);
            vc_sd(e,T0,VR_DST,in[0]);
            if(in[3]) {
                vc_ld(e,T0,VR_SRC,offset+1);
                vc_sd(e,T0,VR_DST,in[2]);
            }
        }
    }
    rv_li(e,T0,(VIRT_STACK>>2)|((RV_RAM_SIZE>>3)-1));
    rv_i(e,19,T1,1,27,15);
    rv_r(e,0,0,T0,T0,T1);
    vc_sd(e,T0,VC_CHILD,VT_WINDOW);
    rv_li(e,T0,1000000); vc_sd(e,T0,VC_CHILD,BUDGET);
    rv_li(e,T0,MAX_DEPTH); vc_sd(e,T0,VC_CHILD,DEPTH);
    if(i->c) rv_ld(e,T0,VC_OFFER); else rv_li(e,T0,TASK_DEFAULT_FUEL);
    vc_sd(e,T0,VC_CHILD,VC_FUEL);
    vc_load_tag(e,vc_tag(child->result)); vc_sd(e,T0,VC_CHILD,VT_TYPE);
    rv_addi(e,T0,0,vc_shape(child->result)); vc_sd(e,T0,VC_CHILD,VT_CHECKED);
    unsigned levels=vc_levels(child->result);
    if(levels) {
        rv_li(e,T0,levels);
        vc_sd(e,T0,VC_CHILD,VW_LEVELS);
    }
    rv_ld(e,T0,VC_ROOT); vc_sd(e,T0,VC_CHILD,VC_ROOT);
    vc_count(e,VC_TASKS);
    vc_sd(e,T0,VC_CHILD,VC_SERIAL);
    if(v->io->scopes) vs_attach(e,i,child->result);
    if(i->op==IR_CLEANUP) vc_constant(e,1,0);
    else if(v->io->tickets) vw_issue(e,types[i->type].first);
    else vc_result(e,T0,0);
}

static void vc_serve(RvEmit *e) {
    VirtIO *io=e->boot->tasks->io;
    virt_label(e,&io->serve);
    rv_li(e,VC_BASE,VC_GLOBAL);
    /* A resumed send, buffered receive or wait executes its request
       once more. Never rerun the source expressions or charge timer traps. */
    rv_ld(e,T0,VC_RETRY);
    RvLocal fresh=rv_when(e,RV_SAME,T0,0);
    rv_sd(e,0,VC_RETRY);
    rv_ld(e,T0,VC_FUEL);
    RV_OVER(RV_DIFFERENT,T0,0,
        rv_addi(e,T1,0,RV_LIMIT); rv_sd(e,T1,VT_REASON); rv_sd(e,T2,VT_AT);
        rv_addi(e,T1,0,VT_ERROR); rv_sd(e,T1,VT_DONE);
        rv_j(e,0,io->finish));
    rv_addi(e,T0,T0,-1); rv_sd(e,T0,VC_FUEL);
    rv_here(e,&fresh);
    int (*comparisons)[3]=io->lists?om_alloc((size_t)type_count*sizeof(*comparisons)):NULL;
    for(VcSite *s=io->first;s;s=s->next) {
        vt_address(e,T1,s->address);
        RvLocal other=rv_when(e,RV_DIFFERENT,T1,T2);
        CoreInst *i=s->op;
        if(vc_spawn_op(i->op)) vc_spawn(e,i);
        else if(i->op==IR_WAIT||i->op==IR_CANCEL) {
            vw_right(e,A0,i->a);
            rv_j(e,0,i->op==IR_WAIT?io->wait:io->cancel);
        }
        else if(vi_inspect(i)) vi_query(e,i);
        else if(vf_site(i)) vf_request(e,i);
        else if(s->list_field || vl_site(i)) vl_request(e,s,comparisons);
        else if(i->c<=CH_DIRECT) {
            rv_li(e,VC_MATCH,(unsigned)i->a);
            rv_addi(e,VC_OWNER,0,i->c==CH_DIRECT);
            rv_j(e,0,io->operation[CH_OPEN]);
        } else {
            rv_ld(e,VC_ID,A0);
            vc_right(e,i->a);
            /* A derived sender cannot impersonate the device or close its side. */
            if(e->boot->tasks->uart_in && types[i->a].family==F_CHANNEL_TX) {
                rv_addi(e,T0,VC_BASE,VC_STRIDE);
                RV_OVER(RV_DIFFERENT,VC_CELL,T0,vc_failure(e,CH_OWNER));
            }
            if(i->c!=CH_RECOVER) {
                vc_ld(e,T0,VC_CELL,types[i->a].family==F_CHANNEL_TX?VC_SENDER:VC_RECEIVER);
                rv_ld(e,T1,VC_SERIAL);
                RV_OVER(RV_SAME,T0,0,RV_OVER(RV_SAME,T0,T1,vc_failure(e,CH_OWNER)));
            }
            if((io->channel_extra||io->direct_extra) && (i->c==CH_SEND || i->c==CH_RECEIVE || i->c==CH_RECOVER)) {
                int n=vr_extra(io,types[i->a].first);
                core_require(n<=io->channel_extra || n<=io->direct_extra);
                rv_addi(e,VR_COUNT,0,n);
            }
            rv_j(e,0,io->operation[i->c]);
        }
        rv_here(e,&other);
    }
    virt_label(e,&io->deny);
    vt_read(e,T0,VT_CAUSE);
    rv_sd(e,T0,VT_REASON); rv_sd(e,T2,VT_AT);
    rv_addi(e,T0,0,VT_TRAP); rv_sd(e,T0,VT_DONE);
    rv_j(e,0,io->finish);

    if(io->moves) {
        virt_label(e,&io->move);
        vf_move(e);
    }
    virt_label(e,&io->operation[CH_OPEN]);
    vc_open(e);
    virt_label(e,&io->operation[CH_RECEIVE]);
    vc_receive(e);
    virt_label(e,&io->operation[CH_CLOSE]);
    vc_ld(e,T0,VC_CELL,VC_CLOSED);
    RV_OVER(RV_SAME,T0,0,vc_constant(e,0,0));
    rv_addi(e,T1,0,CH_CLOSED);
    vc_shut(e,T1);
    vc_constant(e,1,0);
    virt_label(e,&io->operation[CH_RECOVER]);
    vc_ld(e,T0,VC_CELL,VC_CLOSED);
    RV_OVER(RV_DIFFERENT,T0,0,vc_failure(e,CH_STILL_OPEN));
    vc_ld(e,T0,VC_CELL,VC_FULL);
    RV_OVER(RV_DIFFERENT,T0,0,vc_failure(e,CH_EMPTY));
    vc_take(e);

    virt_label(e,&io->operation[CH_ARM]);
    vc_ld(e,T0,VC_CELL,VC_CLOSED);
    RV_OVER(RV_SAME,T0,0,vc_result(e,T0,1));
    vc_ld(e,T0,VC_CELL,VC_DIRECT);
    RV_OVER(RV_SAME,T0,0,vc_failure(e,CH_NEEDS_RECEIVE));
    rv_ld(e,T0,VC_SERIAL); vc_sd(e,T0,VC_CELL,VC_RECEIVER);
    vc_ld(e,T0,VC_CELL,VC_FULL);
    RV_OVER(RV_SAME,T0,0,vc_failure(e,CH_FULL));
    rv_addi(e,T0,0,1); vc_sd(e,T0,VC_CELL,VC_PERMIT);
    vc_wake(e,VC_SEND_WAIT);
    vc_constant(e,1,0);
    virt_label(e,&io->operation[CH_SEND]);
    vc_ld(e,T0,VC_CELL,VC_CLOSED);
    RV_OVER(RV_SAME,T0,0,vc_result(e,T0,1));
    vc_send(e);

    virt_label(e,&io->reply);
    vc_advance(e,SP);
    rv_j(e,0,e->boot->tasks->select_next);
}

static void vc_finish(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->io->finish);
    if(v->io->lists) rv_sd(e,0,VL_PENDING); /* abandon unpublished work on cancellation */
    rv_li(e,VC_BASE,VC_GLOBAL);
    rv_ld(e,16,VT_DONE);
    /* An unhandled machine fault is not a recoverable peer budget limit.
       Carry the child's original cause and PC to its root, even if that
       root already returned. End this family without touching other roots. */
    rv_ld(e,VC_CHILD,VC_ROOT);
    RvLocal root=rv_when(e,RV_SAME,VC_CHILD,SP);
    RvLocal cancelled={0};
    if(v->io->cancels||v->io->scopes) {
        rv_addi(e,T0,0,VW_CANCELLED);
        cancelled=rv_when(e,RV_SAME,16,T0);
    }
    rv_addi(e,T0,0,VT_FAIL);
    RvLocal normal=rv_when(e,RV_AT_LEAST,T0,16);
    rv_ld(e,T1,VT_REASON);
    rv_addi(e,T0,0,VT_TRAP);
    RvLocal trap=rv_when(e,RV_SAME,16,T0);
    rv_addi(e,T0,0,RV_LIMIT);
    RvLocal limit=rv_when(e,RV_SAME,T1,T0);
    rv_here(e,&trap);
    rv_ld(e,T0,VT_AT);
    rv_addi(e,SP,VC_CHILD,0);
    rv_sd(e,T0,VT_AT); rv_sd(e,T1,VT_REASON); rv_sd(e,16,VT_DONE);
    rv_here(e,&limit);
    rv_here(e,&normal);
    rv_here(e,&root);
    if(v->io->cancels||v->io->scopes) rv_here(e,&cancelled);
    /* No further user allocation once a task starts draining. A fault
       routed to a root releases its descendants in the sweep below. */
    if(v->list_reserve) vb_release(e,SP);
    if(v->io->scopes) vs_finish(e);
    if(v->io->tickets) vw_complete(e);
    if(v->io->cancels) {
        /* The request already closed all owned ends. Publish on the
           producer's turn, without re-entering its user instructions. */
        rv_addi(e,T0,0,VW_CANCELLED);
        RV_OVER(RV_DIFFERENT,16,T0,vc_count(e,VW_STOPPED); rv_j(e,0,v->select_next));
    }
    if(v->io->extended) {
        /* An inner error in ok(err(...)) remains visible in VT_DONE.
           For closing channels and supervising children the outer call
           succeeded. Successful choices have already reached VT_OK. */
        rv_addi(e,T0,0,VT_FAIL);
        RV_OVER(RV_DIFFERENT,16,T0,
            rv_ld(e,T0,VT_FLAG);
            rv_i(e,19,T0,7,T0,1);
            RV_OVER(RV_DIFFERENT,T0,0,rv_addi(e,16,0,VT_OK)));
    }
    rv_addi(e,17,0,CH_LIMITED);
    rv_addi(e,T0,0,VT_OK);
    RV_OVER(RV_DIFFERENT,16,T0,rv_addi(e,17,0,CH_CLOSED));
    rv_addi(e,T0,0,VT_FAIL);
    RV_OVER(RV_DIFFERENT,16,T0,rv_addi(e,17,0,CH_FAILED));
    rv_ld(e,18,VC_SERIAL);
    vc_close_owned(e);

    /* Failed roots stop their own remaining descendants. A different
       root never receives one of their endpoints. */
    rv_ld(e,T0,VC_ROOT);
    RV_OVER(RV_SAME,T0,SP,rv_j(e,0,v->select_next));
    rv_addi(e,T0,0,VT_OK);
    RV_OVER(RV_DIFFERENT,16,T0,rv_j(e,0,v->select_next));
    /* Remove wait links before any cancelled child's slot can be reused.
       No endpoint can escape to an independent root on this board. */
    rv_addi(e,VC_CELL,VC_BASE,VC_STRIDE);
    int unlink=e->pc;
    vc_ld(e,T0,VC_CELL,VC_FAMILY);
    RV_OVER(RV_DIFFERENT,T0,SP,
        vc_sd(e,0,VC_CELL,VC_SEND_WAIT);
        vc_sd(e,0,VC_CELL,VC_RECV_WAIT));
    rv_addi(e,VC_CELL,VC_CELL,VC_STRIDE);
    RV_OVER(RV_SAME,VC_CELL,VC_CHILD,rv_j(e,0,unlink));
    rv_ld(e,VC_CHILD,VT_NEXT);
    int scan=e->pc;
    RV_OVER(RV_DIFFERENT,VC_CHILD,SP,rv_j(e,0,v->select_next));
    vc_ld(e,T0,VC_CHILD,VC_ROOT);
    RV_OVER(RV_DIFFERENT,T0,SP,
        if(v->list_reserve) vb_release(e,VC_CHILD);
        rv_addi(e,T0,0,VT_OK); vc_sd(e,T0,VC_CHILD,VT_DONE));
    vc_ld(e,VC_CHILD,VC_CHILD,VT_NEXT);
    rv_j(e,0,scan);
}

static void vc_quiet(RvEmit *e) {
    VirtTasks *v=e->boot->tasks;
    virt_label(e,&v->io->cycle);
    if(vt_serial(v)) vu_idle(e);
    rv_li(e,SP,VT_CONTEXT);
    rv_addi(e,16,0,1);
    rv_addi(e,17,0,0);
    int scan=e->pc;
    rv_ld(e,T0,VT_DONE);
    rv_addi(e,T1,0,VC_SLEEP);
    RV_OVER(RV_DIFFERENT,T0,T1,
        rv_addi(e,17,0,1);
        virt_string(e,"OMNIS ERR E_TASK_CYCLE ");
        virt_hex(e,16,2);
        virt_string(e," "); rv_ld(e,T0,VT_PC); virt_hex(e,T0,16);
        virt_string(e,"\n"));
    rv_ld(e,SP,VT_NEXT);
    rv_addi(e,16,16,1);
    rv_li(e,T0,VT_CONTEXT);
    RV_OVER(RV_SAME,SP,T0,rv_j(e,0,scan));
    RV_OVER(RV_SAME,17,0,rv_j(e,0,v->fatal));
    rv_j(e,0,v->report);
}

static void vc_symbol_reason(RvEmit *e) {
    virt_string(e," ");
    rv_ld(e,VC_ID,A0);
    for(int j=0;j<VC_REASONS;j++) {
        rv_addi(e,T0,0,j);
        RV_OVER(RV_DIFFERENT,T0,VC_ID,virt_string(e,j?channel_errors[j]:"E_RANGE"));
    }
    rv_i(e,19,T0,3,VC_ID,VC_REASONS);
    RV_OVER(RV_DIFFERENT,T0,0,virt_string(e,"TEXT "); virt_hex(e,VC_ID,16));
}
static void vc_reason(RvEmit *e) {
    if(!e->boot->tasks->io->extended && !e->boot->tasks->io->causes) { vc_symbol_reason(e); return; }
    rv_ld(e,VC_MATCH,VT_CHECKED);
    rv_ld(e,VC_OWNER,VT_FLAG);
    rv_addi(e,T1,0,VC_CHECKED);
    RvLocal plain=rv_when(e,RV_SAME,VC_MATCH,T1);
    rv_addi(e,T1,0,VC_WAIT_RESULT);
    RvLocal wait=rv_when(e,RV_SAME,VC_MATCH,T1);
    rv_addi(e,T1,0,VC_START_RESULT);
    RvLocal start=rv_when(e,RV_SAME,VC_MATCH,T1);
    if(e->boot->tasks->io->reports) {
        rv_addi(e,T1,0,VC_REPORT);
        RV_OVER(RV_DIFFERENT,VC_MATCH,T1,rv_j(e,0,e->boot->tasks->io->start_error));
    }
    rv_ld(e,VC_MATCH,VW_LAYERS);
    int layer=e->pc;
    rv_addi(e,T1,0,1);
    RvLocal nested=rv_when(e,RV_DIFFERENT,VC_OWNER,T1);
    rv_i(e,19,T0,7,VC_MATCH,3);
    RvLocal symbol=rv_when(e,RV_SAME,T0,T1);
    rv_here(e,&start);
    if(e->boot->tasks->io->causes||e->boot->tasks->io->reports) virt_label(e,&e->boot->tasks->io->start_error);
    rv_ld(e,VC_ID,A0);
    RV_OVER(RV_DIFFERENT,VC_ID,0,virt_string(e," START no_space"));
    if(e->boot->tasks->io->scopes) {
        rv_addi(e,T1,0,1);
        RV_OVER(RV_DIFFERENT,VC_ID,T1,virt_string(e," START bad_budget"));
        rv_addi(e,T1,0,2);
        RV_OVER(RV_DIFFERENT,VC_ID,T1,virt_string(e," START no_scope"));
    } else RV_OVER(RV_SAME,VC_ID,0,virt_string(e," START bad_budget"));
    RvLocal start_done=rv_when(e,RV_SAME,0,0);

    rv_here(e,&nested);
    rv_i(e,19,VC_OWNER,5,VC_OWNER,1);
    rv_i(e,19,VC_MATCH,5,VC_MATCH,2);
    RV_OVER(RV_SAME,VC_MATCH,0,virt_string(e," INNER"); rv_j(e,0,layer));
    rv_here(e,&wait);
    rv_ld(e,VC_MASK,VW_LEVELS);
    int level=e->pc;
    rv_addi(e,T1,0,3);
    RvLocal failed=rv_when(e,RV_DIFFERENT,VC_OWNER,T1);
    if(e->boot->tasks->io->scopes) {
        rv_ld(e,VC_ID,A0);
        rv_addi(e,T1,0,STOP_CANCELLED);
        RV_OVER(RV_DIFFERENT,VC_ID,T1,virt_string(e," STOP cancelled"));
        rv_addi(e,T1,0,STOP_CHILD);
        RV_OVER(RV_DIFFERENT,VC_ID,T1,virt_string(e," STOP child_failed"));
        RV_OVER(RV_DIFFERENT,VC_ID,0,virt_string(e," STOP resource"));
    } else if(e->boot->tasks->io->cancels) {
        rv_ld(e,VC_ID,A0);
        rv_addi(e,T1,0,STOP_CANCELLED);
        RvLocal resource=rv_when(e,RV_DIFFERENT,VC_ID,T1);
        virt_string(e," STOP cancelled");
        RvLocal reported=rv_when(e,RV_SAME,0,0);
        rv_here(e,&resource);
        virt_string(e," STOP resource");
        rv_here(e,&reported);
    } else virt_string(e," STOP resource");
    RvLocal stop_done=rv_when(e,RV_SAME,0,0);
    rv_here(e,&failed);
    virt_string(e," EXEC");
    rv_i(e,19,VC_OWNER,5,VC_OWNER,1);
    rv_i(e,19,VC_OWNER,6,VC_OWNER,1);
    rv_i(e,19,VC_MASK,5,VC_MASK,1);
    rv_addi(e,T1,0,1);
    RV_OVER(RV_SAME,VC_MASK,T1,rv_j(e,0,level));
    rv_here(e,&plain);
    RvLocal number={0};
    if(e->boot->tasks->io->causes) {
        rv_ld(e,T0,VS_LEAF);
        RV_OVER(RV_DIFFERENT,T0,0,rv_j(e,0,e->boot->tasks->io->symbol));
        rv_addi(e,T1,0,VS_START_ERROR);
        RV_OVER(RV_DIFFERENT,T0,T1,rv_j(e,0,e->boot->tasks->io->start_error));
        virt_string(e," VALUE ");
        rv_ld(e,VC_ID,A0);
        virt_hex(e,VC_ID,16);
        number=rv_when(e,RV_SAME,0,0);
        virt_label(e,&e->boot->tasks->io->symbol);
    }
    rv_here(e,&symbol);
    vc_symbol_reason(e);
    if(e->boot->tasks->io->causes) rv_here(e,&number);
    rv_here(e,&stop_done);
    rv_here(e,&start_done);
}

static void vc_summary(RvEmit *e) {
    rv_li(e,VC_BASE,VC_GLOBAL);
    if(e->boot->tasks->io->cancels) {
        virt_string(e,"OMNIS CANCEL");
        for(int k=VW_REQUESTS;k<=VW_STOPPED;k++) {
            virt_string(e," ");
            vc_ld(e,T0,VC_BASE,k);
            virt_hex(e,T0,16);
        }
        virt_string(e,"\n");
    }
    if(e->boot->tasks->io->tickets) {
        virt_string(e,"OMNIS WAIT ");
        vc_ld(e,T0,VC_BASE,VW_READS); virt_hex(e,T0,16);
        virt_string(e," ");
        vc_ld(e,T0,VC_BASE,VW_SLEEPS); virt_hex(e,T0,16);
        virt_string(e,"\n");
    }
    if(e->boot->tasks->io->lists) vl_summary(e);
    if(e->boot->tasks->disk) vd_summary(e);
    if(e->boot->tasks->uart_in) vu_summary(e);
    if(e->boot->tasks->uart_out) vu_sent(e);
    virt_string(e,"OMNIS CHANNEL");
    for(int k=0;k<VC_STATS_END;k++) {
        virt_string(e," ");
        vc_ld(e,T0,VC_BASE,k);
        virt_hex(e,T0,16);
    }
    virt_string(e,"\n");
}
static void vc_monitor(RvEmit *e) {
    if(vt_serial(e->boot->tasks)) vu_claim(e);
    if(e->boot->tasks->io->lists) {
        vl_allocator(e);
        if(e->boot->tasks->io->list_peers) vg_scheduler(e);
        vl_copy_body(e);
        vl_report(e);
    }
    if(e->boot->tasks->disk) vd_monitor(e);
    vc_slot(e);
    if(e->boot->tasks->io->issues) vi_monitor(e);
    if(e->boot->tasks->io->scopes) vs_monitor(e);
    if(e->boot->tasks->io->tickets) vw_monitor(e);
    vc_serve(e);
    vc_finish(e);
    vc_quiet(e);
}
