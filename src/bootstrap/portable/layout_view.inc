/* Read-only view of the exact OBC build. Retain the first discovery edge
   of the breadth-first queue. This is a static path, not execution history. */
static void layout_show_node(Buffer *out,Node *n) {
    append(out,",\"unit\":");integer_text(out,n->unit);
    append(out,",\"path\":");json_string(out,n->path_text);
    append(out,",\"line\":");integer_text(out,n->line);
    if(n->id) { append(out,",\"id\":");json_string(out,n->id); }
}
static void layout_show_function(Buffer *out,int index) {
    LayoutTrace *item=layout_trace+index;
    Node *n=item->node;
    append(out,"{\"declaration\":");integer_text(out,index+1);
    append(out,",\"function\":");json_string(out,n->name);
    if(n->module) { append(out,",\"module\":");json_string(out,n->module); }
    layout_show_node(out,n);
    append(out,",\"reason\":");
    json_string(out,!item->slot?"omitted":item->edge?"referenced":n->unit?"import":"local");
    if(item->slot) {
        append(out,",\"slot\":");integer_text(out,item->slot);
        append(out,",\"location\":");integer_text(out,n->document_index+1);
    }
    if(item->edge) {
        CoreInst *edge=item->edge;
        layout_require(item->slot>0 && edge->a==item->slot-1 && item->from>=0 &&
                       item->from<trace_count && layout_trace[item->from].slot>0);
        append(out,",\"via\":{\"from\":");integer_text(out,item->from+1);
        append(out,",\"operation\":");json_string(out,core_names[edge->op]);
        layout_show_node(out,edge->source);
        append(out,",\"instructionLine\":");integer_text(out,edge->line);
        append(out,"}");
    }
    append(out,"}");
}
/* Every retained call site, including parallel starts, deferred cleanup,
   repeated calls in one statement, self edges and back edges. Do not
   merge rows just because the source ID and destination both match. */
static void layout_callers(Buffer *out,int target) {
    int slot=layout_trace[target].slot,groups=0,count=0;
    append(out,",\"selected\":");layout_show_function(out,target);
    append(out,",\"callers\":[");
    for(int from=0;slot && from<trace_count;from++) {
        int fslot=layout_trace[from].slot;
        if(!fslot) continue;
        CoreFunction *f=core_functions+fslot-1;
        int n=0;
        for(int pc=0;pc<f->count;++pc) {
            CoreInst *i=f->code+pc;
            if(!instruction_calls(i->op) || i->a!=slot-1) continue;
            if(!n) {
                if(groups++) append(out,",");
                append(out,"{\"caller\":");layout_show_function(out,from);
                append(out,",\"sites\":[");
            } else append(out,",");
            append(out,"{\"instruction\":");integer_text(out,pc+1);
            append(out,",\"operation\":");json_string(out,core_names[i->op]);
            layout_show_node(out,i->source);
            append(out,",\"instructionLine\":");integer_text(out,i->line);
            append(out,"}");
            ++n;++count;
        }
        if(n) append(out,"]}");
    }
    append(out,"],\"siteCount\":");integer_text(out,count);
}
#include "operand_view.inc"
static int layout_preview(const char *path,const char *source,int packed,int summary,const char *why,int callers,int operands,FindView *find) {
    layout_require(om_layout_ready());
    trace_count=function_count;
    if(!summary) layout_trace=om_alloc((size_t)trace_count*sizeof(*layout_trace));
    Buffer image=encode_obc(path);
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-layout/1\",\"artifactSha256\":");
    const char *artifact=revision_hash(image.data,image.length);
    json_string(&out,artifact);
    if(active_lock) {
        append(&out,",\"lockSha256\":");json_string(&out,revision_hash(active_lock->text,strlen(active_lock->text)));
        write_link_units(&out,active_lock,source);
    } else {
        append(&out,",\"sourceTextSha256\":");json_string(&out,revision_hash(source,strlen(source)));
        if(package_id) { append(&out,",\"packageId\":");json_string(&out,package_id); }
        if(packed) { append(&out,",\"revision\":");json_string(&out,loaded_revision); }
    }
    append(&out,",\"roots\":");integer_text(&out,layout_stats.roots);
    append(&out,",\"kept\":");integer_text(&out,layout_stats.functions);
    append(&out,",\"omitted\":");integer_text(&out,layout_stats.omitted);
    append(&out,",\"locations\":");integer_text(&out,layout_stats.sites);
    append(&out,",\"removedLocations\":");integer_text(&out,layout_stats.dropped);
    if(why) {
        int j=-1;
        for(int i=0;i<trace_count;i++) {
            const char *id=layout_trace[i].node->id;
            if(id && equal(why,id)) {
                if(j>=0) om_fail("E_LAYOUT_ID","같은 고정 번호의 함수가 두 개 있습니다.");
                j=i;
            }
        }
        if(j<0) om_fail("E_LAYOUT_ID","지정한 고정 번호와 일치하는 함수 선언이 없습니다.");
        append(&out,",\"target\":");json_string(&out,why);
        if(operands) layout_operands(&out,j,find);
        else if(callers) layout_callers(&out,j);
        else {
            int *path_nodes=om_alloc((size_t)trace_count*sizeof(*path_nodes));
            int size=0;
            for(;;) {
                layout_require(j>=0 && j<trace_count && size<trace_count);
                path_nodes[size++]=j;
                if(!layout_trace[j].edge) break;
                j=layout_trace[j].from;
            }
            append(&out,",\"path\":[");
            for(int k=size-1;k>=0;k--) {
                if(k!=size-1) append(&out,",");
                layout_show_function(&out,path_nodes[k]);
            }
            append(&out,"]");
        }
    } else if(!summary) {
        append(&out,",\"functions\":[");
        for(int i=0;i<trace_count;i++) {
            if(i) append(&out,",");
            layout_show_function(&out,i);
        }
        append(&out,"]");
    }
    append(&out,"}");
    if(find) find_result(&out,find,why,artifact);
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","배치 결과를 출력할 수 없습니다.");
    return 0;
}
