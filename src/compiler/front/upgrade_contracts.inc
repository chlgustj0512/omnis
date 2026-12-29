/* Compare the surface used by this consumer. Follow signature types into
   records. Keep the reachable implementation separate from the public types.
   Snapshots must survive reset_document and discard of the old syntax tree. */
#define OMNIS_UPGRADE_CONTRACTS 1
#ifdef OMNIS_APP_INPUTS
static char *read_review_inputs(int *start,int count,char **args,const char **hash,Buffer *files);
#endif
static void optional_property(Buffer *out,const char *key,const char *value);
/* A key identifies a snapshot, not an approval or a choice of target.
   v1 retains the original single-document contract. v2 binds an ordered
   set of labelled sources, with an explicit marker for an unlinked app. */
typedef struct { const char *source,*lock; int multiple; } ExpectedInputs;
static const char *input_key(const char *source,const char *lock,int multiple) {
    return join_text(multiple?"v2.":"v1.",source,join_text(".",lock?lock:"none",""));
}
static void write_input_key(Buffer *out,const char *source,const char *lock) {
    int multiple=0;
#ifdef OMNIS_APP_INPUTS
    multiple=multiple_app_files;
#endif
    optional_property(out,"candidateInputKey",input_key(source,lock,multiple));
}
static ExpectedInputs expected_inputs(const char *s) {
    const char *hex="0123456789abcdef";
    enum { width=64, prefix=3 };
    int multi=!strncmp(s,"v2.",prefix);
    if((!multi&&strncmp(s,"v1.",prefix))||strspn(s+prefix,hex)!=width||s[prefix+width]!='.')
        om_fail("E_ARGUMENT","--expect-inputs에는 검토한 앱의 candidateInputKey 값을 지정하세요.");
    const char *lock=s+prefix+width+1;
    if(multi&&equal(lock,"none")) lock=NULL;
    else if(strlen(lock)!=width||strspn(lock,hex)!=width)
        om_fail("E_ARGUMENT","검토한 잠금 정보의 지문을 확인하세요.");
    return (ExpectedInputs){om_copy(s+prefix,width),lock,multi};
}

/* Also used for the declaration supplying the other side of a type
   error. A record is its own root, a local can be nested many levels. */
static void write_contract_site(Buffer *out,const Node *n) {
    const Node *root=n;
    while(root->parent) root=root->parent;
    char line[40]; snprintf(line,sizeof(line),"{\"line\":%d",n->line); append(out,line);
    optional_property(out,"kind",kind_names[n->kind]);
    optional_property(out,"file",n->filename);
    optional_property(out,"path",n->path_text);
    optional_property(out,"id",n->id);
    optional_property(out,"name",n->name);
    if(n->declared) optional_property(out,"declaredType",type_name(n->declared));
    if(root!=n) {
        optional_property(out,"owner",root->name);
        optional_property(out,"ownerId",root->id);
    }
    optional_property(out,"module",root->module);
    optional_property(out,"alias",root->alias);
    append(out,"}");
}

typedef struct {
    /* A member key uses the canonical type. A root key uses its body hash. */
    const char *id,*owner_id,*key,*site,*use;
    Kind kind;
    int module_construct; /* -1 unless this is an exposed record. */
} UpgradeMember;
typedef struct { UpgradeMember *items; size_t count; } UpgradeSurface;

static int member_order(const void *left,const void *right) {
    const UpgradeMember *a=left,*b=right;
    int owner=strcmp(a->owner_id,b->owner_id);
    return owner?owner:strcmp(a->id,b->id);
}

static void include_review_roots(Selection *roots,References *refs,Node **uses,Node *statement,Node *use,int unit) {
    statement_references(refs,statement);
    for(int k=0;k<refs->count;k++) {
        Node *n=refs->targets[k];
        if(n->unit!=unit) continue;
        while(n->parent) n=n->parent;
        if(!roots->seen[n->document_index]) {
            select_node(roots,n);
            uses[n->document_index]=use;
        }
    }
}

static int header_member(Node *n) {
    return n && (n->kind==K_INPUT || n->kind==K_OUTPUT || n->kind==K_FIELD);
}
/* Reuse the package codec for expressions and bindings. Preserve statement
   order and nesting, but ignore numeric paths, whitespace and keyword language.
   This is a structural warning, not a proof that outputs must differ. */
static void review_body(Buffer *out,Node *first,Selection *selected,References *refs,
                        Node **uses,Node *use,int unit) {
    append(out,"[");
    for(Node *n=first;n;n=n->next) {
        include_review_roots(selected,refs,uses,n,use,unit);
        if(n!=first) append(out,",");
        append(out,"["); json_string(out,n->id);
        append(out,","); json_string(out,kind_names[n->kind]);
        append(out,","); write_attributes(out,n);
        append(out,","); review_body(out,n->child,selected,refs,uses,use,unit);
        append(out,"]");
    }
    append(out,"]");
}

static UpgradeSurface used_contracts(int unit) {
    Selection selected=empty_selection();
    References refs=reference_buffer();
    Node **uses=om_alloc((size_t)node_count*sizeof(*uses));
    for(int i=0;i<node_count && !nodes[i]->unit;i++)
        include_review_roots(&selected,&refs,uses,nodes[i],nodes[i],unit);
    size_t count=0;
    for(size_t i=0;i<selected.count;i++) {
        Node *owner=selected.nodes[i];
        for(Node *n=owner->child;header_member(n);n=n->next) {
            include_review_roots(&selected,&refs,uses,n,uses[owner->document_index],unit);
            count++;
        }
    }
    UpgradeSurface result={0};
    if(!selected.count) return result;
    /* Only the first set of owners exposes its headers at the boundary.
       A body can add more roots to this queue, each at most once. */
    size_t exposed=selected.count;
    for(Node *n=roots;n;n=n->next) if(n->unit==unit) count++;
    result.items=om_alloc(count*sizeof(*result.items));
    for(size_t i=0;i<selected.count;i++) {
        Node *owner=selected.nodes[i],*example=uses[owner->document_index];
        const char *owner_id=om_copy(owner->id,36);
        Buffer use={0}; write_location(&use,example,1);
        Node *body=owner->child;
        if(i<exposed) for(;header_member(body);body=body->next) {
            Node *n=body;
            /* Type numbers are local to each link. The storage codec encodes
               nominal leaves by ID, even inside arrays or nested results. */
            Buffer type={0},site={0};
            write_type(&type,n->declared);
            write_contract_site(&site,n);
            result.items[result.count++]=(UpgradeMember){om_copy(n->id,36),owner_id,type.data,site.data,use.data,n->kind,-1};
        }
        /* Field order and names can be observed when a record is rendered.
           For an internal function keep the header as part of its body. */
        if(owner->kind==K_RECORD) body=owner->child;
        Buffer location={0}; write_location(&location,owner,1);
        Allocation *base=allocations; size_t bytes=allocated;
        Buffer text={0};
        review_body(&text,body,&selected,&refs,uses,example,unit);
        const char *hash=retain_text(base,bytes,revision_hash(text.data,text.length));
        int construct=i<exposed && owner->kind==K_RECORD?(int)owner->module_construct:-1;
        result.items[result.count++]=(UpgradeMember){owner_id,owner_id,hash,location.data,use.data,owner->kind,construct};
    }
    qsort(result.items,result.count,sizeof(UpgradeMember),member_order);
    return result;
}

static void write_contract_changes(Buffer *contracts,Buffer *implementations,UpgradeSurface old,UpgradeSurface next) {
    size_t i=0,j=0;
    while(i<old.count || j<next.count) {
        UpgradeMember *a=i<old.count?old.items+i:NULL,*b=j<next.count?next.items+j:NULL;
        int order=!a?1:!b?-1:member_order(a,b);
        if(order<=0) i++; else a=NULL;
        if(order>=0) j++; else b=NULL;
        /* Construction is a property of the record declaration itself.
           Report it independently of any change to the fields below it. */
        if(a && b && a->module_construct>=0 && b->module_construct>=0 && a->module_construct!=b->module_construct) {
            if(contracts->length) append(contracts,",");
            append(contracts,"{\"change\":\"construct\",\"exampleUse\":"); append(contracts,b->use);
            append(contracts,",\"before\":"); append(contracts,a->site);
            append(contracts,",\"after\":"); append(contracts,b->site);
            append(contracts,"}");
        }
        if(a && b && a->kind==b->kind && equal(a->key,b->key)) continue;
        Kind kind=b?b->kind:a->kind;
        int root=kind==K_FUNCTION || kind==K_RECORD;
        Buffer *out=root?implementations:contracts;
        if(out->length) append(out,",");
        append(out,"{\"change\":");
        json_string(out,!a?"only-after":!b?"only-before":a->kind!=b->kind?"kind":root?"structure":"type");
        append(out,",\"exampleUse\":"); append(out,b?b->use:a->use);
        if(a) {
            append(out,",\"before\":"); append(out,a->site);
            if(root) optional_property(out,"beforeSha256",a->key);
            else { append(out,",\"beforeType\":"); append(out,a->key); }
        }
        if(b) {
            append(out,",\"after\":"); append(out,b->site);
            if(root) optional_property(out,"afterSha256",b->key);
            else { append(out,",\"afterType\":"); append(out,b->key); }
        }
        append(out,"}");
    }
}

static void write_review_contract(Buffer *out,UpgradeSurface old,const Node *n) {
    append(out,",\"contract\":"); write_contract_site(out,n);
    if(!n->id || !n->parent->id || !old.count) return;
    UpgradeMember key={.id=n->id,.owner_id=n->parent->id};
    UpgradeMember *previous=bsearch(&key,old.items,old.count,sizeof(UpgradeMember),member_order);
    if(previous) { append(out,",\"previousContract\":"); append(out,previous->site); }
}
