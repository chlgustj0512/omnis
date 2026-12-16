/* A checked package is closed: restored references name declarations in
   the package by UUID. Never persist native pointers or use a path/hash as
   a cache key. An idle tree can only be adopted once, by its own lock slot. */
typedef struct {
    Family family;
    int first,second;
    TypeTraits traits;
    Node *record;
    Type linked;
} UnitType;
typedef struct { Node *decl; int slots,flow_slots; } UnitFunction;
_Static_assert(OM_STEP_LIMIT<(1u<<20),"statement step counter");
struct CheckedUnit {
    CheckedUnit *next;
    Allocation *head,*tail,*input;
    size_t bytes,input_bytes;
    char *source,*body;
    Node **rows,*first;
    TypeUse *uses;
    int count,functions,declared,total,mapped,index,base;
    UnitFunction *bodies;
    UnitType *types;
};
static CheckedUnit *idle_units,*linked_units[MAX_NODES+1];
static int collecting_units,declared_types,unit_replayable;
static unsigned long unit_parse_steps;
static int has_linked_units;
static unsigned adopted_units,dropped_units,reused_bodies,reused_rows;
static size_t idle_peak;

static void unit_require(int ok) {
    if(!ok) om_fail("E_INTERNAL","패키지 검사 결과와 연결할 선언이 일치하지 않습니다.");
}
static void drop_idle_units(void) {
    while(idle_units) {
        CheckedUnit *u=idle_units;
        idle_units=u->next;
        Allocation *p=u->head;
        while(p) { Allocation *next=p->next; free(p); p=next; }
        ++dropped_units;
    }
    unit_reserved=0;
}

/* Separate the file, restored source and its parsed tree. The immutable
   source must survive eviction. The tree remains in the normal arena until
   validation of the canonical encoding, identity and lock is complete. */
static void remember_unit(char *source,Allocation *base,size_t bytes,
                          Allocation *input,size_t input_bytes) {
    size_t extra=sizeof(CheckedUnit)+(size_t)type_count*sizeof(UnitType)+
                 (size_t)function_count*sizeof(UnitFunction)+3*sizeof(Allocation);
    if(extra>available_bytes()) return;
    CheckedUnit *u=om_alloc(sizeof(*u));
    u->types=om_alloc((size_t)type_count*sizeof(UnitType));
    u->bodies=om_alloc((size_t)function_count*sizeof(UnitFunction));
    u->total=type_count; u->declared=declared_types; u->mapped=FIRST_COMPOUND;
    for(int t=0;t<type_count;t++) {
        TypeInfo info=types[t];
        u->types[t]=(UnitType){info.family,info.family==F_PLAIN?fixed_bits[t]:info.first,
            info.family==F_ARRAY?(int)array_lengths[t]:info.second,traits[t],record_decls[t],
            t<FIRST_COMPOUND?t:0};
    }
    for(int j=0;j<function_count;j++)
        u->bodies[j]=(UnitFunction){functions[j].node,functions[j].slots,functions[j].flow_slots};
    u->input=input; u->input_bytes=input_bytes;
    u->rows=nodes; u->first=roots; u->uses=type_uses; u->source=source;
    u->count=node_count; u->functions=function_count; u->base=-1;
    u->head=allocations; u->tail=allocations;
    while(u->tail->next!=base) {
        Allocation *p=u->tail->next;
        unit_require(p!=NULL);
        /* Source positions and parents have been copied to the nodes.
           The physical row table is only needed by standalone locate. */
        if((void *)(p+1)==source_rows) {
            u->tail->next=p->next; allocated-=p->bytes;
            free(p); source_rows=NULL;
        } else u->tail=p;
    }
    u->bytes=allocated-bytes;
    pending_unit=u;
}

/* Keep one source allocation. Normal parsing starts at its first newline,
   retained token offsets still refer to the beginning of the header. */
static char *keep_unit(Allocation *base,size_t bytes,const char *body) {
    CheckedUnit *u=pending_unit;
    pending_unit=NULL;
    unit_require(u->head==allocations && strchr(u->source,'\n')==body);
    allocations=u->tail->next;
    u->tail->next=NULL;
    allocated-=u->bytes;
    discard_between(base,bytes,u->input,u->input_bytes);
    u->input=NULL;
    u->next=idle_units; idle_units=u;
    unit_reserved+=u->bytes;
    if(unit_reserved>idle_peak) idle_peak=unit_reserved;
    u->body=strchr(u->source,'\n');
    return u->body;
}

/* Capacity was reserved before this lookup, so a last-minute eviction
   simply leaves the existing parse path in charge. */
static int adopt_unit(char *s,Node **root_link) {
    CheckedUnit **link=&idle_units;
    while(*link && (*link)->body!=s) link=&(*link)->next;
    if(!*link) return 0;
    CheckedUnit *u=*link;
    *link=u->next;
    u->tail->next=allocations; allocations=u->head;
    allocated+=u->bytes; unit_reserved-=u->bytes;
    unit_require(u->index>0 && u->index<=MAX_NODES && !linked_units[u->index]);
    linked_units[u->index]=u; has_linked_units=1;
    *root_link=u->first;
    int first=node_count;
    for(int i=0;i<u->count;i++) {
        Node *n=u->rows[i];
        require_statement_slot();
        unit_require(!n->unit && n->document_index>=0 && n->document_index<u->count);
        n->filename=source_name; n->document_index+=first;
        nodes[node_count++]=n;
    }
    if(u->uses) {
        TypeUse *last=u->uses;
        while(last->next) last=last->next;
        last->next=type_uses; type_uses=u->uses;
    }
    ++adopted_units; reused_rows+=(unsigned)u->count;
    return 1;
}

/* Re-intern in the same two phases as a fresh check. All record roots
   exist before field types. Types inferred in function bodies come later,
   after the consumer has allocated its own intermediate types. */
static Type linked_type(CheckedUnit *u,Type t) {
    unit_require(t>=0 && t<u->mapped && (!t || u->types[t].linked));
    return u->types[t].linked;
}
static void map_unit_types(CheckedUnit *u,int limit) {
    while(u->mapped<limit) {
        UnitType *t=u->types+u->mapped;
        if(t->family==F_RECORD) {
            unit_require(t->record && t->record->unit==u->index);
            t->linked=t->record->record_type;
            unit_require(record_decls[t->linked]==t->record);
        } else if(t->family==F_PLAIN) t->linked=scalar_type(t->first);
        else if(t->family==F_ARRAY) t->linked=array_type(linked_type(u,t->first),(unsigned)t->second);
        else t->linked=compound_type(t->family,linked_type(u,t->first),linked_type(u,t->second));
        ++u->mapped;
    }
}
static int unit_fields(Node *n) {
    CheckedUnit *u=linked_units[n->unit];
    if(!u) return 0;
    /* Reading exact numeric literals may consume part of the budget
       encoded into the executable. Charge it at the original site. */
    if(n->field_steps>OM_STEP_LIMIT-steps) {
        steps=OM_STEP_LIMIT;
        om_tick();
    }
    steps+=n->field_steps;
    if(n->kind==K_RECORD) {
        /* prepare_record_types assigns a new nominal identity and slots. */
        n->slot=0;
        return 1;
    }
    map_unit_types(u,u->declared);
    if(n->kind!=K_SET) n->declared=linked_type(u,n->declared);
    if(n->type_steps) {
        for(int j=0;j<n->scan->field_count;j++) {
            const OmField *field=n->scan->fields+j;
            for(int p=0;p<field->part_count;p++)
                n->type_steps[p]=linked_type(u,n->type_steps[p]);
        }
    }
    if(n->annotations) for(int j=0;j<n->scan->annotation_count;j++) {
        InlineType *annotation=n->annotations+j;
        annotation->type=linked_type(u,annotation->type);
        for(int p=0;p<n->scan->annotations[j].part_count;p++)
            annotation->steps[p]=linked_type(u,annotation->steps[p]);
    }
    return 1;
}
static void link_expression(CheckedUnit *u,Expr *e) {
    if(!e) return;
    e->type=linked_type(u,e->type);
    e->annotation=linked_type(u,e->annotation);
    e->context_expected=linked_type(u,e->context_expected);
    e->value.type=linked_type(u,e->value.type);
    e->value.inline_type=linked_type(u,e->value.inline_type);
    if(e->kind==EX_CALL) {
        unit_require(e->fn>=0 && e->fn<u->functions && e->ref.declaration==u->bodies[e->fn].decl);
        e->fn+=u->base;
        unit_require(functions[e->fn].node==e->ref.declaration);
    }
    if(e->ref.declaration) unit_require(e->ref.declaration->unit==u->index);
    link_expression(u,e->left); link_expression(u,e->right);
    for(Expr *v=e->elements;v;v=v->next_element) link_expression(u,v);
    for(int i=0;i<e->argc;i++) link_expression(u,e->arguments[i].value);
}
static int unit_body(int index) {
    Function *f=functions+index;
    CheckedUnit *u=linked_units[f->node->unit];
    if(!u) return 0;
    if(u->base<0) {
        unit_require(index+u->functions<=function_count);
        u->base=index;
        map_unit_types(u,u->total);
        for(int t=FIRST_COMPOUND;t<u->total;t++) {
            TypeTraits a=u->types[t].traits,b=traits[linked_type(u,t)];
            unit_require(a.finite==b.finite && a.unknown==b.unknown && a.width==b.width);
        }
        for(int j=0;j<u->count;j++) {
            Node *n=u->rows[j];
            n->binding_type=linked_type(u,n->binding_type);
            if(n->kind==K_SET) n->declared=linked_type(u,n->declared);
            link_expression(u,n->expr);
        }
    }
    int k=index-u->base;
    unit_require(k>=0 && k<u->functions && u->bodies[k].decl==f->node);
    f->slots=u->bodies[k].slots;
    f->flow_slots=u->bodies[k].flow_slots;
    ++reused_bodies;
    return 1;
}
