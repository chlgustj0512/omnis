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

static void app_source_range(Buffer *out,Node *n,const char *name,size_t start,size_t end) {
    if(start>=end || start<n->source_start || end>n->source_end)
        om_fail("E_RANGE","속성 위치가 문장 범위를 벗어났습니다.");
    char range[96];
    if(name) { append(out,","); json_string(out,name); append(out,":"); }
    snprintf(range,sizeof(range),"[%zu,%zu]",start,end);
    append(out,range);
}

static void app_value_range(Buffer *out,Node *n) {
    SourceField span=editable_field(n,"value");
    app_source_range(out,n,"valueRange",span.start,span.end);
    append(out,",\"pinnedReads\":[");
    ReadSites reads={.out=out};
    visit_expressions(n->expr,app_pinned_read,&reads);
    append(out,"]");
}

/* The parser has already delimited names and bound each argument. Use
   the same token stream to find the end of an argument, including a
   parenthesized value or a literal containing a comma or ')'. No scanner
   is needed in the source editor. Offsets exclude the UTF-8 BOM. */
static size_t app_arg_end(Parser *p,Expr *call,int i) {
    int last=i+1==call->argc;
    size_t start=call->arguments[last?i:i+1].site.start;
    int lo=0,hi=p->n;
    while(lo<hi) {
        int mid=lo+(hi-lo)/2;
        if(p->t[mid].start<start) lo=mid+1; else hi=mid;
    }
    if(lo<p->n && p->t[lo].start==start) {
        if(!last && lo>=2 && punctuation(&p->t[lo-1],",")) return p->t[lo-2].end;
        if(last) {
            int depth=0;
            for(int j=lo;j<p->n;j++) {
                if(punctuation(&p->t[j],"(")) depth++;
                if(punctuation(&p->t[j],")")) {
                    if(!depth && j>lo) return p->t[j-1].end;
                    --depth;
                }
            }
        }
    }
    om_fail("E_RANGE","호출 입력의 끝을 확인하지 못했습니다.");
    return 0;
}

typedef struct { Buffer *out; Parser *tokens; Node *owner; int count; } AppInputSites;
static void app_input_site(Expr *e,void *context) {
    AppInputSites *sites=context;
    Buffer *out=sites->out;
    char s[160];
    Reference r=e->ref;
    if(e->kind==EX_REF && r.id && r.declaration->kind==K_INPUT) {
        snprintf(s,sizeof(s),"%s{\"read\":[%zu,%zu],\"input\":",
                 sites->count++?",":"",r.suffix_start,r.suffix_end);
        append(out,s); json_string(out,r.declaration->id); append(out,"}");
    }
    if(e->kind!=EX_CALL || r.declaration->unit) return;
    snprintf(s,sizeof(s),"%s{\"name\":[%zu,%zu,%zu,%zu],\"function\":",
             sites->count++?",":"",r.start,r.end,r.suffix_start,r.suffix_end);
    append(out,s); json_string(out,r.declaration->id);
    if(app_instances && e->qualifier) append(out,",\"qualified\":true");
    if(instance_function(sites->owner,e->name,NULL)) optional_property(out,"functionSlot",e->name);
    append(out,",\"arguments\":[");
    for(int i=0;i<e->argc;i++) {
        Reference a=e->arguments[i].site;
        snprintf(s,sizeof(s),"%s[%zu,%zu,%zu,%zu,",i?",":"",a.start,
                 app_arg_end(sites->tokens,e,i),a.suffix_start,a.suffix_end);
        append(out,s); json_string(out,a.declaration->id); append(out,"]");
    }
    append(out,"]}");
}

/* A parameter and a literal field name can currently refer to the
   same declaration. Preserve their distinction at each read. */
static void app_field_slot(Expr *e,void *context) {
    if(e->kind!=EX_FIELD) return;
    ReadSites *slots=context;
    append(slots->out,slots->count++?",":",\"fieldSlots\":[");
    if(e->name && e->name[0]=='?') json_string(slots->out,e->name);
    else append(slots->out,"null");
}

/* Two slots may bind the very same declaration today. Retain each
   selector's place among calls, including imported and nested calls. */
typedef struct { Buffer *out; Node *owner; int index,count; } AppCallSlots;
static void app_call_slot(Expr *e,void *context) {
    if(e->kind!=EX_CALL) return;
    AppCallSlots *slots=context;
    int index=slots->index++;
    if(!instance_function(slots->owner,e->name,NULL)) return;
    append(slots->out,slots->count++?",":",\"callSlots\":[");
    append(slots->out,"["); integer_text(slots->out,index); append(slots->out,",");
    json_string(slots->out,e->name); append(slots->out,"]");
}

static const char *application_view(int input_sites) {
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
        json_string(&out,obc_basename(n->filename));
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
        /* A resolved type cannot tell an editor whether the author wrote
           an instance parameter or a concrete type with the same value. */
        int instance=app_instances && owner_instance(n);
        if(instance && n->expr) {
            ReadSites slots={.out=&out};
            visit_expressions(n->expr,app_field_slot,&slots);
            if(slots.count) append(&out,"]");
            AppCallSlots calls={.out=&out,.owner=n};
            visit_expressions(n->expr,app_call_slot,&calls);
            if(calls.count) append(&out,"]");
            if(n->scan && n->scan->annotation_count) {
                append(&out,",\"inlineTypes\":[");
                for(int j=0;j<n->scan->annotation_count;++j) {
                    const OmField *span=n->scan->annotations+j;
                    require_type_plan(span->first>=0 && span->first<span->after && span->after<=n->fields.n);
                    if(j) append(&out,",");
                    app_source_range(&out,n,NULL,n->fields.t[span->first].start,n->fields.t[span->after-1].end);
                }
                append(&out,"]");
            }
        }
        if(instance && n->declared &&
           (n->kind==K_INPUT||n->kind==K_OUTPUT||n->kind==K_FIELD||n->kind==K_CONST||n->kind==K_VAR)) {
            SourceField type=editable_field(n,"type");
            app_source_range(&out,n,"typeRange",type.start,type.end);
        }
        /* Only explicit structural paths move. A pinned or implicit loop
           reference must keep its original spelling. */
        if((n->kind==K_BREAK||n->kind==K_CONTINUE) && n->target)
            app_source_range(&out,n,"loopTargetRange",n->target_site.start,n->target_site.end);
        if(n->kind==K_CONST||n->kind==K_VAR||n->kind==K_RETURN)
            app_value_range(&out,n);
        if(input_sites && n->expr) {
            AppInputSites sites={.out=&out,.tokens=&n->fields,.owner=n};
            append(&out,",\"inputSites\":[");
            visit_expressions(n->expr,app_input_site,&sites);
            append(&out,"]");
        }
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
