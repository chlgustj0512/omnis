/* Observe one checked function slot. Only the diagnostic stream carries
   bookkeeping, so frame allocation and the language's resource budgets use
   the same layout with the watch enabled or disabled. */
static int watch_function=-1,watch_slot;
static unsigned watch_reads,watch_writes;
static unsigned char *watch_offsets;
static int trace_node(Node *n);

/* Mark file instructions whose only possible predecessor loads the offset
   directly from the watched slot. A parked chunk retries with the exact same
   operand stack. This works on checked old bytecode too, without its AST. */
static void watch_file_offsets(void) {
    CoreFunction *f=&core_functions[watch_function];
    if(!f->count||f->locals[watch_slot]!=TY_INTEGER) return;
    for(int pc=1;pc<f->count;++pc) {
        CoreInst *i=&f->code[pc],*load=i-1;
        if((i->op==IR_FILE_BYTE||i->op==IR_FILE_CHUNK)&&load->op==IR_LOAD&&load->a==watch_slot
           &&load->source==i->source) {
            if(!watch_offsets) {
                watch_offsets=calloc((size_t)f->count,1);
                if(!watch_offsets) om_fail("E_RESOURCE","관찰할 읽기 위치 표를 만들 수 없습니다.");
            }
            watch_offsets[pc]=1;
        }
    }
    if(!watch_offsets) return;
    for(int pc=0;pc<f->count;++pc) {
        CoreInst *i=&f->code[pc];
        if(i->op==IR_BRANCH||i->op==IR_TAG_BRANCH||i->op==IR_JUMP) watch_offsets[i->a]=0;
        if(i->op==IR_BRANCH||i->op==IR_TAG_BRANCH||i->op==IR_SHORT) watch_offsets[i->b]=0;
        if(i->op==IR_BRANCH||i->op==IR_ITER_NEXT) watch_offsets[i->c]=0;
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
