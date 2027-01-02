/* Cooperative round-robin scheduling. An immutable ticket points to one
   completion cell. Finishing releases the machine's stack and its active
   slot, even if several consumers retain tickets to the same result. */
#define TASK_SLOTS 64
static unsigned task_quantum=32;
static inline int task_io_option(TaskIO *io,const char *key,const char *value) {
    if((equal(key,"--channel-bytes")&&!io->channel_set)||(equal(key,"--chunk-bytes")&&!io->chunks.enabled)) {
        int chunks=equal(key,"--chunk-bytes");
        const char *p=value; size_t bytes=0;
        if(!*p) om_fail("E_ARGUMENT","메모리 예산을 지정하세요.");
        for(;*p;++p) {
            if(!digit(*p)||bytes>(MEMORY_LIMIT-(unsigned)(*p-'0'))/10)
                om_fail(chunks?"E_CHUNK_BUDGET":"E_CHANNEL_BUDGET","예산은 0~134217728 사이의 바이트 수입니다.");
            bytes=10*bytes+(unsigned)(*p-'0');
        }
        if(chunks) { io->chunks.enabled=1; io->chunks.limit=bytes; }
        else { io->channel_budget=bytes; io->channel_set=1; }
        return 1;
    }
    return 0;
}

/* Inspect saved frames before publication. A stall is reported only
   after all retryable reads have been ruled out. */
static void (*task_observer)(CoreMachine *,int,unsigned long,const TurnPoint *);
static void (*task_stall)(CoreMachine *);
#define TASK_DEFAULT_FUEL 250000u
static int task_trace,wait_trace;
/* Sequence numbers belong to this transport, never to program identity.
   Count every JSON row, including sites, returns and the final result. */
static void audit_row(void) {
#ifdef OMNIS_TASK_REVIEW
    if(review_stream) {
        static unsigned sequence;
        if(sequence==UINT_MAX) om_fail("E_TASK_REVIEW","작업 기록의 순번 범위를 넘었습니다.");
        printf("{\"sequence\":%u,",sequence++);
        return;
    }
#endif
    putchar('{');
}
#include "channels.inc"
static int trace_node(Node *n) {
    int site=n->document_index;
#ifdef OM_GROW_DOCUMENT
    if(!n->site_reported) {
        n->site_reported=1;
#else
    static unsigned char reported_sites[MAX_NODES];
    if(!reported_sites[site]) {
        reported_sites[site]=1;
#endif
        /* Source and OBC validation precede navigation by path or UUID. */
        audit_row();
        printf("\"event\":\"site\",\"site\":%d,\"unit\":%d,\"path\":\"%s\",\"line\":%d",
               site,n->unit,n->path_text,n->line);
#if defined(OM_GROW_DOCUMENT) && defined(OMNIS_SOURCE_COMPILER)
        const VerifiedProgram *p=run_program();
        if((p?p->multiple:multiple_app_files) && !n->unit) {
            fputs(",\"appFile\":",stdout); print_core_string(obc_basename(n->filename));
        }
#endif
        if(n->id) printf(",\"id\":\"%s\"",n->id);
        puts("}");
    }
    return site;
}
static int trace_site(CoreInst *inst) { return trace_node(inst->source); }
static void task_event(const char *event,unsigned actor,unsigned ticket) {
    if(task_trace) printf("{\"event\":\"%s\",\"actor\":%u,\"ticket\":%u}\n",event,actor,ticket);
}
static CoreMachine *task_owner(CoreMachine *m) { return m->is_scope?m:m->owner; }
static const char *wait_outcome(const Value *result) {
    if(result->tag==V_OK) return "done";
    const Value *reason=result->payload;
    if(reason->tag==V_EXEC_FAILED) return "failed";
    return reason->boolean==STOP_CANCELLED?"cancelled":reason->boolean==STOP_CHILD?"child-failed":"resource";
}
#include "task_audit.inc"
static void task_wait_event(CoreMachine *m,Value handle,CoreInst *inst,int pc) {
    int ready=handle.payload->type!=0;
    task_event(ready?"read":"park",m->serial,(unsigned)handle.boolean);
    if(wait_trace) {
        int site=trace_site(inst);
        printf("{\"event\":\"%s\",\"actor\":%u,\"ticket\":%u,\"site\":%d,\"pc\":%d",
               ready?"read":"park",m->serial,(unsigned)handle.boolean,site,pc);
        if(ready) printf(",\"outcome\":\"%s\"",wait_outcome(handle.payload));
        puts("}");
    }
    TaskReceipt *receipt=(TaskReceipt *)handle.payload;
    CoreMachine *owner=task_owner(m);
    if(task_audit) audit_wait(m,receipt,inst,pc,ready,owner && receipt->owner==owner->serial);
    if(ready&&receipt->result.tag==V_ERR&&!receipt->observed&&owner&&receipt->owner==owner->serial) {
        core_require(owner->unobserved>0); --owner->unobserved; receipt->observed=1;
    }
}
static Value task_refusal(Type t,int reason) {
    ++task_run->stats.denied;
    return (Value){.type=t,.inline_type=run_types()[t].second,.tag=V_ERR,.boolean=reason};
}
static void task_enqueue(CoreMachine *m) {
    CoreMachine **tail=&task_run->head;
    while(*tail) tail=&(*tail)->next;
    m->next=NULL; *tail=m;
}
/* Ordinary children, scopes and deferred closes start at an instruction
   boundary with all caller operands still live. Collect only BEFORE taking
   the rollback mark. A partial reservation must never become a GC root or
   cause a second evaluation of arguments or a second host acquisition. */
static CoreMachine *task_reserve(CoreMachine *owner,const CoreInst *i,const Value *args,
                                 Allocation **rollback) {
    const CoreFunction *entry=i->op==IR_FILE_OPEN?NULL:&run_code()[i->a];
    size_t extra=0;
    if(entry) {
#ifdef OMNIS_TASK_FRAMES
        extra=(task_frame_count(i->a)-1)*sizeof(CoreFrame);
#else
        if(entry->calls_function) extra=(MAX_DEPTH-1)*sizeof(CoreFrame);
#endif
    }
    size_t machine=sizeof(CoreMachine)+extra;
    size_t need=3*sizeof(Allocation)+machine+sizeof(TaskReceipt)+sizeof(Value);
    if(owner) need+=sizeof(Allocation)+sizeof(TaskIssueLink);
    if(entry) need+=core_frame_bytes(entry,NULL);
    if(need>room_for(need)) {
        gc_room(need);
        if(need>available_bytes()) return NULL;
    }
    Allocation *base=*allocation_head();
    jmp_buf trap; jmp_buf *outer=task_run->trap;
    if(setjmp(trap)) {
        task_run->trap=outer;
        release_scratch(base);
        return NULL;
    }
    task_run->trap=&trap;
    CoreMachine *child=om_alloc(machine);
    if(extra) child->deeper=(CoreFrame *)(child+1);
    child->frame_limit=1+(int)(extra/sizeof(CoreFrame));
    TaskReceipt *receipt=om_alloc(sizeof(*receipt));
    child->ticket=&receipt->result; child->reason_cell=om_alloc(sizeof(Value));
    child->owner=owner;
    if(owner) { child->issue_link=om_alloc(sizeof(*child->issue_link)); receipt->owner=owner->serial; }
    if(entry) core_enter(child,i->a,args,i->arg_slots);
    task_run->trap=outer;
    if(rollback) *rollback=base;
    return child;
}
static void task_admit(CoreMachine *child) {
    ((TaskReceipt *)child->ticket)->serial=child->serial=++task_run->stats.started;
    if(++task_run->count>task_run->stats.peak) task_run->stats.peak=task_run->count;
}
static void task_attach_cleanup(CoreMachine *owner,CoreMachine *child) {
    child->owner=owner;
    TaskReceipt *receipt=(TaskReceipt *)child->ticket;
    receipt->owner=owner->serial; receipt->is_cleanup=1;
    child->next=owner->cleanups; owner->cleanups=child;
}
static void task_defer(CoreMachine *actor,CoreMachine *child) {
    task_attach_cleanup(child->owner,child);
    task_event("cleanup-register",actor->serial,child->serial);
}
#include "file_resources.inc"
static Value task_start(CoreMachine *actor,CoreInst *i,Value *args) {
    int cleanup=i->op==IR_CLEANUP;
    CoreMachine *owner=task_owner(actor);
    Type ticket=run_types()[i->type].first;
    unsigned fuel=TASK_DEFAULT_FUEL;
    if(i->c&&(args[i->b].number.sign<0||!num_bounded_unsigned(args[i->b].number,UINT_MAX,&fuel)))
        return task_refusal(i->type,1);
    if(cleanup&&!owner) return task_refusal(i->type,2);
    if(task_run->count==TASK_SLOTS) return task_refusal(i->type,0);
    CoreMachine *child=task_reserve(owner,i,args,NULL);
    if(!child) return task_refusal(i->type,0);
    child->is_scope=i->op==IR_SCOPE||cleanup;
    child->wait_type=cleanup?cleanup_wait_type(run_decls()[i->a].result):task_wait_type(ticket); child->fuel=fuel;
    task_admit(child);
    if(operand_trace) {
        CoreFrame *caller=core_frame(actor,actor->depth);
        int base=(int)(args-(caller->values+run_code()[caller->fn].slots));
        operand_arguments(actor,actor->depth,child,i,base);
    }
    if(i->a==watch_function) {
        CoreFrame *caller=core_frame(actor,actor->depth);
        watch_enter(child,i->source,(int)(i-run_code()[caller->fn].code),actor->serial,actor->depth);
    }
    if(cleanup) {
        task_defer(actor,child);
        return (Value){.type=i->type,.inline_type=TY_BOOLEAN,.tag=V_OK,.boolean=1};
    }
    task_enqueue(child);
    if(owner) ++owner->children;
    task_event("start",task_run->actor,child->serial);
    if(child->is_scope) task_event("scope-open",owner?owner->serial:0,child->serial);
    return (Value){.type=i->type,.inline_type=ticket,.tag=V_OK,.boolean=(int)child->serial,.payload=child->ticket};
}
static int task_request_cancel(CoreMachine *m,unsigned actor,unsigned origin);
static void task_cancel_members(CoreMachine *scope) {
    for(CoreMachine *m=task_run->head;m;m=m->next)
        if(m->owner==scope) (void)task_request_cancel(m,scope->serial,CANCEL_SCOPE);
}
static int task_request_cancel(CoreMachine *m,unsigned actor,unsigned origin) {
    /* Cleanup has its own admission budget. A late cancellation of its
       owner must not abandon work that has already been reserved. */
    if(((TaskReceipt *)m->ticket)->is_cleanup) return 0;
    /* A failed body keeps its original cause while its children drain. */
    if(m->cancel_requested||m->closing==CORE_LIMIT||
       (m->closing==CORE_DONE&&m->result.tag==V_ERR)) return 0;
    if(audit_responsibility) audit_origin(m,actor,origin);
    m->cancel_requested=1; m->stop_reason=STOP_CANCELLED;
    task_event("cancel",actor,m->serial);
    channel_finish(m,CH_CANCELLED);
    if(m->closing) m->closing=CORE_LIMIT;
    if(m->is_scope) task_cancel_members(m);
    return 1;
}
static int task_cancel(Value handle) {
    for(CoreMachine *m=task_run->head;m;m=m->next) if(m->ticket&&m->ticket==handle.payload) {
        return task_request_cancel(m,task_run->actor,CANCEL_EXPLICIT);
    }
    return 0;
}
static void task_complete(CoreMachine *m,int status) {
    Type wait=m->wait_type;
    if(operand_trace&&(status!=CORE_DONE||m->file_slot)) {
        /* A cancelled, limited or synthetic file task can supersede a body
           that already returned. Publish the actual runtime boundary. */
        printf("{\"event\":\"runtime-result\",\"actor\":%u}\n",m->serial);
    }
    const char *event=status==CORE_DONE?(m->result.tag==V_OK?"done":"failed"):
        m->stop_reason==STOP_CANCELLED?"cancelled":m->stop_reason==STOP_CHILD?"child-failed":"resource";
    if(task_audit) audit_finish(m,event);
    task_event(event,m->serial,m->serial);
    if(status==CORE_DONE&&m->result.tag==V_OK) {
        *m->ticket=m->result; m->ticket->type=wait; ++task_run->stats.finished; return;
    }
    Value *reason=m->reason_cell; Type type=run_types()[wait].second;
    if(status==CORE_DONE) {
        core_require(m->result.tag==V_ERR);
        *reason=m->result; reason->tag=V_EXEC_FAILED; reason->type=type; ++task_run->stats.failed;
    } else {
        *reason=(Value){.type=type,.inline_type=run_types()[type].second,.tag=V_STOPPED,.boolean=(int)m->stop_reason};
        if(m->stop_reason==STOP_CANCELLED) ++task_run->stats.cancelled;
        else if(m->stop_reason==STOP_CHILD) ++task_run->stats.failed;
        else ++task_run->stats.limited;
    }
    *m->ticket=(Value){.type=wait,.tag=V_ERR,.payload=reason};
}
static Value task_inspect(CoreInst *i,Value handle) {
    const TypeInfo *info=run_types();
    Type t=i->type; TaskReceipt *receipt=(TaskReceipt *)handle.payload;
    core_require(receipt!=NULL);
    if(i->op==IR_IS_CLEANUP) return (Value){.type=TY_BOOLEAN,.boolean=(int)receipt->is_cleanup};
    if(i->op==IR_ISSUE_ID) {
        char id[24]; snprintf(id,sizeof(id),"%u",receipt->serial);
        return (Value){.type=TY_INTEGER,.number=num_literal(id)};
    }
    Value out={.type=t,.tag=V_NONE};
    if(!receipt->result.type) return out;
    if(i->op==IR_REASON) {
        core_require(receipt->result.tag==V_ERR);
        Value *reason=receipt->result.payload;
        if(reason->type==info[t].first) { out.tag=V_SOME; out.payload=reason; }
        else if(reason->tag==V_STOPPED) {
            out.tag=V_SOME; out.payload=om_alloc(sizeof(*out.payload));
            *out.payload=*reason; out.payload->type=info[t].first;
        }
        return out;
    }
    out.tag=V_SOME; out.inline_type=info[t].first; out.length=receipt->count;
    if(out.length) {
        out.storage=list_storage(out.length,out.length); out.storage->used=out.length;
        unsigned k=0;
        for(TaskIssueLink *link=receipt->first;link;link=link->next) {
            om_tick(); out.storage->items[k++]=(Value){.type=info[out.inline_type].first,.payload=&link->child->result};
        }
    }
    return out;
}
/* Every member reserves its failure link at admission. Publishing a
   terminal state and handing its cause to the owner cannot allocate. */
static void task_publish(CoreMachine *m,int status) {
    if(status==CORE_DONE&&m->result.tag==V_OK&&m->unobserved) {
        m->stop_reason=STOP_CHILD; status=CORE_LIMIT;
    }
    task_complete(m,status);
    CoreMachine *owner=m->owner;
    if(!owner) return;
    --owner->children;
    if(m->ticket->tag==V_ERR) {
        TaskReceipt *group=(TaskReceipt *)owner->ticket;
        TaskIssueLink *link=m->issue_link; link->child=(TaskReceipt *)m->ticket;
        if(group->last) group->last->next=link; else group->first=link;
        group->last=link; ++group->count; ++owner->unobserved;
    }
}
/* A host slice may stop in the middle of an actor's turn. Preserve the
   round boundary (new children join the next round), the remaining quantum
   and the caller's reuse cache. No C stack address survives suspension. */
typedef struct {
    CoreMachine **link,*last;
    unsigned remaining;
    int progress;
#ifdef OMNIS_TASK_FRAMES
    CallStorage storage;
#endif
} TaskCursor;
static int task_compute(TaskCursor *c,CoreMachine *m,unsigned commands,TurnPoint *observed) {
#ifdef OMNIS_TASK_FRAMES
    if(!c->remaining) c->storage=(CallStorage){.after_entry=core_allocated_bytes()};
    return core_advance(m,commands,observed,1,&c->storage);
#else
    (void)c;
    return core_turn(m,commands,observed);
#endif
}
static int task_turn(TaskCursor *c,CoreMachine *m,unsigned commands,TurnPoint *observed) {
    if(m->file_slot) { file_finish(m); return CORE_DONE; }
    if(m->cancel_requested) return CORE_LIMIT;
    jmp_buf trap; GcRoot *roots=task_run->temps;
    /* Keep the saved state unchanged across setjmp. Both the charged
       counter and any observed instruction live in the caller. */
    SavedExecution outer=enter_execution(&m->ticks,&trap);
    int status;
    if(setjmp(trap)) {
        task_run->temps=roots;
        status=CORE_LIMIT;
    } else status=task_compute(c,m,commands,observed);
    leave_execution(outer);
    return status;
}
static void pending_location(CoreMachine *m) {
    CoreFrame *frame=core_frame(m,m->depth);
    instruction_location(&run_code()[frame->fn].code[frame->pc]);
}
/* Both runners blame a live wait, not the last actor to run. Prefer a
   channel operation to a parent's wait for its child. Closing machines
   no longer own an instruction to resume. */
static _Noreturn void task_deadlock(void) {
    CoreMachine *focus=NULL;
    for(CoreMachine *m=task_run->head;m;m=m->next) {
        if(m->closing) continue;
        if(!focus) focus=m;
        if(channel_waiting(m)) { focus=m; break; }
    }
    if(focus) pending_location(focus);
    if(task_stall) task_stall(focus);
    om_fail("E_TASK_CYCLE","모든 작업이 완료되지 않은 다른 작업을 기다립니다.");
}
/* A zero boundary drains the queue, as in standalone execution. For a
   finite OBC slice, return the actor about to execute the next instruction.
   Cancellation, publication and fuel refusal can finish with zero commands. */
static CoreMachine *task_advance(TaskCursor *c,unsigned long boundary) {
    while(task_run->head) {
        if(!c->link) {
            c->progress=0;
            c->last=task_run->head;
            while(c->last->next) c->last=c->last->next;
            c->link=&task_run->head;
        }
        for(CoreMachine **link=c->link;*link;) {
            CoreMachine *m=*link;
            int end_of_round=m==c->last;
            if((m->closing&&m->children)||(!m->closing&&!m->cancel_requested&&
               (m->chunk_wait==CHUNK_PARKED||(m->waiting&&!m->waiting->type)||!channel_ready(m)))) {
                link=&m->next; if(end_of_round) break;
                continue;
            }
            if(m->request.site) channel_resume(m);
            unsigned allotment=c->remaining?c->remaining:task_quantum;
            unsigned commands=allotment;
            if(boundary && !m->closing && !m->cancel_requested && (!m->ticket||m->fuel)
               && task_run->dispatches<TASK_SCOPE_LIMIT) {
                if(task_run->budget.instructions==boundary) { c->link=link; return m; }
                if(commands>boundary-task_run->budget.instructions) commands=(unsigned)(boundary-task_run->budget.instructions);
            }
            m->waiting=NULL;
            task_run->actor=m->serial;
            unsigned long before=task_run->dispatches;
            TurnPoint observed={0};
            int status=m->closing?m->closing:m->ticket?
                task_turn(c,m,commands,task_observer?&observed:NULL):task_compute(c,m,commands,NULL);
            if(status==CORE_READY && commands<allotment) {
                c->remaining=allotment-commands;
                continue;
            }
            c->remaining=0;
            ++task_run->stats.turns; c->progress=1;
            if(task_observer) task_observer(m,status,task_run->dispatches-before,observed.at?&observed:NULL);
            if(status==CORE_WAITING) ++task_run->stats.waits;
            if(status==CORE_DONE||status==CORE_LIMIT) {
                channel_finish(m,status==CORE_DONE?(m->result.tag==V_ERR?CH_FAILED:CH_CLOSED):
                                  m->stop_reason==STOP_CANCELLED?CH_CANCELLED:CH_LIMITED);
                if(m->is_scope&&!m->closing) {
                    m->closing=status; task_event("scope-close",m->serial,m->serial);
                    if(status==CORE_LIMIT||m->result.tag==V_ERR) task_cancel_members(m);
                }
                if(!m->children&&m->cleanups) {
                    CoreMachine *cleanup=m->cleanups;
                    m->cleanups=cleanup->next;
                    ++m->children;
                    task_enqueue(cleanup);
                    task_event("cleanup-run",m->serial,cleanup->serial);
                }
                if(m->children) link=&m->next;
                else {
                    if(m->ticket) { task_publish(m,status); --task_run->count; }
                    else if(run_types()[m->result.type].family==F_RESULT&&m->result.tag==V_ERR)
                        for(CoreMachine *child=m->next;child;child=child->next)
                            if(!child->owner) {
                                if(child->is_scope) (void)task_request_cancel(child,0,CANCEL_ROOT);
                                else {
                                    if(audit_responsibility&&!child->cancel_requested) audit_origin(child,0,CANCEL_ROOT);
                                    child->cancel_requested=1; child->stop_reason=STOP_CANCELLED;
                                    channel_finish(child,CH_CANCELLED);
                                }
                            }
                    if(watch_function>=0&&m->serial) printf("{\"event\":\"actor-end\",\"actor\":%u}\n",m->serial);
                    *link=m->next;
                }
            } else link=&m->next;
            if(end_of_round) break;
        }
        c->link=NULL;
        if(!c->progress) {
            /* Let runnable consumers drain first. At quiescence grant one
               parked reader a retry in stable queue order. Its operands
               were already evaluated and it has not issued any host read. */
            CoreMachine *reader=task_run->head;
            while(reader&&reader->chunk_wait!=CHUNK_PARKED) reader=reader->next;
            if(!reader) task_deadlock();
            reader->chunk_wait=CHUNK_RETRY;
        }
    }
    return NULL;
}
static void task_schedule(void) {
    /* Reset only the schedule. Entry arguments can already have caused
       collections and consumed part of this program's allowance. */
    task_run->root=task_run->head;
    task_run->stats=(TaskStats){0};
    task_run->dispatches=0;
    task_run->count=task_run->actor=0;
    task_run->channel_serial=task_run->channel_parks=0;
    task_run->channel_reserved=0;
    TaskCursor cursor={0};
    (void)task_advance(&cursor,0);
}
