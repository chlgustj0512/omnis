/* Diagnostic locations use (actor, frame depth, slot). At depth > 0 negative
   slots denote locals, nonnegative slots the evaluation stack. At depth 0,
   slot 0 holds a returned body and slot 1 a channel transfer. No VM object
   contains trace state. The reader resolves each input BEFORE the write. */
static int operand_trace;
static int member_trace,caller_trace;
static unsigned operand_count;
typedef struct { unsigned actor; int depth,slot; } OperandPlace;
static OperandPlace operand_place(CoreMachine *m,int slot) {
    return (OperandPlace){m->serial,m->depth,slot};
}
static void operand_begin(CoreInst *i,int pc,const char *kind,OperandPlace dest,OperandPlace first,int count) {
    int site=trace_node(i->source);
    printf("[%u,\"%s\",%d,%d,[%u,%d,%d],[",++operand_count,kind,site,pc,dest.actor,dest.depth,dest.slot);
    for(int k=0;k<count;++k)
        printf("%s[%u,%d,%d]",k?",":"",first.actor,first.depth,first.slot+k);
    putchar(']');
}
static void operand_define(CoreInst *i,int pc,const char *kind,OperandPlace dest,
                           OperandPlace first,int count,const char *detail) {
    operand_begin(i,pc,kind,dest,first,count);
    /* Details are internal tag/opcode names, bounded decimal integers or
       numeric operators from the checked instruction vocabulary. */
    if(detail) printf(",\"%s\"",detail);
    puts("]");
}
#include "member_trace.inc"
static void operand_arguments(CoreMachine *caller,int depth,CoreMachine *callee,CoreInst *i,int base) {
    CoreFrame *f=core_frame(caller,depth);
    int pc=(int)(i-core_functions[f->fn].code);
    for(int k=0;k<i->b;++k)
        operand_define(i,pc,"argument",operand_place(callee,-1-i->arg_slots[k]),
                       (OperandPlace){caller->serial,depth,base+k},1,NULL);
}
static void operand_return(CoreMachine *m,CoreInst *i,int pc,int top) {
    OperandPlace dest={m->serial,m->depth-1,0};
    if(dest.depth) {
        CoreFrame *parent=core_frame(m,dest.depth);
        dest.slot=parent->sp;
        if(caller_trace) {
            int caller_pc=parent->pc-1;
            CoreInst *call=&core_functions[parent->fn].code[caller_pc];
            core_require(call->op==IR_CALL);
            int site=trace_node(call->source);
            printf("{\"event\":\"caller\",\"returnEvent\":%u,\"site\":%d,\"pc\":%d}\n",operand_count+1,site,caller_pc);
        }
    }
    operand_define(i,pc,"return",dest,operand_place(m,top),1,NULL);
}
static void operand_step(CoreMachine *m,CoreInst *i,int pc,int old_sp,int sp,Value *stack) {
    if(member_trace&&member_step(m,i,pc,old_sp,sp,stack)) return;
    OperandPlace dest=operand_place(m,sp-1),first=operand_place(m,old_sp-1);
    const char *kind="boundary",*detail=core_names[i->op];
    int count=0;
    char digits[32];
    switch(i->op) {
        case IR_TICK: case IR_DROP: case IR_JUMP: case IR_BRANCH: case IR_SHORT:
        case IR_ITER_INIT: case IR_ITER_NEXT: case IR_WAIT:
            return;
        case IR_CONST: {
            const Value *v=i->literal;
            kind="literal"; detail=NULL;
            if((v->type==TY_INTEGER&&v->number.word)||bit_width(v->type)) {
                snprintf(digits,sizeof(digits),"%s%llu",v->type==TY_INTEGER&&v->number.sign<0?"-":"",
                         (unsigned long long)v->number.n);
                detail=digits;
            }
            break;
        }
        case IR_LOAD: kind="read"; first.slot=-1-i->a; count=1; detail=NULL; break;
        case IR_STORE: kind="write"; dest.slot=-1-i->a; count=1; detail=NULL; break;
        case IR_UNARY: case IR_BINARY:
            if((numeric(i->a)&&numeric(i->type)&&(i->op==IR_UNARY||numeric(i->b)))||
               (i->op==IR_UNARY?i->b:i->c)==EX_FIXED) {
                kind="math"; detail=i->primitive; count=i->op==IR_UNARY?1:2; first.slot=old_sp-count;
            }
            break;
        case IR_MAKE_VARIANT:
            count=payload_type(i->type,(Variant)i->a)!=TY_NONE;
            kind=count?"wrap":"empty"; detail=variants[i->a].word; break;
        case IR_PAYLOAD: kind="wrap"; count=1; detail=variants[stack[sp-1].tag].word; break;
        case IR_VARIANT:
            if(!payload_type(i->type,(Variant)i->a)) { kind="empty"; detail=variants[i->a].word; }
            break;
        case IR_PROPAGATE: case IR_TAG_BRANCH:
            kind="unpack"; count=1; detail=NULL; break;
        case IR_CHANNEL:
            if((i->c==CH_RECEIVE||i->c==CH_RECOVER)&&stack[sp-1].tag==V_OK) return;
            break;
        default: break;
    }
    operand_define(i,pc,kind,dest,first,count,detail);
}
