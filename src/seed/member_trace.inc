/* A record layout is capture-local. Quoted source names and names in old
   bytecode may contain punctuation. Stream JSON without guest allocations. */
static void print_member_name(const char *s) {
    putchar('"');
    for(const unsigned char *p=(const unsigned char *)s;*p;++p) {
        if(*p=='"'||*p=='\\') putchar('\\');
        if(*p<32) printf("\\u%04x",(unsigned)*p);
        else putchar(*p);
    }
    putchar('"');
}
static const char *const array_trace_words[ARR_COUNT]={"array-get","array-at","array-length","from-list","to-list"};
static void member_layout(Type t) {
    static unsigned char reported[MAX_NODES];
    if(t<=0||reported[t]) return;
    reported[t]=1;
    printf("{\"event\":\"layout\",\"type\":%d,\"fields\":[",t);
    for(Node *field=run_names()[t]->child;field;field=field->next) {
        if(field!=run_names()[t]->child) putchar(',');
        printf("[%d,",field->slot); print_member_name(field->name);
        printf(",%d]",run_types()[field->declared].family==F_OPTION);
    }
    puts("]}");
}
/* Metadata is [layout, size, selected slot, named input slots...]. Zero
   layout means list, -1 means fixed array. Slots in this record start at 0. */
static void member_op(CoreMachine *m,CoreInst *i,int pc,const char *op,int dest,int base,int count,
                      Type layout,unsigned size,int key,const int *fields,int nfields) {
    member_layout(layout);
    operand_begin(i,pc,op,operand_place(m,dest),operand_place(m,base),count);
    printf(",[%d,%u,%d",layout,size,key);
    for(int j=0;j<nfields;++j) printf(",%d",fields[j]);
    puts("]]");
}
#ifndef OM_WIDE_LOCALS
static int iterator_place(int slot) { return -MAX_LOCALS-1-slot; }
#endif
static int iterator_trace_slot(CoreMachine *m,int slot) {
#ifdef OM_WIDE_LOCALS
    int locals=run_code()[core_frame(m,m->depth)->fn].slots;
    return -(locals>OM_LEGACY_LOCAL_SLOTS?locals:OM_LEGACY_LOCAL_SLOTS)-1-slot;
#else
    (void)m;
    return iterator_place(slot);
#endif
}
static int member_step(CoreMachine *m,CoreInst *i,int pc,int before,int sp,Value *stack) {
    int dest=sp-1;
    switch(i->op) {
        case IR_LIST: case IR_MAKE_LIST: case IR_RECORD: case IR_MAKE_RECORD:
        case IR_COPY: case IR_MAKE_COPY: {
            int list=i->op==IR_LIST||i->op==IR_MAKE_LIST;
            int copy=i->op==IR_COPY||i->op==IR_MAKE_COPY;
            int named=i->op==IR_MAKE_RECORD||i->op==IR_MAKE_COPY?i->b:0;
            int count=(i->op==IR_MAKE_LIST?i->a:named)+copy;
            Type layout=list?(run_types()[i->type].family==F_ARRAY?-1:0):i->type;
            member_op(m,i,pc,copy?"copy":"build",dest,before-count,count,layout,
                      stack[dest].length,-1,i->arg_slots,named);
            return 1;
        }
        case IR_PUT:
            member_op(m,i,pc,"put",dest,before-2,2,run_types()[i->b].family==F_RECORD?i->b:0,
                      stack[dest].length,i->a,NULL,0); return 1;
        case IR_FIELD:
            member_op(m,i,pc,"field",dest,dest,1,i->a,(unsigned)run_records()[i->a].count,i->b,NULL,0); return 1;
        case IR_ARRAY_OP: case IR_LIST_REPLACE: return 1; /* Observed in core_value_step. */
        case IR_BINARY:
            if(i->c==EX_AT) return 1; /* The live index was observed in core_value_step. */
            if(i->c!=EX_APPEND) return 0;
            member_op(m,i,pc,"append",dest,before-2,2,0,stack[dest].length,(int)stack[dest].length-1,NULL,0);
            return 1;
        case IR_ITER_INIT:
            if(i->type!=TY_INTEGER)
                operand_define(i,pc,"iterator",operand_place(m,iterator_trace_slot(m,i->a)),operand_place(m,before-1),1,NULL);
            return 1;
        default: return 0;
    }
}
