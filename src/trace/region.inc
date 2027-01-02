/* Preflight is over the verified instructions in the actual image. The
   source effect graph cannot see frame sizes or numeric promotion. Even
   untaken branches count. Never infer safety from a successful sample. */
enum {
    RG_STORAGE,RG_NUMBER,RG_COMPARE,RG_WAIT,RG_IO,RG_TASK,RG_CHANNEL,
    RG_RECURSION,RG_DEPTH,RG_UNSUPPORTED,RG_IMAGE,RG_SUPPLIED,RG_COUNT,RG_OK=-1
};
static const char *const om_region_reason[RG_COUNT]={
    "storage","number","comparison","wait","file","task","channel",
    "recursion","depth","unsupported","batchEffects","batchInputs"
};
static const char *const om_region_explain[RG_COUNT]={
    "값을 담을 공간을 새로 확보할 수 있습니다.",
    "정확한 수가 커지면 추가 공간이 필요합니다.",
    "비교 과정의 추가 공간 사용을 배제할 수 없습니다.",
    "작업 결과를 기다릴 수 있습니다.",
    "파일이나 외부 자원을 다룹니다.",
    "작업 생성이나 일정 관리가 필요합니다.",
    "통신 연결에서 공간을 쓰거나 기다릴 수 있습니다.",
    "재귀 호출의 공간 상한을 확인할 수 없습니다.",
    "호출 경로가 실행기의 깊이 한도를 넘습니다.",
    "아직 공간 사용을 판정할 수 없는 명령입니다.",
    "묶음 검산은 작업·외부 자원이 있는 실행 파일을 받지 않습니다.",
    "묶음 검산의 일반 입력으로 파일 조각·오류를 공급할 수 없습니다."
};

static int om_region_element(Type t) {
    /* some_item uses an inline value unless the item already carries a tag. */
    switch(types[t].family) {
        case F_PLAIN: case F_RECORD: case F_LIST: case F_ARRAY: return RG_OK;
        default: return RG_STORAGE;
    }
}
static int om_region_operation(const CoreInst *i) {
    switch(i->op) {
        case IR_TICK: case IR_CONST: case IR_LOAD: case IR_STORE: case IR_DROP:
        case IR_SHORT: case IR_CALL: case IR_RETURN: case IR_JUMP: case IR_BRANCH:
        case IR_TAG_BRANCH: case IR_PROPAGATE: case IR_FIELD: case IR_END: return RG_OK;
        case IR_ITER_INIT: case IR_ITER_NEXT:
            return types[i->type].family==F_FILE_CHUNK?RG_UNSUPPORTED:RG_OK;
        case IR_UNARY:
            switch(i->b) {
                case EX_FIXED: case EX_UNARY: case EX_LENGTH: case EX_TEXT_LENGTH: return RG_OK;
                case EX_TEXT_JOIN: case EX_TEXT_DECODE: case EX_TEXT_NUMBER: return RG_STORAGE;
                default: return RG_UNSUPPORTED;
            }
        case IR_BINARY:
            switch(i->c) {
                case EX_FIXED: case EX_TEXT_AT: return RG_OK;
                case EX_AT: return om_region_element(types[i->a].first);
                case EX_APPEND: case EX_TEXT_FIND: return RG_STORAGE;
                case EX_STRUCTURE_EQUAL: return RG_COMPARE;
                case EX_BINARY:
                    if(fixed(i->a) || bit_width(i->a) || truth_type(i->a) || i->a==TY_TEXT)
                        return RG_OK;
                    if(precedence(i->primitive)==30)
                        return i->a==TY_INTEGER && i->b==TY_INTEGER ? RG_OK : RG_COMPARE;
                    return numeric(i->a)?RG_NUMBER:RG_UNSUPPORTED;
                default: return RG_UNSUPPORTED;
            }
        case IR_ARRAY_OP:
            switch(i->b) {
                case ARR_TO: return types[i->a].family==F_FILE_CHUNK?RG_STORAGE:RG_OK;
                case ARR_GET: case ARR_FROM: case ARR_LENGTH: return RG_OK;
                case ARR_AT: return om_region_element(types[i->a].first);
                default: return RG_UNSUPPORTED;
            }
        case IR_MAKE_LIST: return i->a?RG_STORAGE:RG_OK;
        case IR_MAKE_VARIANT: return payload_type(i->type,i->a)?RG_STORAGE:RG_OK;
        case IR_MAKE_RECORD: case IR_MAKE_COPY: case IR_LIST_REPLACE: case IR_TEXT_TAKE: case IR_TEXT_REPLACE: return RG_STORAGE;
        case IR_START: case IR_SCOPE: case IR_CLEANUP: case IR_CANCEL: case IR_CANCELLED:
        case IR_ISSUES: case IR_REASON: case IR_ISSUE_ID: case IR_CHILD_FAILED:
        case IR_IS_CLEANUP: return RG_TASK;
        case IR_WAIT: return RG_WAIT;
        case IR_CHANNEL: return RG_CHANNEL;
        /* Value-only operations still need their own storage proof. */
        default: return core_effect(i->op)==IMAGE_NEEDS_GRANT?RG_IO:RG_UNSUPPORTED;
    }
}

#include "region_output.inc"
typedef struct {
    int16_t state, output_input;
    int header;
    OmRegionArrayCost arrays;
    int next, parent, via;
    uint64_t depths;
} OmRegionNode;
typedef struct { int count, fn, pc; } OmRegionFinding;
typedef struct {
    OmRegionSpace space;
    OmRegionNode *nodes;
    int *order,*stack;
    int scanned, instructions, backward, blocked, outputs, arrays, scaled;
    OmRegionFinding findings[RG_COUNT];
} OmRegionPlan;
static void om_region_note(OmRegionPlan *plan,int reason,int fn,int pc) {
    if(reason==RG_OK) return;
    OmRegionFinding *item=plan->findings+reason;
    if(!item->count++) { item->fn=fn; item->pc=pc; }
    plan->blocked=1;
}
static int om_region_backward(const CoreInst *i,int pc) {
    int to[3],n=obc_destinations(i,to);
    for(int k=0;k<n;++k) if(to[k]<=pc) return 1;
    return 0;
}
static int om_region_constructs_array(const CoreInst *i) {
    return i->op==IR_MAKE_LIST && i->a && types[i->type].family==F_ARRAY;
}
/* Iterative postorder. A diamond is visited once, a cycle is rejected,
   and a path longer than the host call limit cannot exhaust the C stack. */
static void om_region_visit(OmRegionPlan *p,int root) {
    OmRegionNode *start=p->nodes+root;
    start->depths|=1;
    if(start->state) return;
    start->parent=-1;
    start->state=1;
    int top=0;
    p->stack[0]=root;
    while(top>=0) {
        int fn=p->stack[top];
        OmRegionNode *slot=p->nodes+fn;
        const CoreFunction *f=core_functions+fn;
        if(slot->next==f->count) {
            slot->state=2;
            p->order[p->scanned++]=fn;
            --top;
            continue;
        }
        int pc=slot->next++;
        const CoreInst *i=f->code+pc;
        ++p->instructions;
        p->backward+=om_region_backward(i,pc);
        if(om_region_constructs_array(i)) p->arrays=1;
        else if(!(slot->output_input && i->op==IR_BINARY && i->c==EX_APPEND))
            om_region_note(p,om_region_operation(i),fn,pc);
        if(!core_calls_function(i->op)) continue;
        OmRegionNode *to=p->nodes+i->a;
        /* A callee could run repeatedly while another prefix is live. */
        if(to->output_input) om_region_note(p,RG_STORAGE,fn,pc);
        if(to->state==1) om_region_note(p,RG_RECURSION,fn,pc);
        if(to->state) continue;
        to->state=1;
        to->parent=fn;
        to->via=pc;
        p->stack[++top]=i->a;
    }
}
/* Each call reuses the same pool. Maximise whole cases, never a cross
   product of independent maxima for fixed cost, item cost and length. */
static void om_region_size_arrays(OmRegionSpace *s,OmRegionArrayCost cost,unsigned length) {
    size_t n=om_region_array_limit(cost,length);
    if(n && sizeof(Allocation)+n>s->array_bytes) s->array_bytes=sizeof(Allocation)+n;
}
/* A caller can keep every earlier return. Sum successive constructions
   and calls, taking the maximum across alternative forward paths. A jump
   back normally rules out positive costs in its span. The single proved
   traversal is different: split at its header and exit, charge one path
   through the body per input and the surrounding code once. */
static void om_region_bound_arrays(OmRegionPlan *p) {
    for(int k=0;k<p->scanned;++k) {
        int fn=p->order[k];
        CoreFunction *f=core_functions+fn;
        OmRegionNode *node=p->nodes+fn;
        int header=node->output_input?node->header:-1;
        int exit=header<0?0:f->code[header].c;
        Allocation *base=allocations;
        size_t before=allocated;
        int *need=om_alloc((size_t)f->count*sizeof(int));
        int repeat=f->count,peak=0;
        for(int pc=f->count;pc--;) {
            const CoreInst *i=f->code+pc;
            int to[3],n=chunk_successors(f,pc,to),after=0;
            for(int j=0;j<n;++j) {
                if(pc==header && to[j]!=exit) continue;
                if(pc>header && pc<exit && (to[j]<=header || to[j]==exit)) continue;
                if(to[j]<=pc) {
                    if(to[j]<repeat) repeat=to[j];
                } else if(need[to[j]]>after) after=need[to[j]];
            }
            size_t add=0;
            if(om_region_constructs_array(i)) add=om_region_array_bytes((unsigned)i->a);
            else if(i->op==IR_CALL) add=p->nodes[i->a].arrays.fixed;
            if(pc>=repeat) after=peak;
            if((pc>=repeat && add) || add>OM_MEMORY_MAX-sizeof(Allocation)-(size_t)after) {
                /* No reservation will run. Keep scanning for other blocked
                   sites and retain the earliest instruction in this body. */
                om_region_note(p,RG_STORAGE,fn,pc);
                OmRegionFinding *first=&p->findings[RG_STORAGE];
                if(first->fn==fn && first->pc>pc) first->pc=pc;
                add=0;
            }
            need[pc]=after+(int)add;
            if(need[pc]>peak) peak=need[pc];
        }
        node->arrays.fixed=(unsigned)need[0];
        if(header>=0) {
            node->arrays.per_item=(unsigned)need[header+1];
            p->scaled+=node->arrays.per_item!=0;
        }
        if(node->depths&1) om_region_size_arrays(&p->space,node->arrays,0);
        release_since(base,before);
    }
}
static void om_region_plan(OmRegionPlan *p,const int *entries,int count) {
    _Static_assert(MAX_DEPTH==64,"update the depth set");
    core_require(uses_obc(task_run) && count>0);
    size_t n=(size_t)function_count;
    p->nodes=om_alloc(n*sizeof(*p->nodes));
    p->order=om_alloc(n*sizeof(int));
    p->stack=om_alloc(n*sizeof(int));
    for(int k=0;k<count;++k) {
        OmRegionNode *root=p->nodes+entries[k];
        if(!root->state) {
            /* Mark duplicate entries before traversing the call graph. */
            root->output_input=(int16_t)om_region_output_input(core_functions+entries[k],&root->header);
            p->outputs+=root->output_input!=0;
            root->state=-1;
        }
    }
    for(int k=0;k<count;++k) p->nodes[entries[k]].state=0;
    for(int k=0;k<count;++k) om_region_visit(p,entries[k]);
    unsigned effects=image_effects(NULL);
    if(effects!=IMAGE_DATA) om_region_note(p,effects==IMAGE_SUPPLIED?RG_SUPPLIED:RG_IMAGE,-1,-1);
    if(p->findings[RG_RECURSION].count) return;
    if(p->arrays) om_region_bound_arrays(p);
    /* Reverse postorder propagates every possible depth from every root.
       At the same depth only one callee is live. Maxima for value slots
       and iterator state can come from different functions. */
    OmRegionSpace *s=&p->space;
    for(int k=p->scanned;k--;) {
        int fn=p->order[k];
        const CoreFunction *f=core_functions+fn;
        uint64_t mask=p->nodes[fn].depths;
#ifdef OM_WIDE_LOCALS
        int values=frame_width(f)+f->stack_size+1;
#else
        int values=f->slots+f->stack_size+1;
#endif
        for(int d=0;d<MAX_DEPTH;++d) if(mask&(UINT64_C(1)<<d)) {
            if(s->depth<d+1) s->depth=d+1;
            if(s->values[d]<values) s->values[d]=values;
            if(s->loops[d]<f->iterators) s->loops[d]=f->iterators;
        }
        for(int pc=0;pc<f->count;++pc) {
            const CoreInst *i=f->code+pc;
            if(!core_calls_function(i->op)) continue;
            if(mask>>63) om_region_note(p,RG_DEPTH,fn,pc);
            p->nodes[i->a].depths|=mask<<1;
        }
    }
    for(int d=0;d<s->depth;++d) {
        s->bytes+=sizeof(Allocation)+(size_t)s->values[d]*sizeof(Value);
        if(s->loops[d]) s->bytes+=sizeof(Allocation)+(size_t)s->loops[d]*sizeof(CoreIterator);
    }
}
static void om_region_require(const OmRegionPlan *p) {
    for(int k=0;k<RG_COUNT;++k) {
        const OmRegionFinding *w=&p->findings[k];
        if(!w->count) continue;
        const char *name="";
        if(w->fn>=0) {
            const CoreInst *i=core_functions[w->fn].code+w->pc;
            instruction_location(i);
            name=functions[w->fn].name;
        }
        om_fail("E_REGION","%s [%s] %s",name,om_region_reason[k],om_region_explain[k]);
    }
}
static void om_region_summary(Buffer *out,const OmRegionPlan *p) {
    char text[256];
    snprintf(text,sizeof(text),"{\"format\":\"omnis-region/1\",\"eligible\":%s,"
             "\"functions\":%d,\"instructions\":%d,\"backwardBranches\":%d",
             p->blocked?"false":"true",p->scanned,p->instructions,p->backward);
    append(out,text);
    if(!p->blocked) {
        snprintf(text,sizeof(text),",\"maxDepth\":%d,\"frameBytes\":%zu",p->space.depth,p->space.bytes);
        append(out,text);
        if(p->scaled) {
            snprintf(text,sizeof(text),",\"arrayBoundEntries\":%d,\"arrayHeaderBytes\":%zu",
                     p->scaled,sizeof(Allocation));
            append(out,text);
        }
        if(p->space.array_bytes) {
            snprintf(text,sizeof(text),",\"arrayBytes\":%zu",p->space.array_bytes);
            append(out,text);
        }
        if(p->outputs) {
            snprintf(text,sizeof(text),",\"outputEntries\":%d,\"outputHeaderBytes\":%zu",
                     p->outputs,sizeof(Allocation)+sizeof(ListStorage));
            append(out,text);
        }
    }
}
static void om_region_report(Buffer *out,OmRegionPlan *p,int fn,const char *hash) {
    om_region_summary(out,p);
    append(out,",\"imageSha256\":"); json_string(out,hash);
    append(out,",\"entry\":"); tf_location(out,fn,-1);
    if(p->nodes[fn].output_input) {
        if(!p->blocked && p->nodes[fn].arrays.per_item) {
            append(out,",\"arrayBytesPerItem\":");
            integer_text(out,(int)p->nodes[fn].arrays.per_item);
        }
        append(out,",\"outputBoundByInput\":");
        integer_text(out,p->nodes[fn].output_input);
        append(out,",\"outputItemBytes\":");
        integer_text(out,(int)om_region_cell_bytes(core_functions[fn].result));
    }
    append(out,",\"findings\":[");
    int emitted=0;
    for(int k=0;k<RG_COUNT;++k) {
        OmRegionFinding *w=&p->findings[k];
        if(!w->count) continue;
        if(emitted++) append(out,",");
        append(out,"{\"reason\":"); json_string(out,om_region_reason[k]);
        append(out,",\"detail\":"); json_string(out,om_region_explain[k]);
        if(w->fn<0) { append(out,",\"scope\":\"image\"}"); continue; }
        const CoreInst *op=core_functions[w->fn].code+w->pc;
        append(out,",\"sites\":"); integer_text(out,w->count);
        append(out,",\"operation\":"); json_string(out,core_names[op->op]);
        if(op->op==IR_BINARY || op->op==IR_UNARY) {
            append(out,",\"operator\":"); json_string(out,op->primitive);
        }
        if(op->op==IR_CHANNEL) {
            append(out,",\"channel\":"); json_string(out,channel_ops[op->c]);
        }
        if(core_calls_function(op->op)) {
            append(out,",\"callee\":"); tf_location(out,op->a,-1);
        }
        append(out,",\"line\":"); integer_text(out,op->line);
        append(out,",\"route\":[");
        int length=0;
        for(int at=w->fn;p->nodes[at].parent>=0;at=p->nodes[at].parent)
            p->stack[length++]=at;
        while(length) {
            OmRegionNode *step=p->nodes+p->stack[--length];
            tf_location(out,step->parent,step->via);
            append(out,",");
        }
        tf_location(out,w->fn,w->pc);
        append(out,"]}");
    }
    append(out,"]}");
}
static const char *om_region_load(const wchar_t *file,const wchar_t *expect) {
    const char *path=utf8(file);
    tool_document_location(path);
    size_t size;
    const char *image=read_file_bytes(path,ONS_LIMIT,&size);
    const char *hash=revision_hash(image,size);
    if(expect && !equal(hash,utf8(expect))) om_fail("E_EXPECT","검사할 실행 파일의 지문이 다릅니다.");
    open_standalone_checker(NULL,NULL);
    load_obc(image,size);
    return hash;
}
static int om_region_inspect(int argc,wchar_t **argv) {
    SetConsoleOutputCP(CP_UTF8);
    atexit(cleanup);
    if((argc!=4 && !(argc==6 && !wcscmp(argv[4],L"--expect"))) ||
       !*argv[3] || !wcsncmp(argv[3],L"--",2))
        om_fail("E_ARGUMENT","omnis inspect-region 실행파일.obc 함수 [--expect 파일지문]");
    const char *hash=om_region_load(argv[2],argc==6?argv[5]:NULL);
    int fn=find_callable(utf8(argv[3]));
    OmRegionPlan plan={0};
    om_region_plan(&plan,&fn,1);
    Buffer out={0};
    om_region_report(&out,&plan,fn,hash);
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","계산 구간 검사 결과를 출력할 수 없습니다.");
    return 0;
}
static Buffer om_region_build(Buffer image,const char *source_path,int count,char **names) {
    /* Decode the bytes about to be published, not a pre-link function list. */
    reset_document();
    prepare_commands=NULL;
    active_lock=NULL;
    core_function_count=0;
    obc_proof_work=steps=0;
    tool_document_location(source_path);
    load_obc(image.data,image.length);
    int *entries=om_alloc((size_t)count*sizeof(int));
    for(int k=0;k<count;++k) entries[k]=find_callable(names[k]);
    OmRegionPlan plan={0};
    om_region_plan(&plan,entries,count);
    om_region_require(&plan);
    Buffer report={0};
    om_region_summary(&report,&plan);
    append(&report,",\"imageSha256\":"); json_string(&report,revision_hash(image.data,image.length));
    append(&report,",\"entries\":[");
    for(int k=0;k<count;++k) {
        if(k) append(&report,",");
        tf_location(&report,entries[k],-1);
    }
    append(&report,"]}");
    return report;
}
