/* Host bucket order is declaration order, never priority by text. The
   resolver compares the full spelling or UUID and handles module aliases. */
static int root_entry=-1;
static int legacy_without(const char *entry) {
    if(request_source!=2) return 0;
    for(int i=0;i<function_count;++i) {
        Node *n=functions[i].node;
        if(!n->unit && n->module && equal(n->module,"호출계약") && equal(n->name,entry)) return 0;
    }
    return 1;
}
static void prepare_roots(void) {
    if(legacy_without("공간선택")) return;
    root_entry=find_callable("호출계약::공간선택");
    Function *f=functions+root_entry;
    contract_require(f->params==2 && f->result==compound_type(F_OPTION,TY_INTEGER,0));
    Type choices=f->inputs[1]->declared;
    contract_require(types[choices].family==F_LIST);
    source_record(f->inputs[0]->declared,5,(const char*[]){"word","identity","unit","scope","localOnly"},
                  (Type[]){TY_TEXT,TY_TEXT,TY_INTEGER,TY_TEXT,TY_BOOLEAN});
    source_record(types[choices].first,5,(const char*[]){"word","identity","unit","moduleName","aliasName"},
                  (Type[]){TY_TEXT,TY_TEXT,TY_INTEGER,TY_TEXT,TY_TEXT});
    fold_require_pure(&root_entry,1);
}
int om_roots_available(void) { return root_entry>=0; }
static Value root_record(Type type,const OmRootName *row,int query,int local_only) {
    Value v={.type=type,.length=5,.storage=list_storage(5,5)};
    v.storage->used=5;
    Value *p=v.storage->items;
    p[0]=string_arg(row->word?row->word:"");
    p[1]=string_arg(row->identity?row->identity:"");
    p[2]=natural(row->unit);
    p[3]=string_arg(row->module?row->module:"");
    p[4]=query?truth(local_only):string_arg(row->alias?row->alias:"");
    return v;
}
int om_pick_root(const OmRootName *query,int local_only,const OmRootName *rows,int count) {
    contract_require(root_entry>=0 && count>0 && count<=MAX_NODES);
    Function *f=functions+root_entry;
    Value args[2]={{0},{.type=f->inputs[1]->declared}};
    GcRoot keep;
    gc_push(&keep,args,2);
    args[0]=root_record(f->inputs[0]->declared,query,1,local_only);
    args[1].storage=list_storage(count,count);
    for(int i=0;i<count;++i) {
        args[1].storage->items[i]=root_record(types[args[1].type].first,rows+i,0,0);
        args[1].storage->used=++args[1].length;
    }
    Value result=fold_call(root_entry,args);
    int index=-1;
    if(result.tag==V_SOME) {
        index=bounded(unwrap(result),count)-1;
        contract_require(index>=0);
    } else contract_require(result.tag==V_NONE);
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return index;
}
