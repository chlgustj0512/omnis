/* Record names are collected before type uses are read. This lets a field
   refer to a later declaration or to a record in a different source file. */
static Node *find_record(const char *name,const char *id,const char *scope,int unit) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_roots) {
        int index=resolve_root(&record_roots,name,id,scope,unit,0);
        return index<0?NULL:record_decls[index];
    }
#endif
    Node *const *names=run_names();
    int count=run_type_count();
    for(int i=FIRST_COMPOUND;i<count;++i) {
        Node *record=names[i];
        if(record&&scoped_reference(record,name,id,scope,unit)) return record;
    }
    return NULL;
}
static Type read_named_type(Parser *p) {
#ifdef OMNIS_APP_INPUTS
    Type bound=instance_type(p);
    if(bound) return bound;
#endif
    Token label=*peek(p);
    const char *scope=read_qualifier(p,&label);
    if(stored_type_only) om_fail("E_PACKAGE","저장된 묶음 종류에는 선언 번호가 필요합니다.");
    if(!reading_owner) om_fail("E_TYPE","자료형을 사용할 선언이 없습니다.");
    if(label.kind!=T_NAME&&label.kind!=T_QUOTED) om_fail("E_TYPE","묶음 종류의 이름이 필요합니다.");
    ++p->pos;
    Reference ref=reference(p,label);
    Node *record=find_record(label.s,ref.id,scope?scope:reading_owner->module,reading_owner->unit);
    if(!record) {
        if(ref.id) om_fail("E_ID","이 고정 번호의 묶음 선언이 없습니다: %s",ref.id);
        om_fail("E_UNSUPPORTED","선언되지 않은 자료형입니다: %s",label.s);
    }
    check_access(reading_owner,record);
    ref.declaration=record;
    TypeUse *use=om_alloc(sizeof(*use));
    *use=(TypeUse){ref,label.s,reading_owner,scope,type_uses}; type_uses=use;
    return record->record_type;
}
static void refresh_record_traits(void);
/* Value descriptors carry immutable record storage by reference. Count the
   largest backing allocations that a single ready item can keep reachable.
   Count shared children separately; totals above the VM limit need no more
   precision. Optional fields include the cost of a boxed present value. */
enum { LAYOUT_NEW,LAYOUT_VISITING,LAYOUT_SAFE,LAYOUT_UNBOUNDED };
/* Only the verifier traverses type graphs. A ready image retains the
   bounded size in its own type table, never the traversal state. */
static unsigned char channel_state[MAX_NODES];
_Static_assert(MEMORY_LIMIT<INT_MAX,"channel size including overflow marker");
static unsigned channel_sum(size_t a,size_t b) {
    return a>MEMORY_LIMIT||b>MEMORY_LIMIT-a?MEMORY_LIMIT+1:(unsigned)(a+b);
}
/* One array stores a header, its element descriptors and the backing
   of each child. Saturate before multiplying, even for nested arrays.
   The child's admissibility is checked even for a zero-length array. */
static unsigned channel_array_bytes(unsigned count,unsigned child) {
    if(!count) return 0;
    unsigned stride=channel_sum(sizeof(Value),child);
    if(count>MEMORY_LIMIT/stride) return MEMORY_LIMIT+1;
    return channel_sum(sizeof(Allocation)+sizeof(ListStorage),(size_t)count*stride);
}
static int channel_element(Type root) {
    const unsigned chunk_bytes=channel_sum(sizeof(Allocation),FILE_CHUNK_LIMIT);
    if(channel_scalar(root)) return 1;
    if(types[root].family==F_FILE_CHUNK) {
        types[root].channel_bytes=chunk_bytes;
        return 1;
    }
    /* Include every possible box, even if this send contains none. */
    if(!channel_shape(root)) return 0;
    if(channel_state[root]) return channel_state[root]==LAYOUT_SAFE;
    /* Explicit frames avoid expanding shared subrecords exponentially or
       consuming the host call stack for chains of forward declarations. */
    typedef struct { Type type,pending; Node *field; unsigned bytes; } LayoutFrame;
    static LayoutFrame stack[MAX_NODES];
    int depth=1;
    stack[0]=(LayoutFrame){.type=root};
    while(depth) {
        LayoutFrame *f=&stack[depth-1];
        Type t=f->type;
        if(channel_state[t]==LAYOUT_NEW) {
            channel_state[t]=LAYOUT_VISITING;
            if(types[t].family==F_OPTION) {
                f->bytes=channel_sum(sizeof(Allocation),sizeof(Value));
                f->pending=types[t].first;
            } else if(channel_array(t)) {
                f->pending=types[t].first;
                types[t].channel_arrays=1;
            } else {
                Node *r=record_decls[t];
                f->field=r->child;
                if(r->slot) f->bytes=channel_sum(sizeof(Allocation)+sizeof(ListStorage),(size_t)r->slot*sizeof(Value));
            }
        }
        if(!f->pending&&f->field) {
            f->pending=f->field->declared; f->field=f->field->next;
        }
        Type child=f->pending;
        if(!child) {
            types[t].channel_bytes=channel_array(t)?
                channel_array_bytes(types[t].array_length,f->bytes):f->bytes;
            channel_state[t]=LAYOUT_SAFE; --depth;
        } else if(types[child].family==F_FILE_CHUNK) {
            f->bytes=channel_sum(f->bytes,chunk_bytes);
            f->pending=0;
        } else if(channel_scalar(child)) {
            f->pending=0;
        } else if(types[child].family!=F_RECORD&&types[child].family!=F_OPTION&&!channel_array(child)) {
            channel_state[t]=LAYOUT_UNBOUNDED; --depth;
        } else if(channel_state[child]==LAYOUT_NEW) {
            stack[depth++]=(LayoutFrame){.type=child};
        } else if(channel_state[child]==LAYOUT_SAFE) {
            types[t].channel_arrays|=types[child].channel_arrays;
            f->bytes=channel_sum(f->bytes,types[child].channel_bytes); f->pending=0;
        } else {
            channel_state[t]=LAYOUT_UNBOUNDED; --depth;
        }
    }
    return channel_state[root]==LAYOUT_SAFE;
}
/* Both source and OBC have checked the name and the available type
   number. Initialize the entire descriptor before resolving fields. */
static void register_record_type(Node *n) {
    n->record_type=type_count++;
    types[n->record_type]=(TypeInfo){.family=F_RECORD,.spelling=n->module?qualified_spelling(n,n->name):n->name};
    record_decls[n->record_type]=n;
}
static void prepare_record_types(void) {
    for(Node *n=roots;n;n=n->next) if(n->kind==K_RECORD) {
        reading_owner=n; parse_fields(n); attach_import(n);
        if(find_record(n->name,NULL,n->module,n->unit)) om_fail("E_NAME","묶음 이름이 중복됩니다: %s",n->name);
        if(type_count>=type_capacity) om_fail("E_RESOURCE","자료형 수 한도를 넘었습니다.");
        register_record_type(n);
#ifdef OMNIS_BOOTSTRAP_NATIVE
        if(indexed_roots) index_root(&record_roots,n,n->record_type);
#endif
    }
    for(int i=0;i<node_count;++i) {
        Node *n=nodes[i];
        Node *owner=n;
        while(owner->parent) owner=owner->parent;
        reading_owner=owner;
        if(n->kind!=K_RECORD||n->parent) parse_fields(n);
        if(n->kind==K_FUNCTION&&!n->parent) attach_import(n);
    }
    reading_owner=NULL;
    for(Node *n=roots;n;n=n->next) if(n->kind==K_RECORD) {
        for(Node *f=n->child;f;f=f->next) {
            location(f); check_type_access(n,f->declared,1);
            location(f);
            if(f->kind!=K_FIELD||f->child) om_fail("E_STRUCTURE","묶음의 자식은 칸 선언이어야 합니다.");
            for(Node *other=n->child;other!=f;other=other->next)
                if(equal(other->name,f->name)) om_fail("E_NAME","같은 묶음에 칸 이름이 겹칩니다: %s",f->name);
#ifdef OM_GROW_DOCUMENT
            if(n->slot==MAX_NODES) om_fail("E_RESOURCE","한 묶음의 칸 수 한도를 넘었습니다.");
#endif
            f->slot=n->slot++;
        }
    }
    refresh_record_traits();
    for(Type t=FIRST_COMPOUND;t<type_count;++t) if(channel_end(types[t].family)&&!channel_element(types[t].first)) {
        Type leaf=channel_content(types[t].first);
        if(types[leaf].family==F_RECORD) location(record_decls[leaf]);
        om_fail("E_CHANNEL_TYPE","이 묶음 안에 크기가 정해지지 않은 값 또는 실행 권한이 있습니다.");
    }
}
static void refresh_record_traits(void) {
    /* A recursive schema has a finite value when it has a base case such
       as none or an empty list. Properties grow from the empty solution. */
    int changed;
    do {
        changed=0;
        for(Type t=FIRST_COMPOUND;t<type_count;++t) {
            om_tick(); TypeTraits next;
            if(types[t].family==F_RECORD) {
                next=(TypeTraits){1,0,0};
                for(Node *f=record_decls[t]->child;f;f=f->next) {
                    TypeTraits part=traits[f->declared]; next.finite&=part.finite; next.unknown|=part.unknown;
                    f->field_offset=next.width;
                    next.width+=part.width;
                    if(next.width>OM_RESULT_FIELDS) next.width=OM_RESULT_FIELDS+1;
                }
            } else if(types[t].family==F_ARRAY) next=array_traits(types[t].first,types[t].array_length);
            else next=compound_traits(types[t].family,types[t].first,types[t].second);
            if(next.finite!=traits[t].finite||next.unknown!=traits[t].unknown||next.width!=traits[t].width) {
                traits[t]=next; changed=1;
            }
        }
    } while(changed);
    for(Node *n=roots;n;n=n->next) if(n->kind==K_RECORD&&!traits[n->record_type].finite) {
        location(n); om_fail("E_TYPE","'%s' 묶음의 필수 칸이 끝없이 이어집니다. 끝을 표현할 종류가 필요합니다.",n->name);
    }
}
static void require_arity(Function *f,int count) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(planned_fills?check_arity(f->params,count):count==f->params) return;
#else
    if(count==f->params) return;
#endif
    om_fail("E_ARGUMENT","%s 함수에는 인자 %d개가 필요합니다.",f->name,f->params);
}
/* Do not look ahead at other arguments: the current value's type error
   precedes any later duplicate or missing-field diagnostic. */
static void require_assignment(int input,Node *decl,int named,int used) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(planned_fills) {
        int result=check_fill(input,named,used);
        if(result==OM_FILL_ALLOW) return;
        named=result!=OM_FILL_LABEL;
    } else
#endif
    if((input || named) && !used) return;
    if(input) om_fail("E_ARGUMENT","같은 입력을 두 번 전달했습니다.");
    if(!named) om_fail("E_ARGUMENT","묶음을 만들 때는 칸마다 이름을 써 주세요.");
    om_fail("E_ARGUMENT","'%s' 칸을 두 번 채웠습니다.",decl->name);
}
static void require_completion(Node *record,int copying,const unsigned char *seen) {
    Node *missing=NULL;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(planned_fills) missing=first_missing(record,copying,seen);
    else
#endif
    if(!copying) for(Node *f=record->child;f;f=f->next)
        if(!seen[f->slot] && run_types()[f->declared].family!=F_OPTION) { missing=f; break; }
    if(missing) om_fail("E_ARGUMENT","'%s' 묶음의 필수 칸 '%s'을 채워 주세요.",record->name,missing->name);
}
static Node *record_field(Node *record,const char *name,Reference *ref) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(indexed_members) {
        if(member_slot(record,name,ref,record->slot)>=0) return ref->declaration;
    } else
#endif
#ifdef OMNIS_BOOTSTRAP_BIND
    if(call_contracts) {
        /* Scratch is reused only until the synchronous VM call returns. */
        static const char *keys[MAX_NODES];
        static Node *fields[MAX_NODES];
        int count=0;
        for(Node *field=record->child;field;field=field->next) {
            keys[count]=ref->id?field->id:field->name; fields[count++]=field;
        }
        ++call_positions;
        int slot=om_call_slot(keys,count,ref->id?ref->id:name);
        if(slot>=0) { ref->declaration=fields[slot]; return fields[slot]; }
    } else
#endif
    for(Node *f=record->child;f;f=f->next) if(matches_reference(f,name,ref->id)) {
        ref->declaration=f; return f;
    }
    if(ref->id) om_fail("E_ID","'%s' 묶음에 속한 칸 번호가 아닙니다.",record->name);
    om_fail("E_FIELD","'%s' 묶음에 '%s' 칸이 없습니다.",record->name,name);
}
