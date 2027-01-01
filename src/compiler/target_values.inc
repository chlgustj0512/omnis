/* Refine the value-dependent checks on the final, verified signed64 IR.
   This read-only walk cannot prune a guard or change the image. Follow one
   proven path per root. A separate, bounded conditional check can supply
   one concrete byte at a time. Neither walk executes I/O or unrolls loops. */
enum { TARGET_CALL_DEPTH=12, TARGET_CALL_STEPS=32768 };
typedef struct { int function,pc; } TargetRange; /* one-based function, zero if absent */
typedef struct TargetValue {
    Type type;
    /* One side per compound level, outermost first in the low bit.
       The checked type distinguishes some/none from ok/err. Type zero
       means we have no proof, even when the numeric payload is zero. */
    uint32_t sides;
    union { int64_t number; uint64_t large; struct TargetValue *fields; };
    int wide; /* Unsigned values above INT64_MAX never pass through a signed cast. */
    TargetRange range;
} TargetValue;
typedef struct {
    int function,pc;
    TargetValue inputs[MAX_PARAMS];  /* In formal slot order, just like rv_call_rule. */
} TargetCall;
typedef struct {
    int input,opened,read,pc;
    int64_t offset;
    CoreFunction *owner;
    TargetSite *fault;
} TargetByte;
typedef struct {
    TargetSite **first;
    TargetCall path[TARGET_CALL_DEPTH];
    int task,steps,until,cells,cell_limit,calls,failed,passed,unresolved,limited;
    unsigned partial;
    TargetCall worker;
    TargetByte *trial;
    TargetSite *trap;
    int scoped;
} TargetValues;

static TargetValue target_box(Type type,Variant tag) {
    return (TargetValue){.type=type,.sides=(unsigned)variants[tag].side};
}
static int target_error(TargetValue v) {
    return types[v.type].family==F_RESULT&&(v.sides&1)&&v.range.function;
}
static TargetValue target_unwrap(TargetValue box) {
    TypeInfo t=types[box.type];
    box.type=(box.sides&1)?t.second:t.first;
    box.sides>>=1;
    return box;
}
/* Both tag-first and packed constructors share the checked payload rule.
   Never attribute a user-supplied error string to a numeric operation. */
static int target_wrap(TargetValue *box,TargetValue payload) {
    if(types[box->type].family==F_RESULT && box->sides && !payload.range.function) return 0;
    if(!payload.type||payload.type!=target_unwrap(*box).type||payload.sides>(UINT32_MAX>>1)) return 0;
    payload.type=box->type;
    payload.sides=(payload.sides<<1)|box->sides;
    *box=payload;
    return 1;
}

#include "target_fixed.inc"

static void target_call_print(TargetCall *call) {
    CoreFunction *f=target_view.code+call->function;
    CoreInst *i=f->code+call->pc;
    Node *n=i->source,*owner=f->source,*callee=target_view.code[i->a].source;
    int json=target_view.json;
    if(json) {
        printf("{\"instruction\":%d,",call->pc); print_origin(n,i->line);
        target_field("file",n->filename); target_field("function",owner->name);
        target_field("module",owner->module); target_field("functionId",owner->id);
        target_field("callee",callee->name); target_field("calleeId",callee->id);
        target_field("calleeModule",callee->module);
        fputs(",\"integers\":[",stdout);
    } else {
        printf("  %s:%d [%s] %s → ",n->filename,i->line,n->path_text,owner->name);
        if(callee->module) printf("%s::",callee->module);
        printf("%s",callee->name);
    }
    int count[3]={0},shown=0;
    for(int group=0;group<3;group++) for(int j=0;j<i->b;j++) {
        TargetValue value=call->inputs[j];
        Type t=value.type;
        if(!(group==0?t==TY_INTEGER:group==1?truth_type(t):fixed(t))) continue;
        Node *in=functions[i->a].inputs[j];
        if(json) {
            if(count[group]) putchar(',');
            else if(group) fputs(group==1?"],\"truths\":[":"],\"fixedInputs\":[",stdout);
            if(in->name) {
                fputs("{\"name\":",stdout); print_core_string(in->name);
                target_field("id",in->id);
            } else printf("{\"slot\":%d",j);
            if(fixed(t)) target_field("type",types[t].spelling);
            fputs(",\"value\":\"",stdout);
        } else if(in->name) printf("%s%s=",shown?", ":" · ",in->name);
        else printf("%s입력 %d=",shown?", ":" · ",j+1);
        target_scalar(value,t,json);
        if(json) fputs("\"}",stdout);
        ++count[group]; ++shown;
    }
    if(json) fputs("]}",stdout);
    else {
        if(n->id) printf(" · 호출 ID %s",n->id);
        putchar('\n');
    }
}
static void target_value_failure(TargetValues *v,int depth,TargetSite *s,TargetValue a,TargetValue b) {
    if(target_view.json) {
        if(v->failed) putchar(',');
        printf("{\"runtimeIndex\":%d,\"condition\":\"fails-if-reached\",",s->index);
        if(v->task) printf("\"task\":%d,",v->task);
        if(a.type==TY_INTEGER) printf("\"left\":\"%lld\",",(long long)a.number);
        fputs("\"operand\":\"",stdout); target_decimal(b); fputs("\",\"calls\":[",stdout);
    } else {
        if(v->task) printf("작업 %02x · ",(unsigned)v->task);
        printf("확인한 값으로 이 연산에 도달하면 중단 · 중간 명령 %d\n",s->pc);
    }
    for(int j=0;j<depth;j++) {
        if(j&&target_view.json) putchar(',');
        target_call_print(&v->path[j]);
    }
    if(target_view.json) fputs("]}",stdout);
    else {
        CoreInst *i=s->function->code+s->pc;
        printf("  %s:%d [%s] %s · ",i->source->filename,i->line,i->source->path_text,s->function->source->name);
        if(a.type==TY_INTEGER) printf("%lld ",(long long)a.number);
        printf("%s ",i->primitive?i->primitive:core_names[i->op]); target_decimal(b);
        printf(" · %s\n",target_reason(s->reason,0));
        if(i->source->id) printf("  고정 ID %s\n",i->source->id);
    }
    ++v->failed;
}
/* A known LOGIC_UNKNOWN is a third value, distinct from a missing type.
   Reuse only the verified, effect-free scalar operations of the host.
   result: 1 fails, -1 passes, 0 unproven. */
static int target_value_op(CoreFunction *f,int pc,TargetValue a,TargetValue b,TargetValue *out,int *reason) {
    CoreInst *i=f->code+pc;
    *out=(TargetValue){0};
    *reason=RV_RANGE;
    if(i->op==IR_ITER_INIT) {
        *reason=RV_DOMAIN;
        return b.type==TY_INTEGER?(b.number<0?1:-1):0;
    }
    if(fixed(i->a)||fixed(i->type)||fixed_result(i->type))
        return target_fixed_op(f,pc,a,b,out);
    if(i->op==IR_UNARY) {
        if(i->b==EX_UNARY&&truth_type(i->a)&&truth_type(b.type)&&equal(i->primitive,"not")) {
            Value arg={.type=b.type,.boolean=(int)b.number};
            Value answer=unary_value(EX_UNARY,i->primitive,i->type,arg);
            *out=(TargetValue){.type=answer.type,.number=answer.boolean};
            return -1;
        }
        if(i->type!=TY_INTEGER||i->a!=TY_INTEGER||i->b==EX_FIXED) return 0;
        if(rv_min_pair(f,pc-1)) {
            *out=(TargetValue){.type=TY_INTEGER,.number=INT64_MIN};
            return -1;
        }
        if(b.type!=TY_INTEGER) return 0;
        if(equal(i->primitive,"-")) {
            if(b.number==INT64_MIN) return 1;
            *out=(TargetValue){.type=TY_INTEGER,.number=-b.number};
        } else if(equal(i->primitive,"+")) *out=b;
        return -1;
    }
    const char *op=i->primitive;
    if(i->c==EX_BINARY&&truth_type(i->a)&&truth_type(i->b)&&truth_type(a.type)&&truth_type(b.type)&&
       (equal(op,"and")||equal(op,"or")||equal(op,"=")||equal(op,"!="))) {
        Value left={.type=a.type,.boolean=(int)a.number},right={.type=b.type,.boolean=(int)b.number};
        Value answer=binary_value(EX_BINARY,op,i->type,left,right);
        *out=(TargetValue){.type=answer.type,.number=answer.boolean};
        return -1;
    }
    if(i->a!=TY_INTEGER||i->b!=TY_INTEGER||i->c==EX_FIXED) return 0;
    if(equal(op,"%")) {
        *reason=RV_ZERO_DIVIDE;
        if(b.type!=TY_INTEGER) return 0;
        if(!b.number) return 1;
        /* Even INT64_MIN % -1 must not execute a signed division in C. */
        if(a.type==TY_INTEGER) *out=(TargetValue){.type=TY_INTEGER,.number=b.number==-1?0:a.number%b.number};
        return -1;
    }
    if(a.type!=TY_INTEGER||b.type!=TY_INTEGER) return 0;
    int64_t x=a.number,y=b.number;
    if(i->type==TY_INTEGER) {
        int status=target_arithmetic(op,x,y,&out->number);
        if(status<0) out->type=TY_INTEGER;
        return status;
    }
    if(i->type==TY_BOOLEAN||i->type==TY_LOGIC) {
        int truth=equal(op,"=")?x==y:equal(op,"!=")?x!=y:equal(op,"<")?x<y:
                  equal(op,">")?x>y:equal(op,"<=")?x<=y:equal(op,">=")?x>=y:-1;
        if(truth>=0) {
            *out=(TargetValue){.type=i->type,.number=truth};
            return -1;
        }
    }
    return 0;
}

static void target_arguments(TargetCall *call,int index,int pc,TargetValue *stack,int base) {
    CoreInst *i=target_view.code[index].code+pc;
    call->function=index; call->pc=pc;
    for(int k=0;k<i->b;k++) call->inputs[i->arg_slots[k]]=stack[base+k];
}

/* Only the conditional trial assumes open succeeded and one byte was
   present. The ordinary walk uses the very same wrapper rules below. */
static int target_byte_step(TargetByte *trial,CoreFunction *f,int pc,TargetValue *stack,int h) {
    CoreInst *i=f->code+pc;
    if(i->op==IR_FILE_OPEN) {
        if(trial->opened) return 0;
        trial->opened=1;
        stack[h-1]=target_box(i->type,V_OK);
    } else if(i->op==IR_FILE_BYTE) {
        if(!trial->opened||trial->read||types[stack[h-2].type].family!=F_FILE_READER||
           stack[h-1].type!=TY_INTEGER||stack[h-1].number<0) return 0;
        /* An offset outside this transport's largest file can never
           produce SOME, even though the offset itself fits signed64. */
        if((uint64_t)stack[h-1].number>=(target_view.tasks->disk?VD_LIMIT:VF_LIMIT)) return 0;
        trial->read=1; trial->owner=f; trial->pc=pc; trial->offset=stack[h-1].number;
        TargetValue byte=target_box(types[i->type].first,V_SOME);
        byte.number=trial->input;
        stack[h-2]=target_box(i->type,V_OK);
        if(!target_wrap(&stack[h-2],byte)) return 0;
    } else return 0;
    return 1;
}

/* Use verified field slots, not offsets in the guest's packed words.
   Each constructor owns fresh storage. Nested, completed values can be
   shared across calls. Only omitted optional fields default to none.
   Bound the total number of cells separately from instructions. */
static int target_record_value(TargetValues *v,CoreInst *i,TargetValue *stack,int h) {
    int copy=i->op==IR_COPY||i->op==IR_MAKE_COPY;
    int args=i->op==IR_MAKE_COPY||i->op==IR_MAKE_RECORD?i->b:0;
    int base=h-args-copy;
    Type t=i->type;
    if(copy&&(stack[base].type!=t||!stack[base].fields)) return 0;
    int count=core_records[t].count;
    size_t bytes=(size_t)count*sizeof(TargetValue);
    if(count>v->cell_limit-v->cells||bytes+sizeof(Allocation)>available_bytes()) {
        v->limited=1;
        return 0;
    }
    v->cells+=count;
    TargetValue *fields=om_alloc(bytes);
    if(copy) memcpy(fields,stack[base].fields,bytes);
    else for(int k=0;k<count;k++) {
        Type field=core_records[t].fields[k];
        if(types[field].family==F_OPTION) fields[k]=target_box(field,V_NONE);
    }
    for(int k=0;k<args;k++) fields[i->arg_slots[k]]=stack[h-args+k];
    stack[base]=(TargetValue){.type=t,.fields=fields};
    return 1;
}

/* The RV calling convention already checked the signature and 253 live
   slots plus stack cells. Keep the walk independent of the program heap.
   Return 1 for a normal return, -1 for a proven fault and 0 for a gap. */
static int target_walk(TargetValues *v,int index,int depth,TargetValue *result) {
    CoreFunction *f=target_view.code+index;
    RvLayout *layout=target_view.layouts+index;
    TargetSite *site=v->first?v->first[index]:NULL;
    if(f->slots+f->stack_size>253||f->params>MAX_PARAMS) return 0;
    TargetValue frame[253]={0},*stack=frame+f->slots;
    if(depth) memcpy(frame,v->path[depth-1].inputs,(size_t)f->params*sizeof(*frame));
    for(int pc=0;pc<f->count;) {
        if(v->steps>=v->until) { v->limited=1; return 0; }
        ++v->steps;
        int h=layout->depth[pc],next=pc+1;
        if(h<0) return 0;
        CoreInst *i=f->code+pc;
        while(site&&site->function==f&&site->pc<pc) site=site->next;
        switch(i->op) {
            case IR_TICK: case IR_DROP: break;
            case IR_CONST: {
                TargetValue val={0};
                if(i->type==TY_INTEGER) {
                    Number n=i->literal->number;
                    if(n.word&&n.d==1&&n.n<=(uint64_t)INT64_MAX+(n.sign<0)) {
                        val.type=TY_INTEGER;
                        val.number=n.n>INT64_MAX?INT64_MIN:n.sign<0?-(int64_t)n.n:(int64_t)n.n;
                    } else if(n.word&&n.d==1&&n.sign>0&&rv_u64_literal(types,f,pc))
                        val=(TargetValue){.type=TY_INTEGER,.large=n.n,.wide=1};
                } else if(i->type==TY_BOOLEAN||i->type==TY_LOGIC)
                    val=(TargetValue){.type=i->type,.number=i->literal->boolean};
                stack[h]=val; break;
            }
            case IR_LOAD: stack[h]=frame[i->a]; break;
            case IR_STORE: frame[i->a]=stack[h-1]; break;
            case IR_MAKE_RECORD: case IR_MAKE_COPY: case IR_RECORD: case IR_COPY:
                if(!target_record_value(v,i,stack,h)) return 0;
                break;
            case IR_PUT:
                if(types[i->b].family!=F_RECORD||stack[h-2].type!=i->b||!stack[h-2].fields) return 0;
                stack[h-2].fields[i->a]=stack[h-1];
                break;
            case IR_FIELD: {
                TargetValue record=stack[h-1];
                if(record.type!=i->a||!record.fields||record.fields[i->b].type!=i->type) return 0;
                stack[h-1]=record.fields[i->b];
                break;
            }
            case IR_UNARY: case IR_BINARY: case IR_ITER_INIT: {
                TargetValue a={0},b=stack[h-1],out;
                if(i->op==IR_BINARY) a=stack[h-2];
                int reason,status=target_value_op(f,pc,a,b,&out,&reason);
                TargetSite *s=site;
                while(s&&s->function==f&&s->pc==pc&&s->reason!=reason) s=s->next;
                if(v->trial) {
                    if(status>0&&s&&s->function==f&&s->pc==pc) v->trial->fault=s;
                    if(!status||(i->op!=IR_ITER_INIT&&status<0&&!out.type)) return 0;
                } else if(s&&s->function==f&&s->pc==pc&&!s->certain) {
                    if(status>0) target_value_failure(v,depth,s,a,b);
                    else if(status<0) ++v->passed;
                    else ++v->unresolved;
                }
                if(status>0) {
                    if(!s||s->function!=f||s->pc!=pc) return 0;
                    if(!v->trial) v->trap=s;
                    return -1;
                }
                if(i->op!=IR_ITER_INIT) stack[h-(i->op==IR_BINARY?2:1)]=out;
                break;
            }
            case IR_CALL: {
                if(depth==TARGET_CALL_DEPTH) { v->limited=1; return 0; }
                if(i->b>MAX_PARAMS) return 0;
                int base=h-i->b;
                target_arguments(v->path+depth,index,pc,stack,base);
                ++v->calls;
                int end=target_walk(v,i->a,depth+1,&stack[base]);
                if(end!=1) return end;
                break;
            }
            case IR_RETURN: *result=stack[h-1]; return 1;
            case IR_VARIANT: case IR_MAKE_VARIANT: {
                Family family=types[i->type].family;
                if(family!=F_OPTION&&family!=F_RESULT) return 0;
                TargetValue box=target_box(i->type,(Variant)i->a);
                if(i->op==IR_MAKE_VARIANT&&payload_type(i->type,(Variant)i->a)) {
                    if(!target_wrap(&box,stack[--h])) return 0;
                }
                stack[h]=box;
                break;
            }
            case IR_PAYLOAD:
                if(!target_wrap(&stack[h-2],stack[h-1])) return 0;
                break;
            case IR_TAG_BRANCH: case IR_PROPAGATE: {
                TargetValue *item=stack+h-1;
                Family family=types[i->type].family;
                if(item->type!=i->type||(family!=F_RESULT&&family!=F_OPTION)) return 0;
                int second=item->sides&1;
                if(family==F_RESULT&&second&&!target_error(*item)) return 0;
                if(i->op==IR_TAG_BRANCH) next=second?i->b:i->a;
                else if(second) {
                    if(family!=F_RESULT) return 0;
                    *result=*item; result->type=f->result;
                    return 1;
                }
                *item=target_unwrap(*item);
                break;
            }
            case IR_BRANCH: case IR_SHORT: {
                TargetValue t=stack[h-1];
                if(t.type!=TY_BOOLEAN&&t.type!=TY_LOGIC) return 0;
                if(i->op==IR_SHORT) {
                    if(t.number==i->a) { stack[h-1].type=i->type; next=i->b; }
                } else next=t.number==LOGIC_UNKNOWN?i->c:t.number?i->b:i->a;
                break;
            }
            case IR_JUMP: next=i->a; break;
            case IR_SCOPE:
                /* Save the actual invocation for the file root. Never
                   assume that the parent will wait, or that launch succeeds. */
                if(!v->trial&&i->b<=MAX_PARAMS&&target_view.tasks&&v->task==target_view.tasks->file_in) {
                    target_arguments(&v->worker,index,pc,stack,h-i->b-i->c);
                    v->scoped=1;
                }
                return 0;
            default:
                if(!v->trial||!target_byte_step(v->trial,f,pc,stack,h)) return 0;
                break;
        }
        if(next<=pc) return 0;
        pc=next;
    }
    return 0;
}
#include "target_bytes.inc"
static void target_value_checks(void) {
    if(!target_view.layouts||(!target_view.first&&!target_view.value_flow)) return;
    TargetValues v={0};
    if(target_view.first) v.first=om_alloc((size_t)target_view.functions*sizeof(*v.first));
    for(TargetSite *s=target_view.first;s;s=s->next) {
        int k=(int)(s->function-target_view.code);
        if(!v.first[k]) v.first[k]=s;
    }
    if(target_view.json) fputs(",\"valueChecks\":{\"failures\":[",stdout);
    VirtTasks *tasks=target_view.tasks;
    int count=tasks?tasks->count:1;
    TargetOutcome outcomes[VT_MAX_TASKS]={0};
    for(int j=0;j<count;j++) {
        v.task=tasks?j+1:0;
        /* Reserve work for later roots. An expensive first task must not
           silence a simple failure in the next task. Share any unused work. */
        v.until=v.steps+(TARGET_CALL_STEPS-v.steps)/(count-j);
        v.cell_limit=v.cells+(TARGET_CALL_STEPS-v.cells)/(count-j);
        v.trap=NULL;
        TargetOutcome *out=outcomes+j;
        int unresolved=v.unresolved;
        int end=target_walk(&v,tasks?tasks->roots[j]:target_view.entry,0,&out->value);
        /* A later failure is still conditional on the earlier guard. */
        if(v.unresolved!=unresolved) out->value=(TargetValue){0};
        else out->trap=v.trap;
        if(!end||(target_view.value_flow&&!target_outcome_kind(out))) v.partial|=1u<<j;
    }
    if(target_view.json) {
        fputs("]",stdout);
        if(tasks) {
            fputs(",\"incompleteTasks\":[",stdout);
            int comma=0;
            for(int j=0;j<count;j++) if(v.partial&(1u<<j)) printf("%s%d",comma++?",":"",j+1);
            putchar(']');
        }
        printf(",\"instructions\":%d,\"callsVisited\":%d,\"passed\":%d,\"unresolved\":%d,"
               "\"partial\":%s,\"limited\":%s",v.steps,v.calls,v.passed,v.unresolved,
               v.partial?"true":"false",v.limited?"true":"false");
    } else if(v.partial||v.unresolved)
        puts(v.limited?"값 추적 한도에 도달했습니다. 위의 일반 경고를 함께 확인하세요.":
                       "값 추적은 일부 경로에서 멈춥니다. 위의 일반 경고를 함께 확인하세요.");
    if(target_view.value_flow) target_outcomes(outcomes,count,tasks!=NULL);
    if(v.scoped) target_byte_cases(&v);
    if(target_view.json) putchar('}');
}
