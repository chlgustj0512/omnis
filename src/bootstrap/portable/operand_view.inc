/* All temporary site indices are one-based and confined to this response.
   Type keys are the actual OBC type numbers. They remain distinct even for
   identically spelled record names. Zero inputs denotes an exact literal. */
static const char *layout_operand_token(CoreInst *i,char buf[67]) {
    if(i->op!=IR_CONST) return obc_primitives[operand_code(i)];
    if(numeric(i->type)) return i->primitive;
    if(bit_width(i->type)) return bit_string(buf,bit_width(i->type),i->literal->number.n);
    if(i->type==TY_TEXT) return i->literal->text;
    operand_require(truth_type(i->type));
    return i->literal->boolean==LOGIC_UNKNOWN?"unknown":i->literal->boolean?"true":"false";
}
#include "find_view.inc"
static void layout_operands(Buffer *out,int target,FindView *v) {
    int slot=layout_trace[target].slot;
    operand_require(operand_stats.plans>0);
    append(out,",\"selected\":");layout_show_function(out,target);
    append(out,",\"columns\":[\"instruction\",\"site\",\"instructionLine\",\"type\",\"literalOrSymbol\",\"inputs\"]");
    append(out,",\"rows\":[");
    Node **sites=om_alloc((size_t)node_count*sizeof(*sites));
    int *by_site=om_alloc((size_t)node_count*sizeof(*by_site));
    unsigned char *used=om_alloc((size_t)type_count);
    int ns=0,n=0;
    if(slot) {
        CoreFunction *f=core_functions+slot-1;
        for(int pc=0;pc<f->count;pc++) {
            CoreInst *i=f->code+pc;
            if(i->op!=IR_CONST && i->op!=IR_UNARY && i->op!=IR_BINARY) continue;
            int at=i->source->document_index;
            operand_require(at>=0 && at<node_count);
            if(!by_site[at]) { sites[ns]=i->source; by_site[at]=++ns; }
            operand_require(sites[by_site[at]-1]==i->source);
            if(n++) append(out,",");
            append(out,"[");integer_text(out,pc+1);
            append(out,",");integer_text(out,by_site[at]);
            append(out,",");integer_text(out,i->line);
            append(out,",");integer_text(out,i->type);used[i->type]=1;
            append(out,",");char buf[67];json_string(out,layout_operand_token(i,buf));
            append(out,",[");
            if(i->op!=IR_CONST) {
                integer_text(out,i->a);used[i->a]=1;
                if(i->op==IR_BINARY) { append(out,",");integer_text(out,i->b);used[i->b]=1; }
            }
            append(out,"]]");
        }
    }
    append(out,"],\"sites\":[");
    for(int j=0;j<ns;++j) {
        if(j) append(out,",");
        append(out,"{\"site\":");integer_text(out,j+1);
        layout_show_node(out,sites[j]);
        append(out,"}");
    }
    append(out,"],\"types\":[");
    if(v) { v->slot=slot;v->used=used;v->sites=by_site;v->rows=n; }
    int nt=0;
    for(Type k=1;k<type_count;++k) if(used[k]) {
        if(nt++) append(out,",");
        append(out,"[");integer_text(out,k);
        append(out,",");json_string(out,type_name(k));append(out,"]");
    }
    append(out,"]");
}
