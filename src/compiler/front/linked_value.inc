/* Inspect a single checked consumer expression. Positions are UTF-8 byte
   offsets in the exact source snapshot, after any BOM. Only requested
   queries record argument boundaries. Ordinary builds keep no extra fields. */
#define OM_LINKED_VALUE_USAGE "omnis value-linked 앱 함수 값이름|반환[.칸] 잠금 패키지 [패키지 ...]"
typedef struct { const char *owner,*selector; } LinkedQuery;
typedef struct { const char *path,*source_hash,*lock_hash; size_t length; } LinkedSnapshot;

static LinkedSnapshot linked_snapshot(const char *path,const char *source) {
    size_t n=strlen(source);
    return (LinkedSnapshot){path,revision_hash(source,n),
        revision_hash(active_lock->text,strlen(active_lock->text)),n};
}

static Expr *linked_value_part(Expr *e,const char *field) {
    if(!field) return e;
    while(e->kind==EX_VARIANT && e->left) e=e->left;
    if(e->kind==EX_RECORD||e->kind==EX_COPY) {
        for(int i=0;i<e->argc;++i) {
            Argument *a=e->arguments+i;
            if(equal(a->site.declaration->name,field)) return a->value;
        }
    }
    return NULL;
}

static Node *linked_value_site(Node *owner,const char *key,const char *field) {
    Node *found=NULL;
    int ret=equal(key,"반환")||equal(key,"@return");
    /* document_index follows physical input order. nodes[] has already
       been sorted by structure, so ownership must follow the actual tree. */
    for(int i=0;i<node_count&&!nodes[i]->unit;++i) {
        Node *n=nodes[i];
        if(n->kind!=K_CONST&&n->kind!=K_VAR&&n->kind!=K_RETURN) continue;
        if(!((n->id&&equal(key,n->id)) ||
             (ret?n->kind==K_RETURN:n->name&&equal(key,n->name)))) continue;
        Node *root=n;
        while(root->parent) root=root->parent;
        if(root!=owner || !linked_value_part(n->expr,field)) continue;
        if(found) om_fail("E_AMBIGUOUS","값이 여러 곳에 있습니다. 해당 문장의 고정 ID를 지정하세요.");
        found=n;
    }
    if(!found) om_fail("E_MISSING","선택한 함수 안에서 직접 지정한 값을 찾지 못했습니다.");
    return found;
}

/* Preserve the original variable reads. Field uses have their own
   declaration and owning record, in the same expression traversal. */
typedef struct { Buffer *out,fields; int count; } LinkedReads;

static void linked_value_read(Expr *e,void *context) {
    if(e->kind!=EX_REF && e->kind!=EX_FIELD) return;
    LinkedReads *reads=context;
    Buffer *out=reads->out;
    Node *n=e->ref.declaration;
    if(e->kind==EX_FIELD) {
        out=&reads->fields;
        if(out->length) append(out,",");
    } else if(reads->count++) append(out,",");
    append(out,"{\"key\":"); json_string(out,n->id);
    if(e->kind==EX_FIELD) {
        append(out,",\"record\":"); json_string(out,n->parent->id);
    }
    append(out,",\"path\":"); json_string(out,n->path_text);
    append(out,",\"name\":"); json_string(out,n->name);
    append(out,",\"display\":"); json_string(out,display_name(n->name));
    append(out,",\"type\":"); write_type(out,e->type);
    append(out,"}");
}

static void linked_value_info(Buffer *out,LinkedSnapshot app,LinkedQuery query) {
    const char *field=strchr(query.selector,'.');
    const char *key=field?om_copy(query.selector,(size_t)(field-query.selector)):query.selector;
    tool_document_location(app.path);
    Node *owner=functions[entry_by_name(query.owner,0)].node;
    field=field?identifier(field+1):NULL;
    Node *site=linked_value_site(owner,identifier(key),field);
    location(site);
    SourceField span=editable_field(site,"value");
    Expr *e=linked_value_part(site->expr,field);
    if(field) {
        ValueSpan *v=value_spans;
        while(v&&v->arg!=e) v=v->next;
        if(!v) om_fail("E_RANGE","묶음 칸의 원문 위치를 확인하지 못했습니다.");
        span.start=v->start; span.end=v->end;
    }
    if(span.start>=span.end || span.end>app.length ||
       span.start<site->source_start || span.end>site->source_end)
        om_fail("E_RANGE","선택한 식이 문장의 범위를 벗어납니다.");

    append(out,"{\"format\":\"omnis-linked-value/1\",\"sourceTextSha256\":");
    json_string(out,app.source_hash);
    append(out,",\"lockSha256\":"); json_string(out,app.lock_hash);
    append(out,",\"owner\":"); write_location(out,owner,0);
    append(out,",\"site\":"); write_location(out,site,0);
    char bounds[96];
    snprintf(bounds,sizeof(bounds),",\"startByte\":%zu,\"endByte\":%zu,\"reads\":[",span.start,span.end);
    append(out,bounds);
    LinkedReads reads={.out=out};
    /* ONS references normally use permanent IDs. For unpinned consumer
       nodes only, use their unique path for this read-only snapshot. Never
       mint a persistent ID or pass these transient keys to the package writer. */
    for(int i=0;i<node_count&&!nodes[i]->unit;i++)
        if(!nodes[i]->id) nodes[i]->id=nodes[i]->path_text;
    visit_expressions(e,linked_value_read,&reads);
    if(reads.fields.length) {
        append(out,"],\"fields\":["); append(out,reads.fields.data);
    }
    append(out,"],\"type\":"); write_type(out,e->type);
    append(out,",\"expression\":"); write_expression(out,e);
    append(out,"}");
    /* A second query must never see a structural path as a permanent ID. */
    for(int i=0;i<node_count&&!nodes[i]->unit;i++)
        if(nodes[i]->id==nodes[i]->path_text) nodes[i]->id=NULL;
}

static Buffer linked_build_info(const char *path,const char *source,Buffer image,
                                const LinkedQuery *queries,int count) {
    Buffer out={0};
    LinkedSnapshot app=linked_snapshot(path,source);
    append(&out,"{\"imageSha256\":"); json_string(&out,revision_hash(image.data,image.length));
    append(&out,",\"items\":[");
    for(int i=0;i<count;i++) {
        if(i) append(&out,",");
        append(&out,"{\"owner\":"); json_string(&out,queries[i].owner);
        append(&out,",\"selector\":"); json_string(&out,queries[i].selector);
        append(&out,",\"value\":"); linked_value_info(&out,app,queries[i]);
        append(&out,"}");
    }
    append(&out,"]}");
    tool_document_location(path);
    return out;
}
