/* A transaction selects addresses from the checked base revision. Links can
   change while the old source spans, IDs and resolved references stay put. */
typedef struct {
    const char *source,*address,*contract;
    const char *old_id;
    Kind kind;
    int key,moved,removed,generated;
} EditRow;
typedef struct {
    EditRow *rows,**order;
    int original_count,count,capacity;
    Buffer source;
} TreeEdit;

static EditRow *edit_row(TreeEdit *edit,Node *n) { return &edit->rows[n->document_index]; }
static void remember_rows(TreeEdit *edit,int first,const char *source) {
#ifdef OM_GROW_DOCUMENT
    if(node_count>edit->capacity) {
        int capacity=edit->capacity?edit->capacity:16;
        while(capacity<node_count) capacity*=2;
        EditRow *rows=om_alloc((size_t)capacity*sizeof(*rows));
        if(first) memcpy(rows,edit->rows,(size_t)first*sizeof(*rows));
        edit->rows=rows;
        edit->capacity=capacity;
    }
#endif
    for(int k=first;k<node_count;++k) {
        Node *n=nodes[k];
        *edit_row(edit,n)=(EditRow){.source=source,.key=n->path[n->depth-1],
                                    .old_id=first?NULL:n->id,.kind=n->kind,.moved=first!=0};
    }
}
static Node *edit_selector(TreeEdit *edit,const char *selector) {
    Node *n=selected_declaration(selector);
    if(!n||!edit_row(edit,n)->old_id) om_fail("E_ID","기준 판본에 문장 '%s'이 없습니다.",selector);
    location(n);
    for(Node *p=n;p;p=p->parent)
        if(edit_row(edit,p)->removed) om_fail("E_EDIT","이미 제거한 문장이나 그 자식입니다.");
    return n;
}
static Node **tree_link(Node *n) {
    Node **link=n->parent?&n->parent->child:&roots;
    while(*link&&*link!=n) link=&(*link)->next;
    if(!*link) om_fail("E_INTERNAL","부모에서 편집할 문장을 찾을 수 없습니다.");
    return link;
}
static void detach_node(Node *n) {
    *tree_link(n)=n->next;
    n->next=NULL; n->parent=NULL;
}
static Node *parse_fragment(TreeEdit *edit,char *text) {
    if(!strncmp(text,"@package ",9)) om_fail("E_EDIT","삽입 조각에는 패키지 머리말을 넣을 수 없습니다.");
    int first=node_count;
    Node *base=roots; roots=NULL;
    parse_document(text);
    Node *fragment=roots; roots=base;
    if(!fragment) om_fail("E_EDIT","삽입할 문장이 없습니다.");
    remember_rows(edit,first,text);
    /* Numeric jumps are local to the fragment. Resolve them before nesting.
       A bare jump or an explicit UUID resolves in the final context. */
    for(int k=first;k<node_count;++k) {
        Node *n=nodes[k];
        if(n->kind!=K_BREAK&&n->kind!=K_CONTINUE) continue;
        location(n); parse_fields(n);
        if(n->target) resolve_jump(n);
    }
    return fragment;
}
static Node *read_fragment(TreeEdit *edit,const char *path) {
    tool_document_location(path);
    return parse_fragment(edit,read_source(path));
}
static void place_nodes(TreeEdit *edit,int insert,const char *item,const char *where,const char *anchor,Node *fragment) {
    int first=equal(where,"first"),last=equal(where,"last");
    int before=equal(where,"before"),after=equal(where,"after");
    if(!first&&!last&&!before&&!after) om_fail("E_EDIT","위치는 before, after, first, last 중 하나입니다.");
    int top=insert&&last&&equal(anchor,"roots");
    Node *target=top?NULL:edit_selector(edit,anchor);
    Node *parent=(before||after)?target->parent:target;
    if(!top&&!parent) om_fail("E_EDIT","최상위 선언은 고정 번호 순서입니다. 추가할 때는 last roots를 쓰세요.");
    Node *list;
    if(insert) list=fragment?fragment:read_fragment(edit,item);
    else {
        list=edit_selector(edit,item);
        if(!list->parent) om_fail("E_EDIT","최상위 선언은 본문 안으로 옮길 수 없습니다.");
        for(Node *p=target;p;p=p->parent)
            if(p==list) om_fail("E_EDIT","자기 자신이나 자식을 이동 기준으로 쓸 수 없습니다.");
        edit_row(edit,list)->moved=1;
        detach_node(list);
    }
    Node **link=top?&roots:&parent->child;
    if(before) link=tree_link(target);
    if(after) link=&target->next;
    if(last) while(*link) link=&(*link)->next;
    Node *tail=list;
    for(Node *n=list;n;n=n->next) { n->parent=parent; tail=n; }
    tail->next=*link; *link=list;
}
static void wrap_siblings(TreeEdit *edit,const char *start,const char *end,const char *file) {
    Node *first=edit_selector(edit,start),*last=edit_selector(edit,end);
    if(!first->parent||first->parent!=last->parent)
        om_fail("E_EDIT","같은 부모 안에서 반복할 첫 문장과 끝 문장을 고르세요.");
    Node *n=first;
    while(n&&n!=last) n=n->next;
    if(!n) om_fail("E_EDIT","반복할 첫 문장이 끝 문장보다 뒤에 있습니다.");
    Node *loop=read_fragment(edit,file);
    if(loop->kind!=K_LOOP||loop->next||loop->child)
        om_fail("E_EDIT","묶을 반복의 머리 문장 하나가 필요합니다.");
    edit_row(edit,loop)->key=edit_row(edit,first)->key;
    loop->parent=first->parent;
    *tree_link(first)=loop;
    loop->child=first; loop->next=last->next; last->next=NULL;
    for(n=first;n;n=n->next) n->parent=loop;
}

/* A key k at zero-based position i leaves k-i-1 free positions on the
   left. Retained keys must have nondecreasing slack, bounded by total free
   space. A longest such subsequence keeps the most untouched sibling keys. */
static void order_siblings(TreeEdit *edit,Node *list) {
    int count=0,previous=0,ordered=1;
    for(Node *n=list;n;n=n->next) {
        int key=edit_row(edit,n)->key;
        if(key<=previous) ordered=0;
        previous=key; ++count;
    }
    if(ordered) return;
    Allocation *base=allocations; size_t base_bytes=allocated;
    EditRow **rows=om_alloc((size_t)count*sizeof(*rows));
    int *tail=om_alloc((size_t)count*sizeof(int)),*prev=om_alloc((size_t)count*sizeof(int));
    int length=0,i=0;
    for(Node *n=list;n;n=n->next,++i) {
        rows[i]=edit_row(edit,n);
        int slack=rows[i]->key-i-1;
        if(rows[i]->moved||slack<0||slack>1000000-count) continue;
        int lo=0,hi=length;
        while(lo<hi) {
            int mid=lo+(hi-lo)/2,j=tail[mid];
            if(rows[j]->key-j-1<=slack) lo=mid+1;
            else hi=mid;
        }
        prev[i]=lo?tail[lo-1]:-1; tail[lo]=i;
        if(lo==length) ++length;
    }
    int right=count,upper=1000001,left=length?tail[length-1]:-1;
    for(;;) {
        int lower=left<0?0:rows[left]->key;
        for(i=left+1;i<right;++i) {
            int key=rows[i]->key,maximum=upper-(right-i);
            if(key<=lower) key=lower+1;
            if(key>maximum) key=maximum;
            rows[i]->key=lower=key;
        }
        if(left<0) break;
        right=left; upper=rows[left]->key; left=prev[left];
    }
    release_since(base,base_bytes);
}
static const char *row_contract(Node *n) {
    Buffer b={0}; write_attributes(&b,n);
    if(n->binding_type) write_type(&b,n->binding_type);
    return b.data;
}
static void render_tree(TreeEdit *edit,Node *list,int depth) {
    if(!list) return;
    if(depth>OM_PATH_DEPTH) om_fail("E_RESOURCE","이동 후 구조번호 깊이가 한도를 넘습니다.");
    if(depth>1) order_siblings(edit,list);
    int root=0;
    for(Node *n=list;n;n=n->next) {
        location(n);
        EditRow *row=edit_row(edit,n);
        row->address=n->parent?child_address(edit_row(edit,n->parent)->address,row->key):child_address(NULL,++root);
        edit->order[edit->count++]=row;
        if(row->old_id) row->contract=row_contract(n);
        const char *source=row->source;
        size_t start=number_start(source,n);
        while(!space(source[start])) ++start;
        append(&edit->source,row->address);
        if(!row->old_id&&(n->kind==K_BREAK||n->kind==K_CONTINUE)&&n->target) {
            Reference jump=n->target_site;
            append_bytes(&edit->source,source+start,jump.start-start);
            json_string(&edit->source,edit_row(edit,jump.declaration)->address);
            start=jump.end;
        }
        append_bytes(&edit->source,source+start,n->source_end-start);
        append(&edit->source,"\n");
        render_tree(edit,n->child,depth+1);
    }
}
/* Concurrent inserts may mint different fresh UUIDs. Normalize only IDs left
   unspecified in this request, in memory. Require exact canonical bytes after
   pairing; even a changed reference or a different position rejects a retry. */
static void pair_insertions(TreeEdit *edit,Node *draft,Node *saved) {
    if(edit->order[draft->document_index]->generated) {
        if(equal(saved->id,package_id)) edit_conflict();
        for(int j=0;j<edit->original_count;++j)
            if(equal(edit->rows[j].old_id,saved->id)) edit_conflict();
        saved->id=draft->id;
    } else if(!equal(saved->id,draft->id)) edit_conflict();
    Node *a=draft->child,*b=saved->child;
    while(a&&b) { pair_insertions(edit,a,b); a=a->next; b=b->next; }
    if(a||b) edit_conflict();
}
static int commit_insertions(TreeEdit *edit,const char *destination) {
    Node *draft=roots;
    char *stored=verified_edit(destination);
    size_t length=strlen(stored);
    if(!publish_bytes(destination,stored,(DWORD)length,0,1)) {
        size_t bytes;
        char *other=read_file_bytes(destination,ONS_LIMIT,&bytes);
        if(bytes!=length||other[0]!='{'||memchr(other,0,bytes)) edit_conflict();
        reset_document(); (void)load_package(source_text(other,bytes));
        tool_document_location(destination);
        if(node_count!=edit->count) edit_conflict();
        /* The same name may exist in two modules. Preserved IDs identify
           old roots; a newly generated root has its module and declaration name. */
        for(Node *a=draft;a;a=a->next) {
            Node *b=roots;
            int fresh=edit->order[a->document_index]->generated;
            while(b&&!(fresh?(b->kind==a->kind&&same_module(b->module,a->module)&&equal(b->name,a->name)):equal(b->id,a->id)))
                b=b->next;
            if(!b) edit_conflict();
            pair_insertions(edit,a,b);
        }
        if(!equal(serialize_package(),stored)) edit_conflict();
    }
    puts(loaded_revision); return 0;
}
/* Materialize a normal, editable two-input function. The adapter is invoked
   only on the true branch. Reuse the checked input type's exact source span,
   which includes nominal type IDs and any nested generic constructors. */
static void insert_guard_function(TreeEdit *edit,const char *base,const char *selector,const char *spelling) {
    Node *target=edit_selector(edit,selector);
    int idx=0; while(idx<function_count&&functions[idx].node!=target) ++idx;
    if(idx==function_count||functions[idx].params!=1||functions[idx].result!=functions[idx].inputs[0]->declared)
        om_fail("E_TYPE","같은 자료형의 값 하나를 받아 돌려주는 정정 함수를 지정하세요.");
    const char *name=identifier(spelling);
    if(!target->module&&entry_name(name)) om_fail("E_ENTRY","조건 함수에는 별도 이름을 지정하세요.");
    SourceField span=editable_field(functions[idx].inputs[0],"type");
    const char *type=om_copy(base+span.start,span.end-span.start);
    Buffer s={0};
    append(&s,"1 function name:"); append(&s,quote_name(name,'"'));
    if(target->module) {
        append(&s," module:"); append(&s,quote_name(target->module,'"'));
        append(&s," visibility:"); append(&s,visibility_names[target->visibility]);
    }
    append(&s,"\n1-1 input name:원래값 type:"); append(&s,type);
    append(&s,"\n1-2 input name:적용여부 type:boolean\n1-3 output type:"); append(&s,type);
    append(&s,"\n1-4 if value:적용여부\n1-4-1 then\n1-4-1-1 return value:");
    append(&s,quote_name(target->name,96)); append(&s,"@"); json_string(&s,target->id);
    append(&s,"(원래값)\n1-4-2 else\n1-4-2-1 return value:원래값\n");
    place_nodes(edit,1,NULL,"last","roots",parse_fragment(edit,s.data));
}
static int edit_tree(int argc,char **argv,int dense) {
#ifdef OM_GROW_DOCUMENT
    TreeEdit edit={0};
#else
    TreeEdit edit={.rows=om_alloc(MAX_NODES*sizeof(EditRow)),
                   .order=om_alloc(MAX_NODES*sizeof(EditRow *))};
#endif
    Allocation *begin=allocations; size_t begin_bytes=allocated;
    int guard=equal(argv[1],"guard-function");
    if(guard) track_edit_fields=1;
    char *base=edit_base(argv[2],argv[3]);
    if(guard) track_edit_fields=0;
    edit.original_count=node_count;
    remember_rows(&edit,0,base);
    if(dense) dense_labels(roots,NULL,NULL);
    if(guard) insert_guard_function(&edit,base,argv[5],argv[6]);
    for(int k=guard?argc:5;k<argc;) {
        tool_document_location(argv[2]);
        const char *operation=argv[k++];
        if(equal(operation,"remove")&&k<argc) {
            Node *n=edit_selector(&edit,argv[k++]);
            edit_row(&edit,n)->removed=1;
            detach_node(n);
        } else if((equal(operation,"move")||equal(operation,"insert"))&&argc-k>=3) {
            place_nodes(&edit,equal(operation,"insert"),argv[k],argv[k+1],argv[k+2],NULL);
            k+=3;
        } else if(equal(operation,"wrap")&&argc-k>=3) {
            wrap_siblings(&edit,argv[k],argv[k+1],argv[k+2]);
            k+=3;
        } else om_fail("E_EDIT","move·insert·remove·wrap의 인수를 확인하세요.");
    }
    /* Base comes from the canonical reader, including the package header. */
    append_bytes(&edit.source,base,(size_t)(strchr(base,'\n')+1-base));
#ifdef OM_GROW_DOCUMENT
    edit.order=om_alloc((size_t)node_count*sizeof(*edit.order));
#endif
    render_tree(&edit,roots,1);
    if(edit.source.length>1024*1024) om_fail("E_RESOURCE","편집한 문서가 소스 한도를 넘습니다.");
    /* Release the entire base tree before checking the new one. Retain the
       identity of removed rows too, so inserts cannot impersonate them. */
    Allocation *end=allocations; size_t end_bytes=allocated;
    char *updated=om_copy(edit.source.data,edit.source.length);
#ifdef OM_GROW_DOCUMENT
    /* Move only the old identity and contract rows past the release point.
       Rebase the rendered order while its old storage is still live. */
    EditRow *rows=om_alloc((size_t)node_count*sizeof(*rows));
    memcpy(rows,edit.rows,(size_t)node_count*sizeof(*rows));
    EditRow **order=om_alloc((size_t)edit.count*sizeof(*order));
    for(int k=0;k<edit.count;++k) order[k]=rows+(edit.order[k]-edit.rows);
    edit.rows=rows; edit.order=order;
#endif
    for(int k=0;k<node_count;++k) {
        EditRow *row=&edit.rows[k];
        if(row->old_id) row->old_id=om_copy(row->old_id,36);
        if(row->contract) row->contract=om_copy(row->contract,strlen(row->contract));
        row->source=row->address=NULL;
    }
    edit.source=(Buffer){0};
    reset_document(); tool_document_location(argv[4]);
    discard_between(begin,begin_bytes,end,end_bytes);
    parse_document(updated); check_document();
    if(node_count!=edit.count) om_fail("E_EDIT","편집한 문장의 경계가 바뀌었습니다.");
    int generated=0;
    for(int k=0;k<node_count;++k)
        if(!nodes[k]->id) { edit.order[k]->generated=1; generated=1; }
    ensure_package_ids();
    for(int k=0;k<node_count;++k) {
        Node *n=nodes[k]; EditRow *row=edit.order[k]; location(n);
        if(!row->old_id) {
            if(equal(n->id,package_id)) om_fail("E_ID","패키지 번호를 문장 번호로 다시 쓸 수 없습니다.");
            for(int j=0;j<edit.original_count;++j)
                if(equal(n->id,edit.rows[j].old_id))
                    om_fail("E_ID","새 문장에 기존 문장의 고정 번호를 다시 쓸 수 없습니다.");
        } else if(!equal(n->id,row->old_id)||n->kind!=row->kind||
                  !equal(row_contract(n),row->contract))
            om_fail("E_EDIT","기존 문장의 참조 대상이나 자료형이 달라집니다.");
    }
    return generated?commit_insertions(&edit,argv[4]):commit_edit(argv[4]);
}
