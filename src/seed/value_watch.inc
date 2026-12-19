/* Observe one checked function slot. Only the diagnostic stream carries
   bookkeeping, so frame allocation and the language's resource budgets use
   the same layout with the watch enabled or disabled. */
static int watch_function=-1,watch_slot;
static unsigned watch_reads,watch_writes;
static unsigned char *watch_offsets;
static int trace_node(Node *n);

/* The watched value must supply the offset, never the chunk length.
   Walk back across a straight-line maximum expression only. A branch
   into that expression or an unfamiliar operation invalidates the proof. */
static int watch_offset_load(CoreFunction *f,int pc) {
    Node *site=f->code[pc].source;
    int need=f->code[pc].op==IR_FILE_CHUNK_MAX;
    /* A step charges the execution budget but leaves the stack untouched.
       The leading step of the limit follows the offset load itself. */
    while(need>0||(pc>0&&f->code[pc-1].op==IR_TICK)) {
        if(pc<=0||watch_offsets[pc]==2) return 0;
        CoreInst *i=&f->code[--pc];
        switch(i->op) {
            case IR_CONST: case IR_LOAD: --need; break;
            case IR_TICK: case IR_UNARY: case IR_FIELD: break;
            case IR_BINARY: ++need; break;
            case IR_CALL: need+=i->b-1; break;
            default: return 0;
        }
    }
    if(pc<=0||watch_offsets[pc]==2) return 0;
    CoreInst *load=&f->code[pc-1];
    return load->op==IR_LOAD&&load->a==watch_slot&&load->source==site;
}
static void watch_file_offsets(void) {
    CoreFunction *f=&core_functions[watch_function];
    if(!f->count||f->locals[watch_slot]!=TY_INTEGER) return;
    for(int pc=0;pc<f->count;++pc) {
        CoreOp op=f->code[pc].op;
        if(op!=IR_FILE_BYTE&&op!=IR_FILE_CHUNK&&op!=IR_FILE_CHUNK_MAX) continue;
        watch_offsets=calloc((size_t)f->count,1);
        if(!watch_offsets) om_fail("E_RESOURCE","관찰할 읽기 위치 표를 만들 수 없습니다.");
        break;
    }
    if(!watch_offsets) return;
    for(int pc=0;pc<f->count;++pc) {
        CoreInst *i=&f->code[pc];
        if(i->op==IR_BRANCH||i->op==IR_TAG_BRANCH||i->op==IR_JUMP) watch_offsets[i->a]=2;
        if(i->op==IR_BRANCH||i->op==IR_TAG_BRANCH||i->op==IR_SHORT) watch_offsets[i->b]=2;
        if(i->op==IR_BRANCH||i->op==IR_ITER_NEXT) watch_offsets[i->c]=2;
    }
    for(int pc=f->count-1;pc>=0;--pc) {
        CoreOp op=f->code[pc].op;
        watch_offsets[pc]=(op==IR_FILE_BYTE||op==IR_FILE_CHUNK||op==IR_FILE_CHUNK_MAX)
                          &&watch_offset_load(f,pc);
    }
}

static void watch_enter(CoreMachine *m,Node *site,int pc,unsigned caller,int caller_depth) {
    int origin=trace_node(site);
    printf("{\"event\":\"enter\",\"actor\":%u,\"depth\":%d,\"site\":%d",m->serial,m->depth,origin);
    if(pc>=0) printf(",\"pc\":%d,\"caller\":%u,\"callerDepth\":%d",pc,caller,caller_depth);
    puts("}");
    if(watch_slot<core_functions[watch_function].params) ++watch_writes;
}
static void watch_access(CoreMachine *m,CoreInst *inst,int pc,const char *kind) {
    int site=trace_node(inst->source);
    if(inst->op==IR_LOAD) ++watch_reads; else ++watch_writes;
    printf("{\"event\":\"%s\",\"actor\":%u,\"depth\":%d,\"site\":%d,\"pc\":%d}\n",
           kind,m->serial,m->depth,site,pc);
}
