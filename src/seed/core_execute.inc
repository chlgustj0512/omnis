#ifdef OMNIS_VISIT_HOST
#include "visits.inc"
#endif
/* All task, iteration and result consumers use the same logical read.
   Only the uncompressed seed addresses a value slot directly. */
#ifndef OMNIS_PACKED_LISTS
static Value list_item(Value list,unsigned index) {
    return list.storage->items[index];
}
#endif

#include "../ir/verify.inc"
static void verify_core(CoreFunction *f) { verify_depths(f,NULL); }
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
    int depth; Value result;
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
    core_require(m->deeper!=NULL);
    return &m->deeper[depth-2];
}
#include "value_watch.inc"
#include "operand_trace.inc"
/* Only invoked with all PCs and live operand-stack prefixes published.
   Drop local/iterator references after their last possible use. Suspended
   call arguments and the current operation's operands remain stack roots. */
static void trim_chunk_machine(CoreMachine *m) {
    for(int d=1;d<=m->depth;++d) {
        CoreFrame *frame=core_frame(m,d);
        if(m->closing||m->cancel_requested) { frame->active=0; continue; }
        CoreFunction *f=&core_functions[frame->fn];
        int count=f->slots+f->iterators;
        if(!frame->active||!f->needed_slots) continue;
        const uint32_t *needed=f->needed_slots+(size_t)frame->pc*((count+31)/32);
        for(int k=0;k<count;++k) if(!(needed[k/32]&(UINT32_C(1)<<(k%32)))) {
            if(k<f->slots) frame->values[k]=(Value){0};
            else frame->loops[k-f->slots]=(CoreIterator){0};
        }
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
    int capacity=m->deeper?MAX_DEPTH:1;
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
static unsigned long obc_dispatches,task_scope_dispatches;
static void core_enter(CoreMachine *m,int fn,const Value *args,const int *arg_slots) {
    if(m->depth==MAX_DEPTH) om_fail("E_RESOURCE","함수 호출 깊이 한도(64)를 넘었습니다.");
    CoreFunction *f=&core_functions[fn]; CoreFrame *frame=core_frame(m,++m->depth);
    int needed=f->slots+f->stack_size+1;
    if(!frame->values||needed>frame->capacity) { frame->values=om_alloc((size_t)needed*sizeof(Value)); frame->capacity=needed; }
    if(f->iterators>frame->loop_capacity) {
        frame->loops=om_alloc((size_t)f->iterators*sizeof(CoreIterator)); frame->loop_capacity=f->iterators;
    }
    Value *locals=frame->values;
    /* Never expose a previous invocation's dead slots to the collector. */
    memset(locals,0,(size_t)f->slots*sizeof(*locals));
    if(f->iterators) memset(frame->loops,0,(size_t)f->iterators*sizeof(*frame->loops));
    frame->active=1; frame->iterators=f->iterators; frame->live=f->slots;
    frame->fn=fn; frame->pc=0; frame->sp=0;
    if(f->params && (!args || !arg_slots)) om_fail("E_INTERNAL","함수의 입력 값과 위치가 필요합니다.");
    for(int p=0;p<f->params;++p) locals[arg_slots[p]]=args[p];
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
static void audit_arguments(CoreMachine *actor,CoreInst *inst,int pc,Value *args,unsigned spawn);
static void audit_return(CoreMachine *actor,CoreInst *inst,int pc,Value value);
static void audit_received(CoreMachine *actor,CoreInst *inst,int pc,Value handle);
static void audit_offer(CoreMachine *actor,CoreInst *inst,int pc,Value offer);
static void audit_file(CoreMachine *actor,CoreInst *inst,int pc);
static void audit_cancel(CoreMachine *actor,CoreInst *inst,int pc,Value handle,int accepted);
static int task_cancel(Value handle);
static void task_wait_event(CoreMachine *m,Value handle,CoreInst *inst,int pc);
static const char *wait_outcome(const Value *result);
static int core_turn(CoreMachine *m,unsigned budget) {
    unsigned remaining=budget;
    Value returned;
resume: ;
    CoreFrame *frame=core_frame(m,m->depth);
    CoreFunction *f=&core_functions[frame->fn];
    Value *locals=frame->values,*stack=locals+f->slots;
    int pc=frame->pc,sp=frame->sp;
    for(;;) {
        /* At a join the verifier permits reads only of definitely initialized
           slots. Release old roots from paths/iterations that have ended. */
        if(f->init_blocks && f->init_blocks[pc]>=0) {
            int total=f->slots+f->iterators;
            const uint32_t *mask=f->init_masks+(size_t)f->init_blocks[pc]*((total+31)/32);
            for(int k=0;k<total;++k) if(!(mask[k/32]&(UINT32_C(1)<<(k%32)))) {
                if(k<f->slots) locals[k]=(Value){0};
                else frame->loops[k-f->slots]=(CoreIterator){0};
            }
        }
        if(budget&&remaining--==0) {
            frame->pc=pc; frame->sp=sp; frame->live=f->slots+sp;
            return 0;
        }
        if(budget&&++task_scope_dispatches>16000000ul) {
            task_resource_trap=NULL;
            om_fail("E_RESOURCE","전체 작업 구역의 명령 예산을 넘었습니다.");
        }
        if(m->ticket) {
            if(!m->fuel) return CORE_LIMIT;
            --m->fuel;
        }
        if(gc_due()) { frame->live=f->slots+sp; gc_collect(); }
        int origin_pc=pc,old_sp=sp;
        CoreInst *i=&f->code[pc++]; Type t=i->type;
#ifdef OMNIS_VISIT_HOST
        if(om_visits && om_visits->sample) om_visit_record(frame->fn,i);
#endif
        location(i->source); current_line=i->line;
        if(loaded_obc && ++obc_dispatches>16000000ul) om_fail("E_RESOURCE","바이트코드 명령 실행 한도를 넘었습니다.");
        switch(i->op) {
            case IR_TICK: om_tick(); break;
            case IR_CONST: stack[sp++]=*i->literal; break;
            case IR_LOAD:
                if(loaded_obc) core_require(locals[i->a].type!=TY_NONE);
                if(frame->fn==watch_function&&i->a==watch_slot) watch_access(m,i,pc-1,"read");
                stack[sp]=locals[i->a]; stack[sp++].type=t; break;
            case IR_STORE:
                locals[i->a]=stack[--sp];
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
                frame->live=f->slots+sp;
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
                if(i->c==EX_APPEND) frame->live=f->slots+sp;
                if(loaded_obc&&t==TY_INTEGER&&equal(i->primitive,"^")) core_require(right.number.sign>=0);
                stack[sp-1]=binary_value((ExprKind)i->c,i->primitive,t,stack[sp-1],right);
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
                frame->live=f->slots+sp;
                Value offer=task_start(m,i,stack+base);
                if(task_audit) audit_offer(m,i,origin_pc,offer);
                if(audit_passes&&offer.tag==V_OK) audit_arguments(m,i,origin_pc,stack+base,1);
                sp=base; stack[sp++]=offer; break;
            }
            case IR_CHANNEL: {
                int args=i->c<=CH_DIRECT?0:i->c==CH_SEND?2:1;
                /* Admission may collect dead reservations before refusing. */
                if(i->c<=CH_DIRECT) frame->live=f->slots+sp;
                Value channel_result;
                if(!channel_execute(m,i,stack+sp-args,&channel_result)) {
                    frame->pc=pc-1; frame->sp=sp; frame->live=f->slots+sp;
                    return CORE_CHANNEL_WAIT;
                }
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
                    frame->pc=pc-1; frame->sp=sp; frame->live=f->slots+sp;
                    value=file_read_chunk(t,stack[base],offset,limit,m);
                } else value=file_read_at(t,stack[base],offset,&byte,1,NULL);
                if(operand_trace) printf("{\"event\":\"offset\",\"place\":[%u,%d,%d]}\n",m->serial,m->depth,base+1);
                if(operand_trace||file_trace||(watch_offsets&&frame->fn==watch_function&&watch_offsets[pc-1]))
                    trace_file_read(m,i,pc-1,stack[base],offset,limit,value);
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
                    frame->pc=pc-1; frame->sp=sp; frame->live=f->slots+sp;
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
                sp-=i->b; frame->live=f->slots+sp; frame->pc=pc; frame->sp=sp;
                core_enter(m,i->a,stack+sp,i->arg_slots);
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
            case IR_VARIANT: {
                Value v={.type=t,.tag=(Variant)i->a};
                if(payload_type(t,v.tag)) v.payload=om_alloc(sizeof(Value));
                stack[sp++]=v; break;
            }
            case IR_MAKE_VARIANT: {
                Value v={.type=t,.tag=(Variant)i->a}; Type payload=payload_type(t,v.tag);
                if(payload) { v.payload=om_alloc(sizeof(Value)); *v.payload=stack[--sp]; v.payload->type=payload; }
                stack[sp++]=v; break;
            }
            case IR_MAKE_LIST: case IR_MAKE_RECORD: case IR_MAKE_COPY: {
                int list=i->op==IR_MAKE_LIST, count=list?i->a:i->b;
                unsigned size=(unsigned)(list?count:core_records[t].count);
                Value v={.type=t,.length=size}; sp-=count;
                if(size) {
                    v.storage=list_storage(size,size); v.storage->used=size;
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
                Value item=stack[--sp]; item.type=t; *stack[sp-1].payload=item; break;
            }
            case IR_LIST: case IR_RECORD: case IR_COPY: {
                unsigned size=(unsigned)(i->op==IR_LIST?i->a:core_records[t].count);
                Value v={.type=t,.length=size}; Value base={0};
                if(i->op==IR_COPY) base=stack[--sp];
                if(size) {
                    v.storage=list_storage(size,size); v.storage->used=size;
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
            case IR_FIELD: stack[sp-1]=stack[sp-1].storage->items[i->b]; break;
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
                        locals[i->b]=list_item(it->collection,it->index);
                        if(member_trace) member_op(m,i,origin_pc,"element",-1-i->b,iterator_place(i->a),1,types[t].family==F_ARRAY?-1:0,it->count,(int)it->index,NULL,0);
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
    frame=core_frame(m,m->depth);
    int dest=core_functions[frame->fn].slots+frame->sp++;
    frame->values[dest]=returned; frame->live=dest+1;
    goto resume;
}
#include "tasks.inc"
static Value run_core_args(int fn,const Value *args,const int *slots) {
    memset(main_deeper,0,sizeof(main_deeper));
    main_machine=(CoreMachine){.deeper=main_deeper}; core_machines=&main_machine;
    core_enter(&main_machine,fn,args,slots);
    if(operand_trace&&slots) {
        CoreInst entry={.source=functions[fn].node};
        for(int p=0;p<core_functions[fn].params;++p)
            operand_define(&entry,-1,"boundary",operand_place(&main_machine,-1-slots[p]),operand_place(&main_machine,0),0,"entry.input");
    }
    if(fn==watch_function) watch_enter(&main_machine,functions[fn].node,-1,0,0);
    if(task_program()) task_schedule(); else (void)core_turn(&main_machine,0);
    Value result=main_machine.result;
    core_machines=NULL;
    return result;
}
