#ifndef OMNIS_GENERATOR_EXPORT
#include "visits.inc"
#endif
/* The compiler and bytecode loader both check operand types at control-flow
   joins and size the stack per frame before entering the interpreter. */
typedef struct CoreStackType CoreStackType;
struct CoreStackType { Type type; int depth; CoreStackType *prev; };
typedef struct {
    CoreFunction *fn; CoreStackType **entry; unsigned char *seen; int *work,count;
} CoreCheck;
static unsigned obc_proof_work;
static void obc_meter(unsigned amount) {
    if(amount>16000000u-obc_proof_work) om_fail("E_RESOURCE","바이트코드 검사 연산 한도를 넘었습니다.");
    obc_proof_work+=amount;
}
static void core_require(int valid) {
    if(!valid) om_fail(loaded_obc?"E_OBC":"E_INTERNAL","중간 명령의 자료형·위치·스택 계약이 맞지 않습니다.");
}
static CoreStackType *core_push_type(CoreCheck *v,CoreStackType *s,Type t) {
    core_require(t>=0 && t<type_count);
    CoreStackType *next=om_alloc(sizeof(*next)); *next=(CoreStackType){t,s?s->depth+1:1,s};
    if(v->fn->stack_size<next->depth) v->fn->stack_size=next->depth;
    return next;
}
static CoreStackType *core_pop_type(CoreStackType *s,Type expected) {
    core_require(s!=NULL && (expected==TY_NONE||compatible(expected,s->type))); return s->prev;
}
static void core_edge(CoreCheck *v,int pc,CoreStackType *s) {
    core_require(pc>=0&&pc<v->fn->count);
    if(!v->seen[pc]) {
        v->seen[pc]=1; v->entry[pc]=s; v->work[v->count++]=pc; return;
    }
    CoreStackType *other=v->entry[pc];
    while(s!=other) {
        if(portable_core) obc_meter(1);
        core_require(s && other && s->depth==other->depth && s->type==other->type);
        s=s->prev; other=other->prev;
    }
}
#ifdef OMNIS_GENERATOR_EXPORT
static void verify_depths(CoreFunction *f,int *depths) {
#else
static void verify_entries(CoreFunction *f,int *depths,CoreStackType ***keep) {
#endif
    Allocation *base=allocations; size_t base_bytes=allocated;
    CoreCheck v={.fn=f,.entry=om_alloc((size_t)f->count*sizeof(CoreStackType *)),
        .seen=om_alloc((size_t)f->count),.work=om_alloc((size_t)f->count*sizeof(int))};
    core_edge(&v,0,NULL);
    while(v.count) {
        int pc=v.work[--v.count]; CoreInst *i=&f->code[pc]; CoreStackType *s=v.entry[pc];
        Type t=i->type; location(i->source); current_line=i->line;
        core_require(t>=0&&t<type_count);
        switch(i->op) {
            case IR_TICK: break;
            case IR_CONST:
                core_require(i->literal && i->literal->type==t); s=core_push_type(&v,s,t); break;
            case IR_LOAD: case IR_STORE:
                core_require(i->a>=0&&i->a<f->slots&&f->locals[i->a]==t);
                s=i->op==IR_LOAD?core_push_type(&v,s,t):core_pop_type(s,t); break;
            case IR_DROP: s=core_pop_type(s,TY_NONE); break;
            case IR_UNARY: s=core_push_type(&v,core_pop_type(s,i->a),t); break;
            case IR_BINARY: s=core_pop_type(s,i->b); s=core_push_type(&v,core_pop_type(s,i->a),t); break;
            case IR_ARRAY_OP:
                core_require(array_instruction_types(i->a,i->b,i->c,t));
                if(i->b==ARR_AT) s=core_pop_type(s,TY_INTEGER);
                s=core_push_type(&v,core_pop_type(s,i->a),t);
                break;
            case IR_TEXT_TAKE: case IR_TEXT_REPLACE:
                core_require(text_instruction_result(i->op,t));
                s=core_pop_type(s,TY_TEXT);
                s=core_pop_type(s,i->op==IR_TEXT_TAKE?TY_INTEGER:TY_TEXT);
                s=core_pop_type(s,TY_TEXT);
                s=core_push_type(&v,s,t); break;
            case IR_LIST_REPLACE: {
                Type list=types[t].first;
                core_require(types[t].family==F_OPTION&&types[list].family==F_LIST);
                s=core_pop_type(s,types[list].first);
                s=core_pop_type(s,TY_INTEGER);
                s=core_push_type(&v,core_pop_type(s,list),t);
                break;
            }
            case IR_SHORT:
                core_require(s&&truth_type(s->type)&&truth_type(t));
                core_edge(&v,i->b,core_push_type(&v,s->prev,t)); break;
            case IR_CHILD_FAILED: case IR_CANCELLED: case IR_CANCEL: case IR_WAIT:
                core_require(i->op==IR_WAIT?is_wait_type(t,i->a):
                    t==TY_BOOLEAN&&types[i->a].family==(i->op==IR_CANCEL?F_TASK:F_STOP_REASON));
                s=core_push_type(&v,core_pop_type(s,i->a),t); break;
            case IR_ISSUES:
                core_require(i->a>0&&i->a<type_count&&(types[i->a].family==F_TASK||types[i->a].family==F_ISSUE));
                core_require(types[t].family==F_OPTION&&types[types[t].first].family==F_LIST&&
                             types[types[types[t].first].first].family==F_ISSUE);
                s=core_push_type(&v,core_pop_type(s,i->a),t); break;
            case IR_CHANNEL:
                core_require(channel_instruction_types(i->c,i->a,t));
                if(i->c==CH_SEND) {
                    core_require(s&&s->type==types[i->a].first); s=s->prev;
                }
                if(i->c>CH_DIRECT) s=core_pop_type(s,i->a);
                s=core_push_type(&v,s,t); break;
            case IR_FILE_RECEIVE: case IR_FILE_MOVE:
                core_require(file_handoff_types(i->op,i->a,i->b,t));
                if(i->op==IR_FILE_MOVE) s=core_pop_type(core_pop_type(s,i->b),i->a);
                s=core_push_type(&v,s,t); break;
            case IR_FILE_CHUNK: case IR_FILE_CHUNK_MAX: case IR_CHUNK_LENGTH: case IR_CHUNK_AT:
            case IR_FILE_OPEN: case IR_FILE_BYTE: case IR_FILE_CODE: case IR_FILE_OS_CODE: {
                core_require(file_instruction_types(i->op,i->a,t));
                for(int n=file_input_count(i->op);n>1;--n) s=core_pop_type(s,TY_INTEGER);
                s=core_push_type(&v,core_pop_type(s,i->a),t); break;
            }
            case IR_IS_CLEANUP: case IR_REASON: case IR_ISSUE_ID:
                core_require(i->a>0&&i->a<type_count&&types[i->a].family==F_ISSUE);
                core_require(i->op==IR_IS_CLEANUP?t==TY_BOOLEAN:i->op==IR_ISSUE_ID?t==TY_INTEGER:
                             types[t].family==F_OPTION&&types[types[t].first].family==F_TASK_REASON);
                s=core_push_type(&v,core_pop_type(s,i->a),t); break;
            case IR_CLEANUP: case IR_SCOPE: case IR_START: case IR_CALL: {
                core_require(i->a>=0&&i->a<function_count);
                if(i->op==IR_CALL) f->calls_function=1;
                Function *callee=&functions[i->a]; unsigned used=0;
                core_require(i->b==callee->params);
                if(i->op!=IR_CALL) {
                    core_require((i->op==IR_CLEANUP?is_cleanup_type(t,callee->result):is_start_type(t,callee->result)) && (i->c==0||i->c==1));
                    if(i->c) s=core_pop_type(s,TY_INTEGER);
                } else core_require(t==callee->result);
                for(int p=i->b;p--;) {
                    int slot=i->arg_slots[p]; core_require(slot>=0&&slot<i->b&&!(used&(1u<<slot)));
                    used|=1u<<slot; s=core_pop_type(s,callee->inputs[slot]->declared);
                }
                s=core_push_type(&v,s,t); break;
            }
            case IR_RETURN: core_require(t==f->result&&core_pop_type(s,t)==NULL); continue;
            case IR_JUMP: core_edge(&v,i->a,s); continue;
            case IR_BRANCH:
                core_require(truth_type(t)); s=core_pop_type(s,t);
                core_edge(&v,i->a,s); core_edge(&v,i->b,s); core_edge(&v,i->c,s); continue;
            case IR_TAG_BRANCH:
                core_require(matchable(t));
                s=core_pop_type(s,t);
                core_edge(&v,i->a,core_push_type(&v,s,types[t].first));
                core_edge(&v,i->b,core_push_type(&v,s,types[t].second)); continue;
            case IR_PROPAGATE:
                core_require(types[t].family==F_RESULT&&types[f->result].family==F_RESULT&&types[f->result].second==types[t].second);
                s=core_push_type(&v,core_pop_type(s,t),types[t].first); break;
            case IR_VARIANT:
                core_require(i->a>V_INVALID&&i->a<=V_STOPPED&&variants[i->a].family==types[t].family);
                s=core_push_type(&v,s,t); break;
            case IR_PAYLOAD:
                s=core_pop_type(s,t); core_require(s&&s->type==i->a); break;
            case IR_LIST: core_require(types[t].family==F_LIST&&i->a>=0); s=core_push_type(&v,s,t); break;
            case IR_MAKE_LIST:
                core_require(sequence_type(t)&&(types[t].family!=F_ARRAY||(unsigned)i->a==array_lengths[t]));
                for(int k=0;k<i->a;++k) s=core_pop_type(s,types[t].first);
                s=core_push_type(&v,s,t); break;
            case IR_MAKE_RECORD: case IR_MAKE_COPY: {
                core_require(types[t].family==F_RECORD);
                CoreRecord *r=&core_records[t];
                for(int k=i->b;k--;) s=core_pop_type(s,r->fields[i->arg_slots[k]]);
                if(i->op==IR_MAKE_COPY) s=core_pop_type(s,t);
                s=core_push_type(&v,s,t); break;
            }
            case IR_MAKE_VARIANT: {
                Type payload=payload_type(t,(Variant)i->a);
                if(payload) s=core_pop_type(s,payload);
                s=core_push_type(&v,s,t); break;
            }
            case IR_RECORD: case IR_COPY:
                core_require(types[t].family==F_RECORD);
                if(i->op==IR_COPY) s=core_pop_type(s,t);
                s=core_push_type(&v,s,t); break;
            case IR_PUT:
                s=core_pop_type(s,t); core_require(s&&s->type==i->b&&i->a>=0);
                if(types[i->b].family==F_RECORD)
                    core_require(i->a<core_records[i->b].count && t==core_records[i->b].fields[i->a]);
                else core_require(types[i->b].family==F_LIST&&types[i->b].first==t);
                break;
            case IR_FIELD:
                s=core_pop_type(s,i->a); core_require(types[i->a].family==F_RECORD&&i->b>=0&&
                    i->b<core_records[i->a].count&&core_records[i->a].fields[i->b]==t);
                s=core_push_type(&v,s,t); break;
            case IR_ITER_INIT: case IR_ITER_NEXT:
                core_require(i->a>=0&&i->a<f->iterators&&(t==TY_INTEGER||sequence_type(t)));
                if(i->op==IR_ITER_INIT) s=core_pop_type(s,t);
                else {
                    core_require(t==TY_INTEGER?i->b==-1:i->b>=0&&i->b<f->slots&&f->locals[i->b]==types[t].first);
                    core_edge(&v,i->c,s);
                }
                break;
            /* The source checker can prove a constant loop executes at least
               once. Conservatively the CFG still has a syntactic exit. */
            case IR_END: core_require(s==NULL); continue;
        }
        core_edge(&v,pc+1,s);
    }
    if(depths) for(int pc=0;pc<f->count;pc++)
        depths[pc]=!v.seen[pc]?-1:v.entry[pc]?v.entry[pc]->depth:0;
#ifdef OMNIS_GENERATOR_EXPORT
    release_since(base,base_bytes);
#else
    if(keep) *keep=v.entry; else release_since(base,base_bytes);
#endif
}
#ifndef OMNIS_GENERATOR_EXPORT
static void verify_depths(CoreFunction *f,int *depths) { verify_entries(f,depths,NULL); }
#endif
#include "frame_plan.inc"
static void verify_core(CoreFunction *f) { verify_depths(f,NULL); plan_frame(f); }
typedef struct { Value collection; unsigned index,count; } CoreIterator;
typedef struct {
    Value *values; int capacity; CoreIterator *loops; int loop_capacity;
    int active,live,iterators,fn,pc,sp;
} CoreFrame;
typedef struct CoreMachine CoreMachine;
typedef struct Channel Channel;
struct Channel {
    Value item; /* First field: the GC traces exactly the buffered value. */
    CoreMachine *owner[2];
    Channel *next[2];
    Channel **previous[2];
    unsigned bound[2],serial;
    int direct,permit,end; Type element;
};
struct CoreMachine {
    CoreFrame first,*deeper;
    int depth,frame_limit; Value result;
    Value *ticket,*reason_cell,*waiting;
    Type wait_type;
    unsigned long ticks;
    unsigned fuel, cancel_requested,serial;
    CoreMachine *next,*owner,*cleanups;
    TaskIssueLink *issue_link;
    unsigned is_scope,children,unobserved,stop_reason,file_slot;
    int closing;
    Channel *channels[2],*channel_wait;
    int channel_sending;
    int chunk_wait;
};
enum { CHUNK_RUNNING,CHUNK_PARKED,CHUNK_RETRY };
static CoreMachine main_machine,*core_machines;
static CoreFrame main_deeper[MAX_DEPTH-1];
static CoreFrame *core_frame(CoreMachine *m,int depth) {
    if(depth==1) return &m->first;
    core_require(m->deeper!=NULL&&depth>1&&depth<=m->frame_limit);
    return &m->deeper[depth-2];
}
#include "value_watch.inc"
#include "operand_trace.inc"
/* Only invoked with all PCs and live operand-stack prefixes published.
   Drop local/iterator references after their last possible use. Suspended
   call arguments and the current operation's operands remain stack roots. */
static void trim_frame(CoreFrame *frame,const CoreFunction *f,const uint32_t *mask) {
    for(int k=0;k<frame_width(f);++k)
        if(!frame_keep(f,mask,k)) frame->values[k]=(Value){0};
    for(int k=f->slots;k<f->slots+f->iterators;++k)
        if(!(mask[k/32]&(UINT32_C(1)<<(k%32)))) frame->loops[k-f->slots]=(CoreIterator){0};
}
static void trim_chunk_machine(CoreMachine *m) {
    for(int d=1;d<=m->depth;++d) {
        CoreFrame *frame=core_frame(m,d);
        if(m->closing||m->cancel_requested) { frame->active=0; continue; }
        CoreFunction *f=&core_functions[frame->fn];
        int count=f->slots+f->iterators;
        if(!frame->active||!f->needed_slots) continue;
        const uint32_t *needed=f->needed_slots+(size_t)frame->pc*((count+31)/32);
        trim_frame(frame,f,needed);
    }
}
static void collect_chunk_space(void) {
    for(CoreMachine *m=core_machines;m;m=m->next) {
        trim_chunk_machine(m);
        for(CoreMachine *pending=m->cleanups;pending;pending=pending->next) trim_chunk_machine(pending);
    }
    gc_collect();
}
static void gc_machine_roots(CoreMachine *m) {
    gc_mark(m->channel_wait,GC_CHANNEL,1);
    gc_mark(m,GC_RAW,0);
    gc_value(&m->result);
    gc_mark(m->issue_link,GC_ISSUE_LINK,1);
    gc_mark(m->ticket,GC_RECEIPT,1); gc_mark(m->reason_cell,GC_VALUE,1);
    int capacity=m->frame_limit;
    for(int d=1;d<=capacity;++d) {
        CoreFrame *frame=core_frame(m,d);
        if(!frame->active) { *frame=(CoreFrame){0}; continue; }
        gc_mark(frame->values,GC_RAW,0); gc_mark(frame->loops,GC_RAW,0);
        for(int k=0;k<frame->live;++k) gc_value(frame->values+k);
        for(int k=0;k<frame->iterators;++k) gc_value(&frame->loops[k].collection);
    }
}
static void gc_core_roots(void) {
    if(core_machines&&!main_machine.depth) gc_value(&main_machine.result);
    for(CoreMachine *m=core_machines;m;m=m->next) {
        gc_machine_roots(m);
        for(CoreMachine *pending=m->cleanups;pending;pending=pending->next) gc_machine_roots(pending);
    }
}
enum { TASK_SCOPE_LIMIT=16000000 };
static unsigned long obc_dispatches,task_scope_dispatches;
static int core_frame_cells(CoreFunction *f) {
    return frame_width(f)+f->stack_size+1;
}
/* Match the two allocations in core_enter. Inactive frames may still have
   reusable storage until the next collection. Never retain those pointers. */
static size_t core_frame_bytes(CoreFunction *f,const CoreFrame *reuse) {
    int cells=core_frame_cells(f);
    size_t bytes=0;
    if(!reuse || !reuse->values || cells>reuse->capacity)
        bytes=sizeof(Allocation)+(size_t)cells*sizeof(Value);
    if(f->iterators && (!reuse || f->iterators>reuse->loop_capacity))
        bytes+=sizeof(Allocation)+(size_t)f->iterators*sizeof(CoreIterator);
    return bytes;
}
static int core_limited_run(void) {
#ifdef OM_REGION_CELLS
    if(om_region_running || om_blocks_active) return 0;
#endif
    return om_policy && om_policy->split && om_policy->executing;
}
/* A return or task completion can retire a whole stack without allocating
   anything. The growth threshold alone cannot detect that change. Test
   the known cost before consuming operands, while every input is still a
   root. The allocator still enforces the limit. Never retry an instruction. */
static void core_prepare_space(CoreFrame *frame,int live,size_t bytes) {
    if(bytes>available_bytes()) {
        frame->live=live;
        gc_room(bytes);
    }
}
static ListStorage *core_storage(CoreFrame *frame,int live,unsigned size) {
    if(core_limited_run()) core_prepare_space(frame,live,list_storage_bytes(size));
    ListStorage *storage=list_storage(size,size);
    storage->used=size;
    return storage;
}
static void core_enter(CoreMachine *m,int fn,const Value *args,const int *arg_slots) {
    if(m->depth==MAX_DEPTH) om_fail("E_RESOURCE","함수 호출 깊이 한도(64)를 넘었습니다.");
    CoreFunction *f=&core_functions[fn]; CoreFrame *frame=core_frame(m,++m->depth);
    int needed=core_frame_cells(f);
    if(!frame->values||needed>frame->capacity) { frame->values=om_alloc((size_t)needed*sizeof(Value)); frame->capacity=needed; }
    if(f->iterators>frame->loop_capacity) {
        frame->loops=om_alloc((size_t)f->iterators*sizeof(CoreIterator)); frame->loop_capacity=f->iterators;
    }
    Value *locals=frame->values;
    /* The verified permutation initializes every parameter. A caller whose
       next instruction is RETURN may lend its storage, with the argument
       sources above all destination parameters. Clear other cells last. */
    if(f->iterators) memset(frame->loops,0,(size_t)f->iterators*sizeof(*frame->loops));
    frame->active=1; frame->iterators=f->iterators; frame->live=frame_width(f);
    frame->fn=fn; frame->pc=0; frame->sp=0;
    if(f->params && (!args || !arg_slots)) om_fail("E_INTERNAL","함수의 입력 값과 위치가 필요합니다.");
    for(int p=0;p<f->params;++p) locals[arg_slots[p]]=args[p];
    memset(locals+f->params,0,(size_t)(frame_width(f)-f->params)*sizeof(*locals));
}
/* A turn can end between any two verified instructions, including while
   evaluating a named argument or a callee. The live prefix of each frame
   is visible to the collector while other machines run. */
enum { CORE_READY,CORE_DONE,CORE_WAITING,CORE_LIMIT,CORE_CHANNEL_WAIT,CORE_CHUNK_WAIT };
static int channel_execute(CoreMachine *m,CoreInst *i,Value *args,Value *out);
static Value task_start(CoreMachine *actor,CoreInst *i,Value *args);
static Value task_inspect(CoreInst *i,Value handle);
static Value file_error_detail(CoreInst *i,Value error);
static Value file_acquire(CoreMachine *actor,CoreInst *i,Value source);
static Value file_receiver(CoreMachine *actor,Type type);
static Value file_move(CoreMachine *actor,Type type,Value reader,Value receiver);
static int file_trace,file_effect_trace;
static unsigned file_observations,file_cap_events;
static void trace_file_cap(CoreMachine *m,CoreInst *inst,int pc,int input,int receiver,Value result);
static void trace_file_read(CoreMachine *m,CoreInst *inst,int pc,Value reader,Number offset,const Number *limit,Value result);
static Value file_read_at(Type type,Value reader,Number offset,unsigned char *buffer,unsigned capacity,CoreMachine *actor);
static Value file_read_chunk(Type type,Value reader,Number offset,const Number *limit,CoreMachine *actor);
static int task_audit,audit_events,audit_responsibility,audit_require_read,audit_passes;
#ifdef OMNIS_BOOTSTRAP_NATIVE
#define OMNIS_TASK_REVIEW
static int task_review,task_measuring,review_stream;
#endif
#if defined(OMNIS_TASK_REVIEW) || defined(OMNIS_ROW_REVIEW)
/* Only read-only, non-collecting serialization is allowed in this scope.
   A failed observation must abort the check, never stop the observed child.
   Leave the allocation chain and GC threshold intact across the snapshot. */
typedef struct {
    Allocation *base;
    size_t bytes;
    unsigned long ticks;
    jmp_buf *trap;
} ReviewScratch;
static ReviewScratch review_begin(void) {
    ReviewScratch saved={allocations,allocated,steps,task_resource_trap};
    task_resource_trap=NULL;
    steps=0;
    if(om_policy && om_policy->split) {
        core_require(om_charge_run() && allocated>=om_policy->run_base);
        om_policy->suspended_bytes=allocated-om_policy->run_base;
        om_policy->observing=1;
    }
    return saved;
}
static void review_end(ReviewScratch saved) {
    release_since(saved.base,saved.bytes);
    if(om_policy && om_policy->split) {
        om_policy->observing=0;
        om_policy->suspended_bytes=0;
    }
    steps=saved.ticks;
    task_resource_trap=saved.trap;
}
#endif
#ifdef OMNIS_TASK_REVIEW
static unsigned review_events;
static Buffer *review_links;
static void review_count(void) {
    /* Keep the bounded capture contract for ordinary callers. A streaming
       reader drains the same records and checks the final count before use. */
    if(review_events==(review_stream?UINT_MAX:32768u))
        om_fail("E_TASK_REVIEW","작업 비교 기록의 한도를 넘었습니다.");
    ++review_events;
}
static void review_origins(Node **origins,int count);
static void review_type(Buffer *out,Type t);
static void review_link(Value v);
static void review_value(Value v);
static void review_file_data(Value option,int chunk);
static void review_arguments(CoreMachine *m,CoreInst *i,Value *args,int accepted);
static void review_channel(CoreMachine *m,CoreInst *i,Value *args,Value result);
#endif
static void audit_arguments(CoreMachine *actor,CoreInst *inst,int pc,Value *args,unsigned spawn);
static void audit_return(CoreMachine *actor,CoreInst *inst,int pc,Value value);
static void audit_received(CoreMachine *actor,CoreInst *inst,int pc,Value handle);
static void audit_offer(CoreMachine *actor,CoreInst *inst,int pc,Value offer);
static void audit_file(CoreMachine *actor,CoreInst *inst,int pc);
static void audit_cancel(CoreMachine *actor,CoreInst *inst,int pc,Value handle,int accepted);
static int task_cancel(Value handle);
static void task_wait_event(CoreMachine *m,Value handle,CoreInst *inst,int pc);
static const char *wait_outcome(const Value *result);
#include "value_inputs.inc"
#ifndef OMNIS_GENERATOR_EXPORT
static Value om_region_append(Value list,Value item);
#endif
/* Different callees at the same depth can displace each other's buffers.
   Index a few vacant buffers by cell count for this turn. A collision only
   drops a reuse opportunity. Nothing here is a GC root: after collection
   no old pointer is inspected, even if its address has been reused. */
enum { FRAME_SPARES=8 };
typedef struct { Value *values; int cells; size_t cycle; } FrameSpare;
static void fit_inactive_frame(CoreFrame *next,CoreFunction *callee,FrameSpare *spares,int data_grew) {
    core_require(!next->active);
    int needed=core_frame_cells(callee);
    /* A growing call displaces an undersized buffer even when no
       data was allocated. In that case exchange only an existing
       buffer: an empty frame can still take over its caller's cells. */
    if(!data_grew && (!next->values || next->capacity>=needed)) return;
    if(next->capacity!=needed) {
        Value *old=next->values;
        int cells=next->capacity;
        FrameSpare *slot=&spares[needed%FRAME_SPARES];
        if(slot->cycle==gc_stats.cycles && slot->cells==needed) {
            next->values=slot->values; next->capacity=needed;
            slot->cells=0;
        } else if(cells>needed) {
            next->values=NULL; next->capacity=0;
        }
        /* Remove the selected buffer before recording its predecessor.
           core_enter replaces undersized storage and initializes live cells. */
        if(cells) spares[cells%FRAME_SPARES]=(FrameSpare){old,cells,gc_stats.cycles};
    }
    if(data_grew && next->loop_capacity>callee->iterators) {
        next->loops=NULL; next->loop_capacity=0;
    }
}
/* Collection moves bytes from allocated to reclaimed. During a turn
   their sum detects new allocations without counting collection itself. */
static size_t core_allocated_bytes(void) { return allocated+gc_stats.reclaimed; }
static int core_turn(CoreMachine *m,unsigned budget) {
    FrameSpare spares[FRAME_SPARES]={0};
    size_t after_entry=core_allocated_bytes();
    unsigned remaining=budget;
    Value returned;
    /* Scheduled tasks, debug observers and statically reserved regions keep
       their own frames. The synchronous machine never parks between calls. */
    int inspect_frames=task_audit;
#ifdef OMNIS_TASK_REVIEW
    /* A task case may also invoke an ordinary synchronous entry point. */
    if(core_limited_run() && (task_review || task_measuring)) inspect_frames=0;
#endif
    int lend=!budget && m==&main_machine && !operand_trace && !inspect_frames && watch_function<0;
#ifdef OM_REGION_CELLS
    if(om_region_running || om_blocks_active) lend=0;
#endif
resume: ;
    CoreFrame *frame=core_frame(m,m->depth);
    CoreFunction *f=&core_functions[frame->fn];
    int width=frame_width(f);
    Value *locals=frame->values,*stack=locals+width;
    int pc=frame->pc,sp=frame->sp;
    for(;;) {
        /* At a join the verifier permits reads only of definitely initialized
           slots. Release old roots from paths/iterations that have ended. */
        if(f->init_blocks && f->init_blocks[pc]>=0) {
            int total=f->slots+f->iterators;
            const uint32_t *mask=f->init_masks+(size_t)f->init_blocks[pc]*((total+31)/32);
            trim_frame(frame,f,mask);
        }
        if(budget&&remaining--==0) {
            frame->pc=pc; frame->sp=sp; frame->live=width+sp;
            return 0;
        }
        if(budget&&++task_scope_dispatches>TASK_SCOPE_LIMIT) {
            task_resource_trap=NULL;
            om_fail("E_RESOURCE","전체 작업 구역의 명령 예산을 넘었습니다.");
        }
        if(m->ticket) {
            if(!m->fuel) return CORE_LIMIT;
            --m->fuel;
        }
        if(gc_due()) { frame->live=width+sp; gc_collect(); }
        int origin_pc=pc,old_sp=sp;
        CoreInst *i=&f->code[pc++]; Type t=i->type;
#ifndef OMNIS_GENERATOR_EXPORT
        if(om_visits && om_visits->sample) om_visit_record(frame->fn,i);
#endif
        location(i->source); current_line=i->line;
        if(loaded_obc && ++obc_dispatches>16000000ul) om_fail("E_RESOURCE","바이트코드 명령 실행 한도를 넘었습니다.");
        switch(i->op) {
            case IR_TICK: om_tick(); break;
            case IR_CONST: stack[sp++]=*i->literal; break;
            case IR_LOAD:
                if(loaded_obc) core_require(locals[frame_cell(f,i->a)].type!=TY_NONE);
                if(frame->fn==watch_function&&i->a==watch_slot) watch_access(m,i,pc-1,"read");
                stack[sp]=locals[frame_cell(f,i->a)]; stack[sp++].type=t; break;
            case IR_STORE:
                locals[frame_cell(f,i->a)]=stack[--sp];
                if(frame->fn==watch_function&&i->a==watch_slot) watch_access(m,i,pc-1,"write");
                break;
            case IR_DROP: --sp; break;
            case IR_TEXT_TAKE: case IR_TEXT_REPLACE:
                stack[sp-3]=text_ternary_value(text_instruction(i->op),t,stack[sp-3],stack[sp-2],stack[sp-1]);
                sp-=2; break;
            case IR_UNARY: stack[sp-1]=unary_value((ExprKind)i->b,i->primitive,t,stack[sp-1]); break;
            case IR_ARRAY_OP: {
                int base=sp-(i->b==ARR_AT?2:1);
                Value a=stack[base];
                unsigned pos=i->b==ARR_AT?array_offset(a,stack[base+1]):(unsigned)i->c;
                Value value=array_value((ArrayOp)i->b,t,a,pos);
                if(member_trace) {
                    unsigned length=a.length;
                    int slot=-1;
                    if(i->b==ARR_FROM) slot=(int)array_lengths[types[t].first];
                    else if((i->b==ARR_AT||i->b==ARR_GET)&&pos<length) slot=(int)pos;
                    member_op(m,i,origin_pc,array_trace_words[i->b],base,base,sp-base,i->b==ARR_FROM?0:-1,length,slot,NULL,0);
                }
                stack[base]=value; sp=base+1; break;
            }
            case IR_LIST_REPLACE: {
                int base=sp-3;
                unsigned length=stack[base].length,position=list_position(stack[base],stack[base+1]);
                frame->live=width+sp;
                stack[base]=replace_list(t,stack[base],position,stack[base+2]);
                sp=base+1;
                if(member_trace) {
                    int slot=position?(int)position-1:-1;
                    if(position) member_op(m,i,origin_pc,"replacement-value",base+2,base+1,2,0,length,slot,NULL,0);
                    member_op(m,i,origin_pc,"replace",base,base,3,0,length,slot,NULL,0);
                }
                break;
            }
            case IR_BINARY: {
                Value right=stack[--sp];
                unsigned length=member_trace&&i->c==EX_AT?stack[sp-1].length:0;
                if(i->c==EX_APPEND) frame->live=width+sp;
                if(loaded_obc&&t==TY_INTEGER&&equal(i->primitive,"^")) core_require(right.number.sign>=0);
#ifdef OMNIS_GENERATOR_EXPORT
                stack[sp-1]=binary_value((ExprKind)i->c,i->primitive,t,stack[sp-1],right);
#else
                if(om_region_running && i->c==EX_APPEND) stack[sp-1]=om_region_append(stack[sp-1],right);
                else stack[sp-1]=binary_value((ExprKind)i->c,i->primitive,t,stack[sp-1],right);
#endif
                if(member_trace&&i->c==EX_AT) {
                    unsigned pos=0;
                    if(stack[sp-1].tag==V_SOME) core_require(num_bounded_unsigned(right.number,length,&pos)&&pos>0);
                    member_op(m,i,origin_pc,"at",sp-1,sp-1,2,0,length,pos?(int)(pos-1):-1,NULL,0);
                }
                break;
            }
            case IR_SHORT:
                if(stack[sp-1].boolean==i->a) { stack[sp-1].type=t; pc=i->b; } break;
            case IR_CLEANUP: case IR_SCOPE: case IR_START: {
                int base=sp-i->b-i->c;
                frame->live=width+sp;
                Value offer=task_start(m,i,stack+base);
                if(task_audit) audit_offer(m,i,origin_pc,offer);
#ifdef OMNIS_TASK_REVIEW
                if(task_review) review_arguments(m,i,stack+base,offer.tag==V_OK);
#endif
                if(audit_passes&&offer.tag==V_OK) audit_arguments(m,i,origin_pc,stack+base,1);
                sp=base; stack[sp++]=offer; break;
            }
            case IR_CHANNEL: {
                int args=i->c<=CH_DIRECT?0:i->c==CH_SEND?2:1;
                /* Admission may collect dead reservations before refusing. */
                if(i->c<=CH_DIRECT) frame->live=width+sp;
                Value channel_result;
                if(!channel_execute(m,i,stack+sp-args,&channel_result)) {
                    frame->pc=pc-1; frame->sp=sp; frame->live=width+sp;
                    return CORE_CHANNEL_WAIT;
                }
#ifdef OMNIS_TASK_REVIEW
                if(task_review) review_channel(m,i,stack+sp-args,channel_result);
#endif
                sp-=args; stack[sp++]=channel_result; break;
            }
            case IR_FILE_RECEIVE: {
                Value value=file_receiver(m,t);
                if(file_effect_trace) trace_file_cap(m,i,pc-1,0,0,value);
                stack[sp++]=value; break;
            }
            case IR_FILE_MOVE: {
                Value receiver=stack[--sp];
                int reader=stack[sp-1].boolean;
                stack[sp-1]=file_move(m,t,stack[sp-1],receiver);
                if(file_effect_trace) trace_file_cap(m,i,pc-1,reader,receiver.boolean,stack[sp-1]);
                break;
            }
            case IR_FILE_CODE: case IR_FILE_OS_CODE: stack[sp-1]=file_error_detail(i,stack[sp-1]); break;
            case IR_FILE_OPEN: {
                int grant=stack[sp-1].boolean;
                stack[sp-1]=file_acquire(m,i,stack[sp-1]);
                if(task_audit && stack[sp-1].tag==V_OK) audit_file(m,i,origin_pc);
                if(file_effect_trace) trace_file_cap(m,i,pc-1,grant,0,stack[sp-1]);
                break;
            }
            case IR_CHUNK_LENGTH: {
                unsigned length=stack[sp-1].length;
                stack[sp-1]=(Value){.type=t,.number={.word=1,.sign=length!=0,.n=length,.d=1}}; break;
            }
            case IR_CHUNK_AT: {
                Number index=stack[--sp].number; Value chunk=stack[sp-1];
                uint64_t pos;
                Value item={.type=t,.tag=V_NONE};
                if(num_nonnegative_i64(index,&pos)&&pos<chunk.length) {
                    unsigned byte=(unsigned char)chunk.text[pos];
                    item=(Value){.type=t,.tag=V_SOME,.inline_type=TY_INTEGER,.number={.word=1,.sign=byte!=0,.n=byte,.d=1}};
                }
                stack[sp-1]=item; break;
            }
            case IR_FILE_BYTE: case IR_FILE_CHUNK: case IR_FILE_CHUNK_MAX: {
                int base=sp-file_input_count(i->op);
                const Number *limit=i->op==IR_FILE_CHUNK_MAX?&stack[base+2].number:NULL;
                Number offset=stack[base+1].number;
                unsigned char byte; Value value;
                if(i->op!=IR_FILE_BYTE) {
                    /* A parked read must retain the bound as well as the offset. */
                    frame->pc=pc-1; frame->sp=sp; frame->live=width+sp;
                    value=file_read_chunk(t,stack[base],offset,limit,m);
                } else value=file_read_at(t,stack[base],offset,&byte,1,NULL);
                if(operand_trace) printf("{\"event\":\"offset\",\"place\":[%u,%d,%d]}\n",m->serial,m->depth,base+1);
                if(operand_trace||file_trace||(watch_offsets&&frame->fn==watch_function&&watch_offsets[pc-1])) {
#ifdef OMNIS_TASK_REVIEW
                    ReviewScratch scratch={0};
                    if(task_review) scratch=review_begin();
#endif
                    trace_file_read(m,i,pc-1,stack[base],offset,limit,value);
#ifdef OMNIS_TASK_REVIEW
                    if(task_review) review_end(scratch);
#endif
                }
                if(i->op!=IR_FILE_BYTE) {
                    if(!value.type) return CORE_CHUNK_WAIT;
                    m->chunk_wait=CHUNK_RUNNING;
                }
                sp=base+1; stack[base]=value; break;
            }
            case IR_WAIT: {
                Value handle=stack[sp-1];
                core_require(handle.payload!=NULL); task_wait_event(m,handle,i,pc-1);
                if(!handle.payload->type) {
                    m->waiting=handle.payload;
                    frame->pc=pc-1; frame->sp=sp; frame->live=width+sp;
                    return CORE_WAITING;
                }
                if(operand_trace)
                    operand_define(i,pc-1,"wait",operand_place(m,sp-1),
                                   (OperandPlace){((TaskReceipt *)handle.payload)->serial,0,0},1,wait_outcome(handle.payload));
                if(audit_passes) audit_received(m,i,origin_pc,handle);
                stack[sp-1]=*handle.payload; break;
            }
            case IR_CANCEL: {
                int accepted=task_cancel(stack[sp-1]);
                if(task_audit) audit_cancel(m,i,origin_pc,stack[sp-1],accepted);
                stack[sp-1]=(Value){.type=TY_BOOLEAN,.boolean=accepted}; break;
            }
            case IR_CHILD_FAILED: stack[sp-1]=(Value){.type=TY_BOOLEAN,.boolean=stack[sp-1].boolean==STOP_CHILD}; break;
            case IR_CANCELLED: stack[sp-1]=(Value){.type=TY_BOOLEAN,.boolean=stack[sp-1].boolean==STOP_CANCELLED}; break;
            case IR_ISSUES: case IR_IS_CLEANUP: case IR_REASON: case IR_ISSUE_ID:
                stack[sp-1]=task_inspect(i,stack[sp-1]); break;
            case IR_CALL: {
                CoreFrame *next=m->depth<m->frame_limit?core_frame(m,m->depth+1):NULL;
                CoreFunction *callee=&core_functions[i->a];
                if(next && core_limited_run() && gc_stats.cycles)
                    fit_inactive_frame(next,callee,spares,core_allocated_bytes()!=after_entry);
                int forward=lend && next && !next->values && sp==i->b && width>=i->b && !f->iterators &&
                            pc<f->count && f->code[pc].op==IR_RETURN;
                int fits=forward && frame->capacity>=core_frame_cells(callee);
                /* The arguments are still roots, including temporaries
                   produced by the previous instruction. After popping them
                   neither core_enter nor om_alloc can safely collect. */
                if(core_limited_run() && next) {
                    CoreFrame room=*next;
                    if(fits) { room.values=frame->values; room.capacity=frame->capacity; }
                    core_prepare_space(frame,width+sp,core_frame_bytes(callee,&room));
                }
                if(fits) { next->values=frame->values; next->capacity=frame->capacity; }
                sp-=i->b; frame->live=width+sp; frame->pc=pc; frame->sp=sp;
                core_enter(m,i->a,stack+sp,i->arg_slots);
                after_entry=core_allocated_bytes();
                /* The child now owns the only live copy. If it needed a
                   larger allocation, the old cells are also collectible. */
                if(forward) { frame->values=NULL; frame->capacity=frame->live=0; }
                if(audit_passes) audit_arguments(m,i,origin_pc,stack+sp,0);
                if(operand_trace) operand_arguments(m,m->depth-1,m,i,sp);
                if(i->a==watch_function) watch_enter(m,i->source,pc-1,m->serial,m->depth-1);
                goto resume;
            }
            case IR_RETURN:
                if(operand_trace) operand_return(m,i,pc-1,sp-1);
                returned=stack[--sp]; returned.type=t;
                if(audit_passes) audit_return(m,i,origin_pc,returned);
                goto finish_frame;
            case IR_JUMP: pc=i->a; break;
            case IR_BRANCH: {
                int truth=stack[--sp].boolean; pc=truth==LOGIC_UNKNOWN?i->c:truth?i->b:i->a; break;
            }
            case IR_TAG_BRANCH: {
                Value v=stack[sp-1]; pc=variants[v.tag].side?i->b:i->a;
                stack[sp-1]=v.tag==V_NONE?(Value){0}:unwrap(v); break;
            }
            case IR_PROPAGATE: {
                Value v=stack[sp-1];
                if(v.tag==V_ERR) {
                    if(operand_trace) operand_return(m,i,origin_pc,sp-1);
                    returned=v; returned.type=f->result;
                    if(audit_passes) audit_return(m,i,origin_pc,returned);
                    goto finish_frame;
                }
                core_require(v.tag==V_OK); stack[sp-1]=unwrap(v); break;
            }
            case IR_VARIANT: case IR_MAKE_VARIANT: {
                Type payload=payload_type(t,(Variant)i->a);
                if(variant_cell(payload)&&core_limited_run())
                    core_prepare_space(frame,width+sp,sizeof(Allocation)+sizeof(Value));
                Value v=begin_variant(t,(Variant)i->a,payload);
                if(payload&&i->op==IR_MAKE_VARIANT) v=fill_variant(v,payload,stack[--sp]);
                stack[sp++]=v; break;
            }
            case IR_MAKE_LIST: case IR_MAKE_RECORD: case IR_MAKE_COPY: {
                if(om_inputs_active && i->op==IR_MAKE_RECORD && i->b>0 && sp>=i->b &&
                   om_input_pack(f,pc,i,&stack[sp-i->b])) {
                    sp-=i->b-1;
                    break;
                }
                int list=i->op==IR_MAKE_LIST, count=list?i->a:i->b;
                unsigned size=(unsigned)(list?count:core_records[t].count);
                Value v={.type=t,.length=size};
                if(size) v.storage=core_storage(frame,width+sp,size);
                sp-=count;
                if(size) {
                    if(i->op==IR_MAKE_COPY) memcpy(v.storage->items,stack[sp-1].storage->items,size*sizeof(Value));
                    else if(!list) for(unsigned k=0;k<size;++k) {
                        Type field=core_records[t].fields[k];
                        if(types[field].family==F_OPTION) v.storage->items[k]=(Value){.type=field,.tag=V_NONE};
                    }
                    for(int k=0;k<count;++k) {
                        int slot=list?k:i->arg_slots[k];
                        v.storage->items[slot]=stack[sp+k];
                        v.storage->items[slot].type=list?types[t].first:core_records[t].fields[slot];
                    }
                }
                if(i->op==IR_MAKE_COPY) --sp;
                stack[sp++]=v; break;
            }
            case IR_PAYLOAD: {
                Value item=stack[--sp];
                stack[sp-1]=fill_variant(stack[sp-1],t,item); break;
            }
            case IR_LIST: case IR_RECORD: case IR_COPY: {
                unsigned size=(unsigned)(i->op==IR_LIST?i->a:core_records[t].count);
                Value v={.type=t,.length=size};
                if(size) v.storage=core_storage(frame,width+sp,size);
                Value base={0};
                if(i->op==IR_COPY) base=stack[--sp];
                if(size) {
                    if(i->op==IR_COPY) memcpy(v.storage->items,base.storage->items,size*sizeof(Value));
                    if(i->op==IR_RECORD) for(unsigned p=0;p<size;++p) {
                        Type field=core_records[t].fields[p];
                        if(types[field].family==F_OPTION) v.storage->items[p]=(Value){.type=field,.tag=V_NONE};
                    }
                }
                stack[sp++]=v; break;
            }
            case IR_PUT: {
                Value item=stack[--sp]; item.type=t; core_require((unsigned)i->a<stack[sp-1].length);
                stack[sp-1].storage->items[i->a]=item; break;
            }
            case IR_FIELD: stack[sp-1]=om_input_field(stack[sp-1],i); break;
            case IR_ITER_INIT: {
                CoreIterator *it=&frame->loops[i->a]; Value header=stack[--sp];
                it->collection=header; it->index=0;
                if(t!=TY_INTEGER) it->count=header.length;
                else {
                    if(header.number.sign<0) om_fail("E_DOMAIN","반복 횟수는 0 이상이어야 합니다.");
                    if(!num_bounded_unsigned(header.number,UINT_MAX,&it->count)) it->count=UINT_MAX;
                }
                break;
            }
            case IR_ITER_NEXT: {
                CoreIterator *it=&frame->loops[i->a];
                if(loaded_obc) core_require(it->collection.type==t);
                if(it->index==it->count) { it->collection=(Value){.type=t}; pc=i->c; }
                else {
                    if(i->b>=0) {
                        locals[frame_cell(f,i->b)]=list_item(it->collection,it->index);
                        ROW_TOUCH(locals[frame_cell(f,i->b)],'E');
                        if(member_trace) member_op(m,i,origin_pc,"element",-1-i->b,iterator_trace_slot(m,i->a),1,types[t].family==F_ARRAY?-1:0,it->count,(int)it->index,NULL,0);
                        else if(operand_trace) operand_define(i,origin_pc,"boundary",operand_place(m,-1-i->b),operand_place(m,0),0,"iter.next");
                        if(frame->fn==watch_function&&i->b==watch_slot) watch_access(m,i,pc-1,"element");
                    }
                    ++it->index;
                }
                break;
            }
            case IR_END: om_fail(loaded_obc?"E_OBC":"E_INTERNAL","반환 경로 검사에 실패했습니다.");
        }
        if(operand_trace) operand_step(m,i,origin_pc,old_sp,sp,stack);
    }
finish_frame:
    if(frame->fn==watch_function)
        printf("{\"event\":\"leave\",\"actor\":%u,\"depth\":%d}\n",m->serial,m->depth);
    frame->active=0;
    if(--m->depth==0) { m->result=returned; return 1; }
    CoreFrame *child=frame;
    frame=core_frame(m,m->depth);
    int dest=frame_width(&core_functions[frame->fn])+frame->sp++;
    if(!frame->values) {
        /* Keep the logical caller, including its return site, depth and
           instruction charge. No retired local can become a GC root. */
        core_require(lend && child->capacity>dest && core_functions[frame->fn].code[frame->pc].op==IR_RETURN);
        frame->values=child->values; frame->capacity=child->capacity;
        child->values=NULL; child->capacity=0;
        memset(frame->values,0,(size_t)dest*sizeof(*frame->values));
    }
    frame->values[dest]=returned; frame->live=dest+1;
    goto resume;
}
/* Tasks reserve all their frame descriptors up front, but only synchronous
   calls can increase their depth. The verified graph belongs to this program.
   Never follow an unchecked, unreachable target or recurse past MAX_DEPTH. */
#define OMNIS_TASK_FRAMES
_Static_assert(MAX_DEPTH<128,"task frame count");
static unsigned task_frame_bound(int fn,unsigned remaining) {
    CoreFunction *f=&core_functions[fn];
    if(!remaining) return 0; /* Unknown, do not cache a truncated subtree. */
    if(!f->calls_function) return 1;
    if(f->task_frames) return f->task_frames;
    f->task_frames=MAX_DEPTH; /* A back edge needs the full allowance. */
    unsigned need=1;
    for(int pc=0;pc<f->count;++pc) {
        CoreInst *i=&f->code[pc];
        if(i->op!=IR_CALL) continue;
        if(i->a<0||i->a>=function_count||!core_functions[i->a].source) return MAX_DEPTH;
        unsigned below=task_frame_bound(i->a,remaining-1);
        if(!below) { f->task_frames=0; return 0; }
        if(below>=MAX_DEPTH-1) return MAX_DEPTH;
        if(below+1>need) need=below+1;
    }
    f->task_frames=need;
    return need;
}
static unsigned task_frame_count(int fn) {
    unsigned count=task_frame_bound(fn,MAX_DEPTH);
    if(count) return count;
    core_functions[fn].task_frames=MAX_DEPTH;
    return MAX_DEPTH;
}
#include "seed/tasks.inc"
#ifndef OMNIS_GENERATOR_EXPORT
#include "region_frames.inc"
#endif
static Value run_core_args(int fn,const Value *args,const int *slots) {
    memset(main_deeper,0,sizeof(main_deeper));
    main_machine=(CoreMachine){.deeper=main_deeper,.frame_limit=MAX_DEPTH}; core_machines=&main_machine;
#ifndef OMNIS_GENERATOR_EXPORT
    if(om_region_reserved) om_region_enter(args,core_functions[fn].params);
#endif
    core_enter(&main_machine,fn,args,slots);
    if(operand_trace&&slots) {
        CoreInst entry={.source=functions[fn].node};
        for(int p=0;p<core_functions[fn].params;++p)
            operand_define(&entry,-1,"boundary",operand_place(&main_machine,-1-slots[p]),operand_place(&main_machine,0),0,"entry.input");
    }
    if(fn==watch_function) watch_enter(&main_machine,functions[fn].node,-1,0,0);
    if(task_program()) task_schedule(); else (void)core_turn(&main_machine,0);
#ifndef OMNIS_GENERATOR_EXPORT
    if(om_region_reserved) om_region_leave();
#endif
    Value result=main_machine.result;
    core_machines=NULL;
    return result;
}
