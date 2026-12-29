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
/* Only the virtual-channel planner keeps the entry stacks. Other users
   need at most the depths and release all temporary proof storage here. */
static void verify_entries(CoreFunction *f,int *depths,CoreStackType ***keep) {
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
            case IR_TEXT_TAKE: case IR_TEXT_REPLACE: {
                const TextTernary *sig=text_instruction_signature(i->op,t);
                core_require(sig!=NULL);
                s=core_pop_type(s,sig->last);
                s=core_pop_type(s,sig->middle);
                s=core_pop_type(s,sig->left);
                s=core_push_type(&v,s,t); break;
            }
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
                core_require(sequence_type(t)&&(types[t].family!=F_ARRAY||(unsigned)i->a==types[t].array_length));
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
    if(keep) *keep=v.entry; else release_since(base,base_bytes);
}
static void verify_depths(CoreFunction *f,int *depths) { verify_entries(f,depths,NULL); }
