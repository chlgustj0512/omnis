/* Internal, typed stack instructions. All edges are function-local PCs
   after linking. Node pointers are used only for source mapping. */
typedef enum {
    IR_TICK,IR_CONST,IR_LOAD,IR_STORE,IR_DROP,IR_UNARY,IR_BINARY,IR_SHORT,
    IR_CALL,IR_RETURN,IR_JUMP,IR_BRANCH,IR_TAG_BRANCH,IR_PROPAGATE,
    IR_VARIANT,IR_PAYLOAD,IR_LIST,IR_RECORD,IR_COPY,IR_PUT,IR_FIELD,
    IR_ITER_INIT,IR_ITER_NEXT,IR_END,
    IR_MAKE_LIST,IR_MAKE_RECORD,IR_MAKE_COPY,IR_MAKE_VARIANT,IR_LIST_REPLACE,IR_ARRAY_OP,IR_START,IR_WAIT,IR_CANCEL,IR_CANCELLED,IR_SCOPE,IR_ISSUES,IR_REASON,IR_ISSUE_ID,IR_CHILD_FAILED,IR_CLEANUP,IR_IS_CLEANUP,IR_FILE_OPEN,IR_FILE_BYTE,IR_FILE_CODE,IR_FILE_OS_CODE,IR_FILE_RECEIVE,IR_FILE_MOVE,IR_CHANNEL,IR_FILE_CHUNK,IR_CHUNK_LENGTH,IR_CHUNK_AT,IR_FILE_CHUNK_MAX
} CoreOp;
static int core_calls_function(CoreOp op) {
    return op==IR_CALL||op==IR_START||op==IR_SCOPE||op==IR_CLEANUP;
}
static int channel_instruction_types(int op,Type a,Type output) {
    if(op<0||op>=CH_COUNT||a<=0||a>=type_count||output<=0||output>=type_count) return 0;
    Family family=types[a].family;
    if(op==CH_CODE) return family==F_CHANNEL_ERROR&&output==TY_TEXT;
    if(op==CH_SENDER) return family==F_CHANNEL_RX&&types[output].family==F_CHANNEL_TX&&types[output].first==types[a].first;
    if(types[output].family!=F_RESULT||types[types[output].second].family!=F_CHANNEL_ERROR) return 0;
    Type value=types[output].first;
    if(op<=CH_DIRECT) return channel_element(a)&&types[value].family==F_CHANNEL_RX&&types[value].first==a;
    if(op==CH_CLOSE) return channel_end(family)&&value==TY_BOOLEAN;
    return family==(op==CH_SEND?F_CHANNEL_TX:F_CHANNEL_RX)&&value==(op==CH_RECEIVE||op==CH_RECOVER?types[a].first:TY_BOOLEAN);
}
static int file_handoff_types(CoreOp op,Type reader,Type receiver,Type output) {
    if(types[output].family!=F_RESULT||types[types[output].second].family!=F_FILE_ERROR) return 0;
    Family value=types[types[output].first].family;
    if(op==IR_FILE_RECEIVE) return value==F_FILE_RECEIVER;
    return op==IR_FILE_MOVE&&value==F_FILE_READER&&types[reader].family==F_FILE_READER&&types[receiver].family==F_FILE_RECEIVER;
}
static int file_instruction_types(CoreOp op,Type input,Type output) {
    if(input<=0||input>=type_count||output<=0||output>=type_count) return 0;
    if(op==IR_CHUNK_LENGTH) return types[input].family==F_FILE_CHUNK&&output==TY_INTEGER;
    if(op==IR_CHUNK_AT) return types[input].family==F_FILE_CHUNK&&types[output].family==F_OPTION&&types[output].first==TY_INTEGER;
    if(op==IR_FILE_CODE||op==IR_FILE_OS_CODE)
        return types[input].family==F_FILE_ERROR&&(op==IR_FILE_CODE?output==TY_TEXT:
               types[output].family==F_OPTION&&types[output].first==TY_INTEGER);
    Type value=types[output].first,error=types[output].second;
    if(types[output].family!=F_RESULT||types[error].family!=F_FILE_ERROR) return 0;
    if(op==IR_FILE_OPEN)
        return types[input].family==F_FILE_SOURCE&&types[value].family==F_FILE_READER&&file_close_wait_type(error);
    if(types[input].family!=F_FILE_READER||types[value].family!=F_OPTION) return 0;
    return (op==IR_FILE_BYTE&&types[value].first==TY_INTEGER)||((op==IR_FILE_CHUNK||op==IR_FILE_CHUNK_MAX)&&types[types[value].first].family==F_FILE_CHUNK);
}
static int array_instruction_types(Type input,int op,int offset,Type output) {
    if(op==ARR_FROM) {
        Type a=types[output].first;
        return types[input].family==F_LIST&&types[output].family==F_OPTION&&types[a].family==F_ARRAY&&types[a].first==types[input].first;
    }
    if(types[input].family!=F_ARRAY) return 0;
    Type item=types[input].first;
    if(op==ARR_GET) return (unsigned)offset<array_lengths[input]&&output==item;
    if(op==ARR_AT) return types[output].family==F_OPTION&&types[output].first==item;
    if(op==ARR_TO) return types[output].family==F_LIST&&types[output].first==item;
    return op==ARR_LENGTH&&output==TY_INTEGER;
}
static const char *const core_names[]={
    "step","constant","load","store","drop","unary","binary","short","call","return","jump",
    "branch","tag.branch","propagate","variant","payload.set","list","record","record.copy",
    "item.set","field.get","iter.init","iter.next","end","make.list","make.record","make.copy","make.variant","list.replace","array","task.start","task.wait","task.cancel","task.cancelled","task.scope","task.issues","task.reason","task.issue_id","task.child_failed","task.cleanup","task.is_cleanup","file.open_read","file.byte_at","file.error_code","file.os_code","file.receive_here","file.move_read","channel","file.read_chunk","file.chunk_length","file.chunk_at","file.read_chunk_max"
};
typedef struct {
    CoreOp op; Type type; int a,b,c,line; Node *source;
    const char *primitive; const Value *literal; int *arg_slots;
} CoreInst;
typedef struct { int width,cells[]; } FramePlan;
typedef struct {
    CoreInst *code; int count,capacity;
    int *labels,label_count,label_capacity;
    Type *locals,result; int slots,params,iterators,stack_size;
    unsigned calls_function:1,task_frames:7;
    int *init_blocks; uint32_t *init_masks;
    uint32_t *needed_slots;
    Node *source;
    FramePlan *plan;
} CoreFunction;
static size_t frame_plan_bytes(const CoreFunction *f) {
    return sizeof(FramePlan)+3*(size_t)f->slots*sizeof(int);
}
static int frame_width(const CoreFunction *f) { return f->plan?f->plan->width:f->slots; }
static int frame_cell(const CoreFunction *f,int k) { return f->plan?f->plan->cells[k]:k; }
typedef struct { int count; Type *fields; } CoreRecord;
static CoreFunction *core_functions;
static CoreRecord *core_records;
static int portable_core,loaded_obc,packed_constructors;
/* Source-only lookup for one diagnostic. PCs never become persistent IDs. */
static struct { Node *statement; int pc; Expr *read,*call,*launch; } read_location;

static void *core_grow(void *old,int count,int *capacity,size_t width) {
    int next=*capacity?*capacity*2:16;
    if((size_t)next>MEMORY_LIMIT/width) om_fail("E_RESOURCE","중간 표현의 메모리 한도를 넘었습니다.");
    void *data=om_alloc((size_t)next*width);
    if(count) memcpy(data,old,(size_t)count*width);
    *capacity=next; return data;
}
static int core_label(CoreFunction *f) {
    if(f->label_count==f->label_capacity)
        f->labels=core_grow(f->labels,f->label_count,&f->label_capacity,sizeof(*f->labels));
    f->labels[f->label_count]=-1; return f->label_count++;
}
static void core_mark(CoreFunction *f,int label) {
    if(f->labels[label]!=-1) om_fail("E_INTERNAL","중간 표현의 분기 위치가 중복됐습니다.");
    f->labels[label]=f->count;
}
static CoreInst *core_emit(CoreFunction *f,Node *n,int line,CoreOp op,Type type,int a,int b,int c) {
    if(f->count==f->capacity)
        f->code=core_grow(f->code,f->count,&f->capacity,sizeof(*f->code));
    CoreInst *i=&f->code[f->count++];
    *i=(CoreInst){.op=op,.type=type,.a=a,.b=b,.c=c,.line=line,.source=n};
    return i;
}
#ifdef OMNIS_BOOTSTRAP_EXPR
static void lower_expr(CoreFunction *f,Node *n,Expr *e);
#else
static void lower_expr(CoreFunction *f,Node *n,Expr *e) {
    int line=e->line;
    core_emit(f,n,line,IR_TICK,0,0,0,0);
    switch(e->kind) {
        case EX_VALUE: {
            Value *literal=om_alloc(sizeof(*literal)); *literal=e->value;
            CoreInst *i=core_emit(f,n,line,IR_CONST,e->type,0,0,0);
            i->literal=literal;
            if(portable_core) i->primitive=e->number_literal;
            break;
        }
        case EX_REF:
            if(n==read_location.statement&&f->count==read_location.pc) read_location.read=e;
            core_emit(f,n,line,IR_LOAD,e->type,e->slot,0,0); break;
        case EX_CHILD_FAILED:
            lower_expr(f,n,e->left); core_emit(f,n,line,IR_CHILD_FAILED,e->type,e->left->type,0,0); break;
        case EX_CHANNEL:
            if(e->left) lower_expr(f,n,e->left);
            if(e->right) lower_expr(f,n,e->right);
            core_emit(f,n,line,IR_CHANNEL,e->type,e->left?e->left->type:e->annotation,0,e->slot); break;
        case EX_FILE_RECEIVE: core_emit(f,n,line,IR_FILE_RECEIVE,e->type,0,0,0); break;
        case EX_FILE_MOVE:
            lower_expr(f,n,e->left); lower_expr(f,n,e->right);
            core_emit(f,n,line,IR_FILE_MOVE,e->type,e->left->type,e->right->type,0); break;
        case EX_FILE_CODE: case EX_FILE_OS_CODE:
            lower_expr(f,n,e->left);
            core_emit(f,n,line,e->kind==EX_FILE_CODE?IR_FILE_CODE:IR_FILE_OS_CODE,e->type,e->left->type,0,0); break;
        case EX_FILE_OPEN: case EX_FILE_BYTE:
            lower_expr(f,n,e->left);
            if(e->right) lower_expr(f,n,e->right);
            core_emit(f,n,line,e->kind==EX_FILE_OPEN?IR_FILE_OPEN:IR_FILE_BYTE,e->type,e->left->type,0,0);
            break;
        case EX_FILE_CHUNK: case EX_CHUNK_LENGTH: case EX_CHUNK_AT: {
            CoreOp op=e->kind==EX_FILE_CHUNK?IR_FILE_CHUNK:e->kind==EX_CHUNK_LENGTH?IR_CHUNK_LENGTH:IR_CHUNK_AT;
            lower_expr(f,n,e->left);
            if(e->right) lower_expr(f,n,e->right);
            if(e->elements) { lower_expr(f,n,e->elements); op=IR_FILE_CHUNK_MAX; }
            core_emit(f,n,line,op,e->type,e->left->type,0,0); break;
        }
        case EX_IS_CLEANUP: case EX_ISSUES: case EX_REASON: case EX_ISSUE_ID:
            lower_expr(f,n,e->left);
            core_emit(f,n,line,e->kind==EX_IS_CLEANUP?IR_IS_CLEANUP:e->kind==EX_ISSUES?IR_ISSUES:e->kind==EX_REASON?IR_REASON:IR_ISSUE_ID,e->type,e->left->type,0,0); break;
        case EX_WAIT: case EX_CANCEL: case EX_CANCELLED:
            lower_expr(f,n,e->left);
            core_emit(f,n,line,e->kind==EX_WAIT?IR_WAIT:e->kind==EX_CANCEL?IR_CANCEL:IR_CANCELLED,e->type,e->left->type,0,0); break;
        case EX_CLEANUP: case EX_SCOPE: case EX_START: case EX_CALL: {
            Expr *call=e->kind==EX_CALL?e:e->left;
            int *slots=call->argc?om_alloc((size_t)call->argc*sizeof(*slots)):NULL;
            for(int i=0;i<call->argc;++i) {
                lower_expr(f,n,call->arguments[i].value); slots[i]=call->arguments[i].slot;
            }
            if(e->right) lower_expr(f,n,e->right);
            if(n==read_location.statement&&f->count==read_location.pc) {
                if(e->kind==EX_CALL) read_location.call=e;
                if(e->kind==EX_START||e->kind==EX_SCOPE) read_location.launch=call;
            }
            core_emit(f,n,line,e->kind==EX_CLEANUP?IR_CLEANUP:e->kind==EX_SCOPE?IR_SCOPE:e->kind==EX_START?IR_START:IR_CALL,e->type,call->fn,call->argc,e->right!=NULL)->arg_slots=slots; break;
        }
        case EX_RECORD: case EX_COPY:
            if(e->kind==EX_COPY) {
                lower_expr(f,n,e->left);
                if(!e->argc) break;
            }
            if(packed_constructors) {
                int *slots=om_alloc((size_t)e->argc*sizeof(int));
                for(int k=0;k<e->argc;++k) { lower_expr(f,n,e->arguments[k].value); slots[k]=e->arguments[k].slot; }
                core_emit(f,n,line,e->kind==EX_COPY?IR_MAKE_COPY:IR_MAKE_RECORD,e->type,0,e->argc,0)->arg_slots=slots;
                break;
            }
            core_emit(f,n,line,e->kind==EX_COPY?IR_COPY:IR_RECORD,e->type,0,0,0);
            for(int i=0;i<e->argc;++i) {
                Argument arg=e->arguments[i]; lower_expr(f,n,arg.value);
                core_emit(f,n,line,IR_PUT,arg.site.declaration->declared,arg.slot,e->type,0);
            }
            break;
        case EX_LIST: {
            if(packed_constructors||types[e->type].family==F_ARRAY) {
                for(Expr *item=e->elements;item;item=item->next_element) lower_expr(f,n,item);
                core_emit(f,n,line,IR_MAKE_LIST,e->type,(int)e->length,0,0); break;
            }
            core_emit(f,n,line,IR_LIST,e->type,(int)e->length,0,0);
            int index=0;
            for(Expr *item=e->elements;item;item=item->next_element) {
                lower_expr(f,n,item); core_emit(f,n,line,IR_PUT,types[e->type].first,index++,e->type,0);
            }
            break;
        }
        case EX_VARIANT:
            if(packed_constructors) {
                if(e->left) lower_expr(f,n,e->left);
                core_emit(f,n,line,IR_MAKE_VARIANT,e->type,e->tag,0,0); break;
            }
            core_emit(f,n,line,IR_VARIANT,e->type,e->tag,0,0);
            if(e->left) {
                lower_expr(f,n,e->left);
                core_emit(f,n,line,IR_PAYLOAD,payload_type(e->type,e->tag),e->type,0,0);
            }
            break;
        case EX_PROPAGATE:
            lower_expr(f,n,e->left); core_emit(f,n,line,IR_PROPAGATE,e->left->type,0,0,0); break;
        case EX_FIELD:
            lower_expr(f,n,e->left); core_emit(f,n,line,IR_FIELD,e->type,e->left->type,e->slot,0); break;
        case EX_FIXED:
            lower_expr(f,n,e->left);
            if(e->right) {
                lower_expr(f,n,e->right);
                core_emit(f,n,line,IR_BINARY,e->type,e->left->type,e->right->type,EX_FIXED)->primitive=e->name;
            } else core_emit(f,n,line,IR_UNARY,e->type,e->left->type,EX_FIXED,0)->primitive=e->name;
            break;
        case EX_UNARY: case EX_LENGTH: case EX_TEXT_LENGTH: case EX_TEXT_JOIN: case EX_TEXT_DECODE:
            lower_expr(f,n,e->left);
            core_emit(f,n,line,IR_UNARY,e->type,e->left->type,e->kind,0)->primitive=
                e->kind==EX_LENGTH?"length":e->name;
            break;
        case EX_ARRAY_OP:
            lower_expr(f,n,e->left);
            if(e->slot==ARR_AT) lower_expr(f,n,e->right);
            else if(e->slot==ARR_GET) core_emit(f,n,e->right->line,IR_TICK,0,0,0,0);
            core_emit(f,n,line,IR_ARRAY_OP,e->type,e->left->type,e->slot,(int)e->length);
            break;
        case EX_REPLACE:
            lower_expr(f,n,e->left);
            lower_expr(f,n,e->right);
            lower_expr(f,n,e->elements);
            core_emit(f,n,line,IR_LIST_REPLACE,e->type,0,0,0);
            break;
        case EX_BINARY: case EX_TEXT_AT: case EX_STRUCTURE_EQUAL: case EX_AT: case EX_APPEND: {
            lower_expr(f,n,e->left);
            int done=-1;
            if(e->kind==EX_BINARY&&(equal(e->name,"and")||equal(e->name,"or"))) {
                done=core_label(f); core_emit(f,n,line,IR_SHORT,e->type,equal(e->name,"or"),done,0);
            }
            lower_expr(f,n,e->right);
            core_emit(f,n,line,IR_BINARY,e->type,e->left->type,e->right->type,e->kind)->primitive=
                (e->kind==EX_BINARY||e->kind==EX_TEXT_AT)?e->name:e->kind==EX_AT?"at":e->kind==EX_APPEND?"append":"structural_equal";
            if(done>=0) core_mark(f,done);
            break;
        }
    }
}
#endif
#ifdef OMNIS_BOOTSTRAP_FLOW
static void lower_omnis_body(CoreFunction *f,Node *n);
#else
typedef struct CoreLoop CoreLoop;
struct CoreLoop { Node *node; int again,done; CoreLoop *outer; };
static void lower_body(CoreFunction *f,Node *n,CoreLoop *loop);
static void lower_cases(CoreFunction *f,Node *n,CaseTree *tree,Type t,int done,CoreLoop *loop) {
    if(tree->branch) {
        Node *b=tree->branch;
        if(b->name) {
            f->locals[b->slot]=b->binding_type;
            core_emit(f,b,b->line,IR_STORE,b->binding_type,b->slot,0,0);
        } else core_emit(f,b,b->line,IR_DROP,0,0,0,0);
        lower_body(f,b->child,loop); core_emit(f,n,n->line,IR_JUMP,0,done,0,0);
        return;
    }
    int left=core_label(f),right=core_label(f);
    core_emit(f,n,n->line,IR_TAG_BRANCH,t,left,right,0);
    core_mark(f,left); lower_cases(f,n,tree->side[0],types[t].first,done,loop);
    core_mark(f,right); lower_cases(f,n,tree->side[1],types[t].second,done,loop);
}
static void lower_body(CoreFunction *f,Node *n,CoreLoop *loop) {
    for(;n;n=n->next) {
        core_emit(f,n,n->line,IR_TICK,0,0,0,0);
        if(n->binding_type) f->locals[n->slot]=n->binding_type;
        switch(n->kind) {
            case K_CONST: case K_VAR: case K_SET:
                lower_expr(f,n,n->expr); core_emit(f,n,n->line,IR_STORE,f->locals[n->slot],n->slot,0,0); break;
            case K_CALL:
                lower_expr(f,n,n->expr); core_emit(f,n,n->line,IR_DROP,0,0,0,0); break;
            case K_RETURN:
                lower_expr(f,n,n->expr); core_emit(f,n,n->expr->line,IR_RETURN,f->result,0,0,0); break;
            case K_BREAK: case K_CONTINUE: {
                CoreLoop *target=loop;
                while(target && target->node!=n->target_site.declaration) target=target->outer;
                if(!target) om_fail("E_INTERNAL","변환할 반복 대상을 찾을 수 없습니다.");
                core_emit(f,n,n->line,IR_JUMP,0,n->kind==K_BREAK?target->done:target->again,0,0); break;
            }
            case K_LOOP: {
                CoreLoop current={n,core_label(f),core_label(f),loop};
                int iterator=-1;
                if(n->mode==LOOP_EACH||n->mode==LOOP_TIMES) {
                    iterator=f->iterators++;
                    lower_expr(f,n,n->expr); core_emit(f,n,n->expr->line,IR_ITER_INIT,n->expr->type,iterator,0,0);
                }
                core_mark(f,current.again); core_emit(f,n,n->line,IR_TICK,0,0,0,0);
                if(iterator>=0) core_emit(f,n,n->line,IR_ITER_NEXT,n->expr->type,iterator,
                                         n->mode==LOOP_EACH?n->slot:-1,current.done);
                else if(n->mode==LOOP_WHILE) {
                    int body=core_label(f); lower_expr(f,n,n->expr);
                    core_emit(f,n,n->line,IR_BRANCH,TY_BOOLEAN,current.done,body,current.done); core_mark(f,body);
                }
                lower_body(f,n->child,&current); core_emit(f,n,n->line,IR_JUMP,0,current.again,0,0);
                core_mark(f,current.done); break;
            }
            case K_IF: {
                int done=core_label(f),labels[3]={done,done,done};
                for(Node *b=n->child;b;b=b->next) labels[b->kind==K_THEN?1:b->kind==K_ELSE?0:2]=core_label(f);
                lower_expr(f,n,n->expr);
                core_emit(f,n,n->line,IR_BRANCH,n->expr->type,labels[0],labels[1],labels[2]);
                for(Node *b=n->child;b;b=b->next) {
                    core_mark(f,labels[b->kind==K_THEN?1:b->kind==K_ELSE?0:2]);
                    lower_body(f,b->child,loop); core_emit(f,n,n->line,IR_JUMP,0,done,0,0);
                }
                core_mark(f,done); break;
            }
            case K_MATCH: {
                int done=core_label(f); lower_expr(f,n,n->expr);
                lower_cases(f,n,n->cases,n->expr->type,done,loop); core_mark(f,done); break;
            }
            default: om_fail("E_INTERNAL","중간 표현으로 변환할 수 없는 문장입니다.");
        }
    }
}
#endif
static int core_address(CoreFunction *f,int label) {
    if(label<0||label>=f->label_count||f->labels[label]<0||f->labels[label]>=f->count)
        om_fail("E_INTERNAL","분기 위치가 함수 범위를 벗어났습니다.");
    return f->labels[label];
}
static void verify_core(CoreFunction *f);
static int core_function_count;
static void lower_function(int j) {
    Function *src=&functions[j]; CoreFunction *f=&core_functions[j];
    f->slots=src->slots; f->params=src->params; f->result=src->result;
    f->locals=om_alloc((size_t)f->slots*sizeof(Type));
    for(int p=0;p<f->params;++p) f->locals[p]=src->inputs[p]->declared;
#ifdef OMNIS_BOOTSTRAP_FLOW
    lower_omnis_body(f,body_start(src));
#else
    lower_body(f,body_start(src),NULL);
#endif
    core_emit(f,src->node,src->node->line,IR_END,0,0,0,0);
    /* Older images use distinct slots for every loop. When that numbering
       cannot be encoded, only lexically nested loops need distinct slots.
       INIT replaces every field. NEXT always belongs to the same source loop. */
    if(f->iterators>MAX_NODES) {
        f->iterators=0;
        for(int k=0;k<f->count;++k) {
            CoreInst *i=&f->code[k];
            if(i->op!=IR_ITER_INIT&&i->op!=IR_ITER_NEXT) continue;
            Node *n=i->source;
            if(!n||n->kind!=K_LOOP||n->depth<2||n->depth>OM_PATH_DEPTH)
                om_fail("E_INTERNAL","반복 명령과 원문 위치가 일치하지 않습니다.");
            i->a=n->depth-2;
            if(f->iterators<=i->a) f->iterators=i->a+1;
        }
    }
    for(int k=0;k<f->count;++k) {
        CoreInst *i=&f->code[k];
        if(i->op==IR_JUMP||i->op==IR_BRANCH||i->op==IR_TAG_BRANCH) i->a=core_address(f,i->a);
        if(i->op==IR_SHORT||i->op==IR_BRANCH||i->op==IR_TAG_BRANCH) i->b=core_address(f,i->b);
        if(i->op==IR_BRANCH||i->op==IR_ITER_NEXT) i->c=core_address(f,i->c);
    }
}
#include "core_revisions.inc"
/* Queue before visiting callees, including both sides of conditionals.
   A recursive component therefore contributes each body only once. */
static void core_enqueue(int j,int *queue) {
    if(core_functions[j].source) return;
    core_functions[j].source=functions[j].node;
    queue[core_function_count++]=j;
}
#if defined(OMNIS_PORTABLE) && defined(OMNIS_BOOTSTRAP_NATIVE)
static void layout_roots(int *queue);
static void layout_discovered(int from,CoreInst *instruction);
static void instruction_load(void);
static void instruction_follow(int from,int *queue);
#endif
static void compile_core_roots(int entry,const int *roots,int count) {
    /* The scheduler charges instructions and can yield between them. Both
       entry paths must construct task-visible values in the same order. */
    packed_constructors=portable_core||task_program();
    core_functions=om_alloc((size_t)function_count*sizeof(*core_functions));
    core_records=om_alloc((size_t)type_count*sizeof(*core_records));
    for(Type t=FIRST_COMPOUND;t<type_count;++t) if(types[t].family==F_RECORD) {
        Node *n=record_decls[t]; CoreRecord *r=&core_records[t];
        r->count=n->slot; r->fields=om_alloc((size_t)r->count*sizeof(Type));
        for(Node *c=n->child;c;c=c->next) r->fields[c->slot]=c->declared;
    }
    int *queue=om_alloc((size_t)function_count*sizeof(*queue));
    core_function_count=0;
#if defined(OMNIS_PORTABLE) && defined(OMNIS_BOOTSTRAP_NATIVE)
    int planned=entry<0 && portable_core && om_instructions_ready();
    if(planned) instruction_load();
    if(entry<0 && portable_core && om_layout_ready()) layout_roots(queue);
    else
#endif
    if(entry<0) for(int j=0;j<function_count;++j) {
#ifndef OMNIS_FULL_LINK
        /* Root every local declaration and every imported public contract.
           The ordinary call queue discovers required internal functions. */
        Node *root=functions[j].node;
        if(root->unit&&(!root->alias||root->visibility!=S_PUBLIC)) continue;
#endif
        core_enqueue(j,queue);
    }
    else core_enqueue(entry,queue);
    for(int i=0;i<count;i++) core_enqueue(roots[i],queue);
    for(int k=0;k<core_function_count;++k) {
        int j=queue[k]; CoreFunction *f=&core_functions[j];
        if(revision_cache) revision_function(revision_cache,j);
        else { lower_function(j); verify_core(f); }
#if defined(OMNIS_PORTABLE) && defined(OMNIS_BOOTSTRAP_NATIVE)
        if(planned) { instruction_follow(j,queue);continue; }
#endif
        for(int pc=0;pc<f->count;++pc)
            if(core_calls_function(f->code[pc].op)) {
#if defined(OMNIS_PORTABLE) && defined(OMNIS_BOOTSTRAP_NATIVE)
                if(!core_functions[f->code[pc].a].source) layout_discovered(j,f->code+pc);
#endif
                core_enqueue(f->code[pc].a,queue);
            }
    }
}

static void compile_core(int entry) { compile_core_roots(entry,NULL,0); }
