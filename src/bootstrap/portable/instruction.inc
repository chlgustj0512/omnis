/* One immutable, local copy of the Omnis instruction dictionary per build.
   Names must agree with the independent reader. Operand numbers never index
   memory. Only the lowered, verified instruction supplies the payload. */
#include "operand.inc"
static OmOperation recipes[OBC_COUNT(core_names)];
static void instruction_require(int ok) {
    if(!ok) om_fail("E_INSTRUCTION","명령의 종류, 호출 순서 또는 기록 결과가 원본과 다릅니다.");
}
static int instruction_calls(CoreOp op) {
    if(!om_instructions_ready()) return core_calls_function(op);
    instruction_require((unsigned)op<OBC_COUNT(core_names) && recipes[op].opcode>=0);
    return recipes[op].count && recipes[op].operands[0]==OM_CALLEE;
}
static void instruction_load(void) {
    OmOperation table[OBC_COUNT(obc_ops)];
    const char *names[OBC_COUNT(obc_ops)];
    for(int i=0;i<OBC_COUNT(obc_ops);++i) names[i]=core_names[obc_ops[i]];
    om_instructions(names,OBC_COUNT(obc_ops),table);
    for(int i=0;i<OBC_COUNT(core_names);++i) recipes[i].opcode=-1;
    for(int i=0;i<OBC_COUNT(obc_ops);++i) {
        CoreOp op=obc_ops[i];
        OmOperation row=table[i];
        instruction_require(row.opcode==i && recipes[op].opcode<0);
        unsigned mask=0;
        for(int k=0;k<row.count;++k) {
            enum OmOperand kind=row.operands[k];
            instruction_require(!(mask&(1u<<kind)));
            mask|=1u<<kind;
            /* A custom checker may never cause a read of a different union
               member, a different argument list, or an arbitrary pointer. */
            if(kind==OM_CALLEE) instruction_require(k==0 && core_calls_function(op));
            if(kind==OM_LITERAL) instruction_require(op==IR_CONST);
            if(kind==OM_ARGS) instruction_require(core_calls_function(op)||op==IR_MAKE_RECORD||op==IR_MAKE_COPY);
            if(kind==OM_PRIMITIVE) instruction_require(op==IR_UNARY||op==IR_BINARY);
            if(kind==OM_ITERATOR) instruction_require(op==IR_ITER_NEXT);
            if(kind==OM_OFFSET) instruction_require(op==IR_ARRAY_OP);
        }
        recipes[op]=row;
        instruction_require(instruction_calls(op)==core_calls_function(op));
    }
    layout_stats.plans=OBC_COUNT(obc_ops);
    operand_load();
}
typedef struct {
    CoreInst *inst[OM_EDGE_BATCH];
    OmEdge edges[OM_EDGE_BATCH];
    int count;
} EdgeGroup;
/* Omnis chooses first occurrences in the finite working set. Check its
   selection against the queue as it would grow, before the next lowering. */
static void instruction_commit(int from,int *queue,EdgeGroup *g) {
    if(!g->count) return;
    int chosen[OM_EDGE_BATCH];
    int n=om_next_calls(function_count,g->edges,g->count,chosen);
    int next=0;
    for(int p=0;p<g->count;++p) {
        CoreInst *i=g->inst[p];
        if(core_functions[i->a].source) continue;
        instruction_require(next<n && chosen[next]==p+1 && core_function_count<function_count);
        CoreInst *edge=g->inst[chosen[next++]-1];
        layout_discovered(from,edge);
        core_enqueue(edge->a,queue);
    }
    instruction_require(next==n);
    layout_stats.found+=n;
    layout_stats.edges+=g->count;
    ++layout_stats.edge_batches;
    g->count=0;
}
static void instruction_follow(int from,int *queue) {
    CoreFunction *f=core_functions+from;
    EdgeGroup group={0};
    for(int pc=0;pc<f->count;++pc) {
        CoreInst *i=f->code+pc;
        if(!instruction_calls(i->op)) continue;
        instruction_require(i->a>=0 && i->a<function_count);
        int p=group.count++;
        group.inst[p]=i;
        group.edges[p]=(OmEdge){i->a+1,core_functions[i->a].source!=NULL};
        if(group.count==OM_EDGE_BATCH) instruction_commit(from,queue,&group);
    }
    instruction_commit(from,queue,&group);
    layout_stats.scanned+=f->count;
}
static void instruction_put(ObcStream *s,CoreFunction *f,CoreInst *i) {
    OmOperation row=recipes[i->op];
    int same=i!=f->code&&i->source==i[-1].source&&i->line==i[-1].line;
    wire_put(s,(OmWireCell){OM_WIRE_OP,(unsigned)row.opcode,i->type,same});
    if(!same) {
        obc_uint(s,i->source->document_index,s->origin_count-1);
        obc_uint(s,i->line,1024*1024+1);
    }
    if(i->type) obc_uint(s,i->type,type_count-1);
    for(int k=0;k<row.count;k++) {
        switch(row.operands[k]) {
        case OM_A: obc_uint(s,i->a,INT_MAX); break;
        case OM_B: obc_uint(s,i->b,INT_MAX); break;
        case OM_C: obc_uint(s,i->c,INT_MAX); break;
        case OM_CALLEE: obc_uint(s,i->a,function_count-1); break;
        case OM_LITERAL: operand_literal(s,i); break;
        case OM_PRIMITIVE: operand_operator(s,i); break;
        case OM_ARGS:
            obc_uint(s,i->b,MAX_NODES);
            for(int p=0;p<i->b;p++) obc_uint(s,i->arg_slots[p],MAX_NODES);
            break;
        case OM_ITERATOR:
            obc_uint(s,i->b+1,f->slots);
            break;
        case OM_OFFSET:
            if(i->b==ARR_GET) obc_uint(s,i->c,ARRAY_LIMIT);
            break;
        }
    }
    ++layout_stats.body_rows;
}
static void instruction_emit(ObcStream *s,ObcStream *check) {
    size_t begin=s->out.length;
    instruction_require(s->writer && !s->writer->count && !s->mirror && !s->cursor);
    for(int j=0;j<function_count;j++) {
        CoreFunction *f=core_functions+j;
        for(int pc=0;pc<f->count;pc++) instruction_put(s,f,f->code+pc);
    }
    wire_flush(s);
    instruction_require(layout_stats.scanned==layout_stats.body_rows &&
        layout_stats.edges==layout_stats.references && layout_stats.found+layout_stats.roots==function_count);
    layout_stats.body_bytes=(int)(s->out.length-begin);
    /* Consume the finished code with the old grammar, without appending
       bytes. No pointer into out survives a resize. */
    check->cursor=(const unsigned char *)s->out.data+begin;
    check->end=(const unsigned char *)s->out.data+s->out.length;
    s->mirror=check;
}
