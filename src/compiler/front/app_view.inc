/* Read-only view of the checked consumer. Do not pack the app together
   with its libraries or invent persistent IDs for unpinned source. */
static const char *checked_edit_view;

static void app_pinned_read(Expr *e,void *context) {
    if(e->kind!=EX_REF || !e->ref.id) return;
    ReadSites *reads=context;
    char range[96];
    snprintf(range,sizeof(range),"%s[%zu,%zu,",reads->count++?",":"",
             e->ref.suffix_start,e->ref.suffix_end);
    append(reads->out,range);
    json_string(reads->out,e->ref.declaration->id);
    append(reads->out,"]");
}

static void app_value_range(Buffer *out,Node *n) {
    SourceField span=editable_field(n,"value");
    if(span.start>=span.end || span.start<n->source_start || span.end>n->source_end)
        om_fail("E_RANGE","값의 위치가 문장 범위를 벗어났습니다.");
    char bounds[96];
    snprintf(bounds,sizeof(bounds),",\"valueRange\":[%zu,%zu],\"pinnedReads\":[",span.start,span.end);
    append(out,bounds);
    ReadSites reads={.out=out};
    visit_expressions(n->expr,app_pinned_read,&reads);
    append(out,"]");
}

static const char *application_view(void) {
    Allocation *base=allocations;
    size_t bytes=allocated;
    EffectGraph graph=effect_graph();
    int count=0;
    while(count<node_count&&!nodes[count]->unit) ++count;
    const char **ids=om_alloc((size_t)count*sizeof(*ids));
    /* Structural numbers are unique within one file. The '$' prefix
       cannot collide with a UUID. Keys last only for this input set. */
    for(int i=0;i<count;i++) {
        Node *n=nodes[i];
        ids[i]=n->id;
        if(!n->id) {
            char prefix[32];
            snprintf(prefix,sizeof(prefix),"$%d/",app_document(n->document_index));
            n->id=join_text(prefix,n->path_text,"");
        }
    }
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-app-view/1\",\"statements\":[");
    for(int i=0;i<count;i++) {
        Node *n=nodes[i];
        append(&out,i?",{\"file\":" : "{\"file\":");
        json_string(&out,app_label(app_document(n->document_index)));
        optional_property(&out,"path",n->path_text);
        char line[40];
        snprintf(line,sizeof(line),",\"line\":%d,\"node\":",n->line);
        append(&out,line);
        write_node(&out,n);
        if(n->name) optional_property(&out,"display",display_name(n->name));
        if(!n->declared&&n->binding_type) {
            append(&out,",\"inferred\":");
            write_type(&out,n->binding_type);
        }
        if(n->kind==K_CONST||n->kind==K_VAR||n->kind==K_RETURN)
            app_value_range(&out,n);
        append(&out,"}");
    }
    append(&out,"],\"records\":{");
    int pairs=0;
    for(int i=0;i<node_count;i++) {
        Node *n=nodes[i];
        if(n->kind==K_RECORD&&(!n->unit||n->alias)) {
            field(&out,&pairs,n->id);
            json_string(&out,qualified_spelling(n,n->name));
        }
    }
    append(&out,"},\"effects\":{");
    pairs=0;
    for(int f=0;f<function_count;f++) {
        Node *n=functions[f].node;
        if(n->unit) continue;
        field(&out,&pairs,n->id);
        append(&out,"[");
        int used=0;
        for(int op=0;op<FX_COUNT;op++) for(int c=0;c<FX_CONTEXTS;c++)
            if(graph.fn[f].reaches[op][c].step) {
                if(used++) append(&out,",");
                write_effect_pair(&out,op,(EffectContext)c);
                append(&out,"}");
            }
        append(&out,"]");
    }
    append(&out,"}}");
    for(int i=0;i<count;i++) nodes[i]->id=ids[i];
    return retain_text(base,bytes,out.data);
}
