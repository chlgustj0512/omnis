/* Supplementary audit, never consulted when scheduling or returning a value.
   One accepted request determines the cancellation source. A later enclosing
   failure cannot overwrite it. Task handles are aliases, not ownership moves. */
enum { CANCEL_NONE,CANCEL_EXPLICIT,CANCEL_SCOPE,CANCEL_ROOT };
static const char *const audit_labels[]={"done","failed","resource","childFailed","explicitCancel","scopeCancel","rootCancel"};
static struct {
    unsigned char cause[5][4];
    unsigned ended[7],unread[7],root[7];
    unsigned visits,passes,partial;
} responsibility;
static void responsibility_prepare(void) {
    memset(&responsibility,0,sizeof(responsibility));
    for(int outcome=0;outcome<5;++outcome) for(int origin=0;origin<4;++origin) {
        int decision=outcome==4?(origin?3+origin:7):(origin?7:outcome);
#ifdef OMNIS_BOOTSTRAP_NATIVE
        static const char *const outcomes[]={"done","failed","resource","child-failed","cancelled"};
        static const char *const origins[]={"none","explicit","scope","root"};
        int verified=om_exit_cause(outcomes[outcome],origins[origin]);
        if(verified!=decision) om_fail("E_BIND_PROFILE","작업의 종료 사유와 취소 요청 주체 판정이 다릅니다.");
        decision=verified;
#endif
        responsibility.cause[outcome][origin]=(unsigned char)decision;
    }
}
static void audit_origin(CoreMachine *m,unsigned actor,unsigned origin) {
    TaskReceipt *receipt=(TaskReceipt *)m->ticket;
    core_require(receipt && !receipt->cancel_origin && origin>=CANCEL_EXPLICIT && origin<=CANCEL_ROOT);
    receipt->cancel_origin=origin;
    if(audit_events&&origin!=CANCEL_EXPLICIT)
        printf("{\"event\":\"automatic\",\"actor\":%u,\"ticket\":%u,\"origin\":\"%s\"}\n",
               actor,m->serial,origin==CANCEL_SCOPE?"scope":"root");
}
static unsigned audit_reason(TaskReceipt *receipt,const char *event) {
    int index=equal(event,"done")?0:equal(event,"failed")?1:equal(event,"resource")?2:
              equal(event,"child-failed")?3:4;
    unsigned reason=responsibility.cause[index][receipt->cancel_origin];
    core_require(reason<7);
    return reason;
}
static void audit_reason_finish(TaskReceipt *receipt,const char *event) {
    unsigned reason=audit_reason(receipt,event);
    ++responsibility.ended[reason];
    if(reason&&!receipt->is_cleanup) {
        ++responsibility.unread[reason];
        if(!receipt->owner) ++responsibility.root[reason];
    }
}
static void audit_reason_read(TaskReceipt *receipt) {
    unsigned reason=audit_reason(receipt,wait_outcome(&receipt->result));
    core_require(reason&&responsibility.unread[reason]);
    --responsibility.unread[reason];
    if(!receipt->owner) {
        core_require(responsibility.root[reason]>0);
        --responsibility.root[reason];
    }
}
static void audit_histogram(const char *name,const unsigned *counts,unsigned total,int start) {
    printf(",\"%s\":{",name);
    unsigned sum=0;
    for(int k=start;k<7;++k) {
        sum+=counts[k];
        printf("%s\"%s\":%u",k==start?"":",",audit_labels[k],counts[k]);
    }
    core_require(sum==total);
    putchar('}');
}
static void responsibility_counts(void) {
    audit_histogram("byCause",responsibility.ended,task_run->stats.started,0);
    audit_histogram("unreadByCause",responsibility.unread,audit.unread_errors,1);
    audit_histogram("unreadRootByCause",responsibility.root,audit.root_errors,1);
    printf(",\"requireRead\":%s,\"allTicketErrorsRead\":%s",audit_require_read?"true":"false",
           audit.unread_errors?"false":"true");
    if(audit_passes) printf(",\"passes\":%u,\"passesComplete\":%s",responsibility.passes,responsibility.partial?"false":"true");
}

/* Inspect actual arguments only after the invocation succeeded. The trace
   never retains a Value or traverses the result of an opaque handle. Limit
   expansion of shared subtrees independently of guest fuel and GC. */
typedef struct {
    CoreMachine *actor;
    CoreInst *inst;
    const char *kind;
    int pc,slot;
    unsigned peer;
    int path[128];
} AuditPass;
static void audit_value(AuditPass *p,Value value,int depth) {
    if(responsibility.partial) return;
    if(responsibility.visits>=1048576u||depth>=128) { responsibility.partial=1; return; }
    ++responsibility.visits;
    Family family=run_types()[value.type].family;
    if(family==F_TASK) {
        TaskReceipt *ticket=(TaskReceipt *)value.payload;
        int site=trace_site(p->inst);
        printf("{\"event\":\"pass\",\"actor\":%u,\"ticket\":%u,\"site\":%d,\"pc\":%d,\"kind\":\"%s\"",
               p->actor->serial,ticket->serial,site,p->pc,p->kind);
        if(p->slot>=0) printf(",\"slot\":%d",p->slot);
        if(p->peer) printf(",\"peer\":%u",p->peer);
        fputs(",\"path\":[",stdout);
        for(int k=0;k<depth;++k) printf("%s%d",k?",":"",p->path[k]);
        puts("]}"); ++responsibility.passes;
    } else if(family==F_LIST||family==F_ARRAY||family==F_RECORD) {
        for(unsigned k=0;k<value.length && !responsibility.partial;++k) {
            p->path[depth]=(int)k;
            audit_value(p,list_item(value,k),depth+1);
        }
    } else if(matchable(value.type)&&(value.inline_type||value.payload)) {
        p->path[depth]=-1;
        audit_value(p,unwrap(value),depth+1);
    }
}
static void audit_arguments(CoreMachine *m,CoreInst *inst,int pc,Value *args,unsigned spawn) {
    AuditPass p={.actor=m,.inst=inst,.pc=pc,.kind=spawn?"spawn":"call",.peer=spawn?task_run->stats.started:0};
    for(int i=0;i<inst->b;++i) {
        p.slot=inst->arg_slots[i];
        audit_value(&p,args[i],0);
    }
}
static void audit_return(CoreMachine *m,CoreInst *inst,int pc,Value value) {
    AuditPass p={.actor=m,.inst=inst,.pc=pc,.slot=-1,.kind=m->depth>1?"return":m->serial?"body":"entry"};
    audit_value(&p,value,0);
}
static void audit_received(CoreMachine *m,CoreInst *inst,int pc,Value handle) {
    AuditPass p={.actor=m,.inst=inst,.pc=pc,.slot=-1,.kind="receive",.peer=((TaskReceipt *)handle.payload)->serial};
    audit_value(&p,*handle.payload,0);
}
