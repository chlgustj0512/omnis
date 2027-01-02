/* The compiler and bytecode loader both check operand types at control-flow
   joins and size the stack per frame before entering the interpreter. */
typedef struct CoreStackType CoreStackType;
struct CoreStackType { Type type; int depth; CoreStackType *prev; };
typedef struct {
    const VerifiedProgram *program;
    unsigned *meter;
    int obc;
    CoreFunction *fn; CoreStackType **entry; unsigned char *seen; int *work,count;
} CoreCheck;
static unsigned obc_proof_work;
static void obc_charge(unsigned *work,unsigned amount) {
    if(amount>16000000u-*work) om_fail("E_RESOURCE","바이트코드 검사 연산 한도를 넘었습니다.");
    *work+=amount;
}
static void obc_meter(unsigned amount) { obc_charge(&obc_proof_work,amount); }
static void core_contract(int obc,int valid) {
    if(!valid) om_fail(obc?"E_OBC":"E_INTERNAL","중간 명령의 자료형·위치·스택 계약이 맞지 않습니다.");
}
static void core_require(int valid) { core_contract(uses_obc(task_run),valid); }
static CoreStackType *core_push_type(CoreCheck *v,CoreStackType *s,Type t) {
    core_contract(v->obc,t>=0 && t<v->program->types);
    CoreStackType *next=om_alloc(sizeof(*next)); *next=(CoreStackType){t,s?s->depth+1:1,s};
    if(v->fn->stack_size<next->depth) v->fn->stack_size=next->depth;
    return next;
}
static CoreStackType *core_pop_type(CoreCheck *v,CoreStackType *s,Type expected) {
    core_contract(v->obc,s!=NULL && (expected==TY_NONE||compatible(expected,s->type))); return s->prev;
}
static void core_edge(CoreCheck *v,int pc,CoreStackType *s) {
    core_contract(v->obc,pc>=0&&pc<v->fn->count);
    if(!v->seen[pc]) {
        v->seen[pc]=1; v->entry[pc]=s; v->work[v->count++]=pc; return;
    }
    CoreStackType *other=v->entry[pc];
    while(s!=other) {
        if(v->meter) obc_charge(v->meter,1);
        core_contract(v->obc,s && other && s->depth==other->depth && s->type==other->type);
        s=s->prev; other=other->prev;
    }
}
/* Only the virtual-channel planner keeps the entry stacks. Other users
   need at most the depths and release all temporary proof storage here. */
typedef enum { CHECK_SOURCE, CHECK_OBC, RECHECK_OBC } CoreInput;
static void verify_entries(const VerifiedProgram *p,CoreFunction *f,int *depths,CoreStackType ***keep,
                           unsigned *meter,CoreInput input) {
    int obc=input!=CHECK_SOURCE;
    const TypeInfo *info=p->info;
    Allocation *base=allocations; size_t base_bytes=allocated;
    CoreCheck v={.program=p,.meter=meter,.obc=obc,.fn=f,
        .entry=om_alloc((size_t)f->count*sizeof(CoreStackType *)),
        .seen=om_alloc((size_t)f->count),.work=om_alloc((size_t)f->count*sizeof(int))};
    core_edge(&v,0,NULL);
    while(v.count) {
        int pc=v.work[--v.count]; CoreInst *i=&f->code[pc]; CoreStackType *s=v.entry[pc];
        Type t=i->type; instruction_location(i);
        core_contract(obc,t>=0&&t<p->types);
        switch(i->op) {
            case IR_TICK: break;
            case IR_CONST:
                core_contract(obc,i->literal && i->literal->type==t); s=core_push_type(&v,s,t); break;
            case IR_LOAD: case IR_STORE:
                core_contract(obc,i->a>=0&&i->a<f->slots&&f->locals[i->a]==t);
                s=i->op==IR_LOAD?core_push_type(&v,s,t):core_pop_type(&v,s,t); break;
            case IR_DROP: s=core_pop_type(&v,s,TY_NONE); break;
            case IR_UNARY: s=core_push_type(&v,core_pop_type(&v,s,i->a),t); break;
            case IR_BINARY: s=core_pop_type(&v,s,i->b); s=core_push_type(&v,core_pop_type(&v,s,i->a),t); break;
            case IR_ARRAY_OP:
                core_contract(obc,array_instruction_types_in(info,i->a,i->b,i->c,t));
                if(i->b==ARR_AT) s=core_pop_type(&v,s,TY_INTEGER);
                s=core_push_type(&v,core_pop_type(&v,s,i->a),t);
                break;
            case IR_TEXT_TAKE: case IR_TEXT_REPLACE: {
                const TextSignature *sig=text_instruction_signature_in(info,i->op,t);
                core_contract(obc,sig!=NULL);
                s=core_pop_type(&v,s,sig->last);
                s=core_pop_type(&v,s,sig->middle);
                s=core_pop_type(&v,s,sig->left);
                s=core_push_type(&v,s,t); break;
            }
            case IR_LIST_REPLACE: {
                Type list=info[t].first;
                core_contract(obc,info[t].family==F_OPTION&&info[list].family==F_LIST);
                s=core_pop_type(&v,s,info[list].first);
                s=core_pop_type(&v,s,TY_INTEGER);
                s=core_push_type(&v,core_pop_type(&v,s,list),t);
                break;
            }
            case IR_SHORT:
                core_contract(obc,s&&truth_type(s->type)&&truth_type(t));
                core_edge(&v,i->b,core_push_type(&v,s->prev,t)); break;
            case IR_CHILD_FAILED: case IR_CANCELLED: case IR_CANCEL: case IR_WAIT:
                core_contract(obc,i->op==IR_WAIT?is_wait_type_in(info,t,i->a):
                    t==TY_BOOLEAN&&info[i->a].family==(i->op==IR_CANCEL?F_TASK:F_STOP_REASON));
                s=core_push_type(&v,core_pop_type(&v,s,i->a),t); break;
            case IR_ISSUES:
                core_contract(obc,i->a>0&&i->a<p->types&&(info[i->a].family==F_TASK||info[i->a].family==F_ISSUE));
                core_contract(obc,info[t].family==F_OPTION&&info[info[t].first].family==F_LIST&&
                             info[info[info[t].first].first].family==F_ISSUE);
                s=core_push_type(&v,core_pop_type(&v,s,i->a),t); break;
            case IR_CHANNEL:
                core_contract(obc,channel_instruction_types_in(p,input==RECHECK_OBC,i->c,i->a,t));
                if(i->c==CH_SEND) {
                    core_contract(obc,s&&s->type==info[i->a].first); s=s->prev;
                }
                if(i->c>CH_DIRECT) s=core_pop_type(&v,s,i->a);
                s=core_push_type(&v,s,t); break;
            case IR_FILE_RECEIVE: case IR_FILE_MOVE:
                core_contract(obc,file_handoff_types_in(info,i->op,i->a,i->b,t));
                if(i->op==IR_FILE_MOVE) s=core_pop_type(&v,core_pop_type(&v,s,i->b),i->a);
                s=core_push_type(&v,s,t); break;
            case IR_FILE_CHUNK: case IR_FILE_CHUNK_MAX: case IR_CHUNK_LENGTH: case IR_CHUNK_AT:
            case IR_FILE_OPEN: case IR_FILE_BYTE: case IR_FILE_CODE: case IR_FILE_OS_CODE: {
                core_contract(obc,file_instruction_types_in(p,i->op,i->a,t));
                for(int n=file_input_count(i->op);n>1;--n) s=core_pop_type(&v,s,TY_INTEGER);
                s=core_push_type(&v,core_pop_type(&v,s,i->a),t); break;
            }
            case IR_IS_CLEANUP: case IR_REASON: case IR_ISSUE_ID:
                core_contract(obc,i->a>0&&i->a<p->types&&info[i->a].family==F_ISSUE);
                core_contract(obc,i->op==IR_IS_CLEANUP?t==TY_BOOLEAN:i->op==IR_ISSUE_ID?t==TY_INTEGER:
                             info[t].family==F_OPTION&&info[info[t].first].family==F_TASK_REASON);
                s=core_push_type(&v,core_pop_type(&v,s,i->a),t); break;
            case IR_CLEANUP: case IR_SCOPE: case IR_START: case IR_CALL: {
                core_contract(obc,i->a>=0&&i->a<p->functions);
                if(i->op==IR_CALL) f->calls_function=1;
                const Function *callee=&p->decls[i->a]; unsigned used=0;
                core_contract(obc,i->b==callee->params);
                if(i->op!=IR_CALL) {
                    core_contract(obc,(i->op==IR_CLEANUP?is_cleanup_type_in(p,t,callee->result):is_start_type_in(p,t,callee->result)) && (i->c==0||i->c==1));
                    if(i->c) s=core_pop_type(&v,s,TY_INTEGER);
                } else core_contract(obc,t==callee->result);
                for(int p=i->b;p--;) {
                    int slot=i->arg_slots[p]; core_contract(obc,slot>=0&&slot<i->b&&!(used&(1u<<slot)));
                    used|=1u<<slot; s=core_pop_type(&v,s,callee->inputs[slot]->declared);
                }
                s=core_push_type(&v,s,t); break;
            }
            case IR_RETURN: core_contract(obc,t==f->result&&core_pop_type(&v,s,t)==NULL); continue;
            case IR_JUMP: core_edge(&v,i->a,s); continue;
            case IR_BRANCH:
                core_contract(obc,truth_type(t)); s=core_pop_type(&v,s,t);
                core_edge(&v,i->a,s); core_edge(&v,i->b,s); core_edge(&v,i->c,s); continue;
            case IR_TAG_BRANCH:
                core_contract(obc,matchable_in(info,t));
                s=core_pop_type(&v,s,t);
                core_edge(&v,i->a,core_push_type(&v,s,info[t].first));
                core_edge(&v,i->b,core_push_type(&v,s,info[t].second)); continue;
            case IR_PROPAGATE:
                core_contract(obc,info[t].family==F_RESULT&&info[f->result].family==F_RESULT&&info[f->result].second==info[t].second);
                s=core_push_type(&v,core_pop_type(&v,s,t),info[t].first); break;
            case IR_VARIANT:
                core_contract(obc,i->a>V_INVALID&&i->a<=V_STOPPED&&variants[i->a].family==info[t].family);
                s=core_push_type(&v,s,t); break;
            case IR_PAYLOAD:
                s=core_pop_type(&v,s,t); core_contract(obc,s&&s->type==i->a); break;
            case IR_LIST: core_contract(obc,info[t].family==F_LIST&&i->a>=0); s=core_push_type(&v,s,t); break;
            case IR_MAKE_LIST:
                core_contract(obc,sequence_type_in(info,t)&&(info[t].family!=F_ARRAY||(unsigned)i->a==info[t].array_length));
                for(int k=0;k<i->a;++k) s=core_pop_type(&v,s,info[t].first);
                s=core_push_type(&v,s,t); break;
            case IR_MAKE_RECORD: case IR_MAKE_COPY: {
                core_contract(obc,info[t].family==F_RECORD);
                const CoreRecord *r=&p->records[t];
                for(int k=i->b;k--;) s=core_pop_type(&v,s,r->fields[i->arg_slots[k]]);
                if(i->op==IR_MAKE_COPY) s=core_pop_type(&v,s,t);
                s=core_push_type(&v,s,t); break;
            }
            case IR_MAKE_VARIANT: {
                Type payload=payload_type_in(info,t,(Variant)i->a);
                if(payload) s=core_pop_type(&v,s,payload);
                s=core_push_type(&v,s,t); break;
            }
            case IR_RECORD: case IR_COPY:
                core_contract(obc,info[t].family==F_RECORD);
                if(i->op==IR_COPY) s=core_pop_type(&v,s,t);
                s=core_push_type(&v,s,t); break;
            case IR_PUT:
                s=core_pop_type(&v,s,t); core_contract(obc,s&&s->type==i->b&&i->a>=0);
                if(info[i->b].family==F_RECORD)
                    core_contract(obc,i->a<p->records[i->b].count && t==p->records[i->b].fields[i->a]);
                else core_contract(obc,info[i->b].family==F_LIST&&info[i->b].first==t);
                break;
            case IR_FIELD:
                s=core_pop_type(&v,s,i->a); core_contract(obc,info[i->a].family==F_RECORD&&i->b>=0&&
                    i->b<p->records[i->a].count&&p->records[i->a].fields[i->b]==t);
                s=core_push_type(&v,s,t); break;
            case IR_ITER_INIT: case IR_ITER_NEXT:
                core_contract(obc,i->a>=0&&i->a<f->iterators&&(t==TY_INTEGER||each_element_type_in(info,t)));
                if(i->op==IR_ITER_INIT) s=core_pop_type(&v,s,t);
                else {
                    core_contract(obc,t==TY_INTEGER?i->b==-1:i->b>=0&&i->b<f->slots&&f->locals[i->b]==each_element_type_in(info,t));
                    core_edge(&v,i->c,s);
                }
                break;
            /* The source checker can prove a constant loop executes at least
               once. Conservatively the CFG still has a syntactic exit. */
            case IR_END: core_contract(obc,s==NULL); continue;
        }
        core_edge(&v,pc+1,s);
    }
    if(depths) for(int pc=0;pc<f->count;pc++)
        depths[pc]=!v.seen[pc]?-1:v.entry[pc]?v.entry[pc]->depth:0;
    if(keep) *keep=v.entry; else release_since(base,base_bytes);
}
static void verify_depths(CoreFunction *f,int *depths) {
    VerifiedProgram p={.decls=functions,.functions=function_count,.records=core_records,
                       .info=types,.properties=traits,.types=type_count};
    verify_entries(&p,f,depths,NULL,portable_core?&obc_proof_work:NULL,uses_obc(task_run)?CHECK_OBC:CHECK_SOURCE);
}
