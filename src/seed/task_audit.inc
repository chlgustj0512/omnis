/* A bounded, execution-local accounting view. No list of past machines,
   values or receipts is kept alive. Observing a wait here never marks an
   error handled on behalf of a scope. */
static struct {
    unsigned normal,scopes,cleanups,files,denial[3];
    unsigned done,failed,cancelled,resource,child_failed;
    unsigned parks,reads,first,settled,unread_errors,root_errors,member_errors,cleanup_errors;
    unsigned requests,accepted;
    unsigned char action[2][2][2][2];
} audit;

#include "task_responsibility.inc"
static void audit_prepare(void) {
    if(audit_responsibility) responsibility_prepare();
    memset(&audit,0,sizeof(audit));
    for(int a=0;a<2;++a) for(int b=0;b<2;++b)
        for(int c=0;c<2;++c) for(int d=0;d<2;++d) {
            int decision=!a?0:1+b+2*(c&&d);
#ifdef OMNIS_BOOTSTRAP_NATIVE
            int verified=om_wait_action(a,b,c,d);
            if(decision!=verified)
                om_fail("E_BIND_PROFILE","작업 결과를 읽은 횟수와 구역의 실패 처리 규칙이 일치하지 않습니다.");
            decision=verified;
#endif
            audit.action[a][b][c][d]=(unsigned char)decision;
        }
}

static void audit_offer(CoreMachine *actor,CoreInst *inst,int pc,Value offer) {
    int group=inst->op==IR_SCOPE,cleanup=inst->op==IR_CLEANUP;
    int accepted=offer.tag==V_OK;
    if(!accepted) {
        core_require(offer.tag==V_ERR && offer.boolean>=0 && offer.boolean<3);
        ++audit.denial[offer.boolean];
    } else if(group) ++audit.scopes;
    else if(cleanup) ++audit.cleanups;
    else ++audit.normal;
    if(!audit_events) return;
#ifdef OMNIS_TASK_REVIEW
    if(task_review) review_count();
#endif
    static const char *const reasons[]={"capacity","budget","no-scope"};
    int site=trace_site(inst),target=trace_node(run_decls()[inst->a].node);
    CoreMachine *owner=task_owner(actor);
    audit_row();
    printf("\"event\":\"%s\",\"actor\":%u,\"owner\":%u,\"site\":%d,\"pc\":%d,\"target\":%d,\"operation\":\"%s\"",
           accepted?"admit":"deny",actor->serial,owner?owner->serial:0,site,pc,target,
           group?"task.scope":cleanup?"task.cleanup":"task.start");
    /* task_start has just committed exactly one serial. Cleanup returns a
       boolean registration receipt rather than a waitable ticket. */
    if(accepted) printf(",\"ticket\":%u",task_run->stats.started);
    else printf(",\"reason\":\"%s\"",reasons[offer.boolean]);
#ifdef OMNIS_TASK_REVIEW
    if(task_review&&accepted) printf(",\"frameLimit\":%u",task_frame_count(inst->a));
#endif
    puts("}");
}
static void audit_file(CoreMachine *actor,CoreInst *inst,int pc) {
    ++audit.files;
    if(!audit_events) return;
#ifdef OMNIS_TASK_REVIEW
    if(task_review) review_count();
#endif
    int site=trace_site(inst);
    audit_row();
    printf("\"event\":\"admit\",\"actor\":%u,\"owner\":%u,\"site\":%d,\"pc\":%d,\"operation\":\"file.close\",\"ticket\":%u}\n",
           actor->serial,task_owner(actor)->serial,site,pc,task_run->stats.started);
}
static void audit_cancel(CoreMachine *actor,CoreInst *inst,int pc,Value handle,int accepted) {
    ++audit.requests;
    if(accepted) ++audit.accepted;
    if(!audit_events) return;
#ifdef OMNIS_TASK_REVIEW
    if(task_review) review_count();
#endif
    int site=trace_site(inst);
    audit_row();
    printf("\"event\":\"request\",\"actor\":%u,\"ticket\":%u,\"site\":%d,\"pc\":%d,\"accepted\":%s}\n",
           actor->serial,((TaskReceipt *)handle.payload)->serial,site,pc,accepted?"true":"false");
}
static void audit_finish(CoreMachine *m,const char *event) {
    TaskReceipt *receipt=(TaskReceipt *)m->ticket;
    if(audit_responsibility) audit_reason_finish(receipt,event);
    if(equal(event,"done")) ++audit.done;
    else {
        if(equal(event,"failed")) ++audit.failed;
        else if(equal(event,"cancelled")) ++audit.cancelled;
        else if(equal(event,"resource")) ++audit.resource;
        else ++audit.child_failed;
        if(receipt->is_cleanup) ++audit.cleanup_errors;
        else {
            ++audit.unread_errors;
            if(receipt->owner) ++audit.member_errors; else ++audit.root_errors;
        }
    }
#ifdef OMNIS_TASK_REVIEW
    if(task_review) {
        review_count();
        if(equal(event,"done")||equal(event,"failed")) {
            audit_row();
            printf("\"event\":\"returned\",\"ticket\":%u",m->serial);
            review_value(m->result);
            puts("}");
        }
    }
#endif
    if(audit_events) {
        audit_row();
        printf("\"event\":\"finish\",\"ticket\":%u,\"outcome\":\"%s\"}\n",m->serial,event);
    }
}
static void audit_wait(CoreMachine *m,TaskReceipt *receipt,CoreInst *inst,int pc,int ready,int member) {
    int error=ready && receipt->result.tag==V_ERR;
    int action=audit.action[ready][receipt->audit_read][error&&!receipt->observed][member];
    if(!action) ++audit.parks;
    else {
        ++audit.reads;
        if(action==1||action==3) {
            ++audit.first;
            receipt->audit_read=1;
            if(error) {
                if(audit_responsibility) audit_reason_read(receipt);
                core_require(audit.unread_errors>0);
                --audit.unread_errors;
                if(!receipt->owner) { core_require(audit.root_errors>0); --audit.root_errors; }
            }
        }
        if(action>=3) {
            core_require(audit.member_errors>0);
            --audit.member_errors; ++audit.settled;
        }
    }
    if(!audit_events) return;
#ifdef OMNIS_TASK_REVIEW
    if(task_review) review_count();
#endif
    int site=trace_site(inst);
    audit_row();
    printf("\"event\":\"%s\",\"actor\":%u,\"ticket\":%u,\"site\":%d,\"pc\":%d",
           ready?"read":"park",m->serial,receipt->serial,site,pc);
    if(ready)
        printf(",\"outcome\":\"%s\",\"first\":%s,\"settled\":%s",wait_outcome(&receipt->result),
               action==1||action==3?"true":"false",action>=3?"true":"false");
    puts("}");
}
static void audit_counts(void) {
    unsigned waitable=audit.normal+audit.scopes;
    core_require(task_run->stats.started==waitable+audit.cleanups+audit.files &&
                 task_run->stats.denied==audit.denial[0]+audit.denial[1]+audit.denial[2] &&
                 task_run->stats.started==audit.done+audit.failed+audit.resource+audit.cancelled+audit.child_failed &&
                 audit.first<=waitable && audit.unread_errors<=waitable-audit.first);
    printf(",\"tasks\":%u,\"scopes\":%u,\"cleanups\":%u,\"fileClosers\":%u,\"denied\":%u"
           ",\"refusals\":{\"capacity\":%u,\"budget\":%u,\"noScope\":%u}"
           ",\"outcomes\":{\"done\":%u,\"failed\":%u,\"cancelled\":%u,\"resource\":%u,\"childFailed\":%u}"
           ",\"requests\":%u,\"accepted\":%u,\"parks\":%u,\"reads\":%u,\"distinctRead\":%u"
           ",\"unread\":%u,\"unreadFailures\":%u,\"unreadRootFailures\":%u"
           ",\"settledMembers\":%u,\"unsettledMemberFailures\":%u,\"cleanupFailures\":%u",
           audit.normal,audit.scopes,audit.cleanups,audit.files,task_run->stats.denied,audit.denial[0],audit.denial[1],audit.denial[2],
           audit.done,audit.failed,audit.cancelled,audit.resource,audit.child_failed,
           audit.requests,audit.accepted,audit.parks,audit.reads,audit.first,waitable-audit.first,
           audit.unread_errors,audit.root_errors,audit.settled,audit.member_errors,audit.cleanup_errors);
    if(audit_responsibility) responsibility_counts();
}

static void audit_header(Node *fn,const char *hash,const char *revision,const char *inputs,int grants) {
    audit_row();
    printf("\"event\":\"%s\",\"format\":\"omnis-task-audit/%d\",\"artifactSha256\":\"%s\",\"entryUnit\":%d,\"entryPath\":\"%s\",\"channelLimitBytes\":%zu,\"fileGrants\":%s",
           audit_events?"capture":"result",audit_responsibility?2:1,hash,fn->unit,fn->path_text,task_run->io.channel_budget,grants?"true":"false");
    if(fn->id) printf(",\"entryId\":\"%s\"",fn->id);
#if defined(OM_GROW_DOCUMENT) && defined(OMNIS_SOURCE_COMPILER)
    if(multiple_app_files && !fn->unit) {
        fputs(",\"entryFile\":",stdout); print_core_string(obc_basename(fn->filename));
    }
#endif
    if(revision) printf(",\"packageRevision\":\"%s\"",revision);
    if(*inputs) printf(",\"entryDataSha256\":\"%s\"",inputs);
}
