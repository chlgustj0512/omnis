/* The same Omnis resolver is shared with the independent source queries.
   Keys cross the ABI only within a single function, never between revisions. */
static int name_entry=-1;
static void prepare_names(void) {
    if(request_source==2) {
        int present=0;
        for(int i=0;i<function_count;++i) {
            Node *n=functions[i].node;
            if(!n->unit && n->module && equal(n->module,"이름연결")) { present=1; break; }
        }
        if(!present) return;
    }
    name_entry=find_callable("이름연결::지역선택");
    Function *f=&functions[name_entry];
    contract_require(f->params==2);
    Type list=f->inputs[1]->declared,path=compound_type(F_LIST,TY_INTEGER,0);
    contract_require(types[list].family==F_LIST);
    source_record(f->inputs[0]->declared,10,(const char*[]){"file","path","role","word","identity",
                  "spaceId","qualifier","builtin","receiverType","recordCall"},
                  (Type[]){TY_INTEGER,path,TY_TEXT,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_BOOLEAN,TY_INTEGER,TY_BOOLEAN});
    source_record(types[list].first,9,(const char*[]){"node","file","path","kind","word","identity",
                  "spaceId","visible","parentNode"},
                  (Type[]){TY_INTEGER,TY_INTEGER,path,TY_TEXT,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_BOOLEAN,TY_INTEGER});
    source_record(f->result,2,(const char*[]){"state","node"},(Type[]){TY_TEXT,TY_INTEGER});
    fold_require_pure(&name_entry,1);
}
int om_names_available(void) { return name_entry>=0; }

static Value name_record(Type type,const OmLocalName *row,int use) {
    contract_require(row->depth>0 && row->depth<=OM_ROW_DEPTH);
    unsigned size=use?10:9;
    Value v={.type=type,.length=size,.storage=list_storage(size,size)};
    v.storage->used=size;
    Value *p=v.storage->items;
    if(!use) *p++=natural(row->node);
    /* A function is wholly contained in one file and has no module imports
       of local names. All candidates and the use share that one file. */
    p[0]=natural(1);
    p[1]=(Value){.type=core_records[type].fields[use?1:2]};
    for(int j=0;j<row->depth;++j) p[1]=append_list(p[1],natural(row->path[j]));
    p[2]=string_arg(row->kind);
    p[3]=natural(row->word);
    p[4]=natural(row->identity);
    p[5]=natural(0);
    if(use) {
        p[6]=natural(0); p[7]=truth(0); p[8]=natural(0); p[9]=truth(0);
    } else {
        p[6]=truth(0); p[7]=natural(0);
    }
    return v;
}

int om_resolve_name(const OmLocalName *use,const OmLocalName *candidates,int count) {
    contract_require(name_entry>=0 && count>=0 && count<=OM_ORIGIN_LIMIT);
    Function *fn=&functions[name_entry];
    Value args[2]={{0},{.type=fn->inputs[1]->declared}};
    GcRoot keep;
    gc_push(&keep,args,2);
    args[0]=name_record(fn->inputs[0]->declared,use,1);
    for(int i=0;i<count;++i)
        args[1]=append_list(args[1],name_record(types[args[1].type].first,&candidates[i],0));
    Value result=fold_call(name_entry,args);
    Value *fields=result.storage->items;
    const char *state=fields[0].text;
    int node=bounded(fields[1],OM_ORIGIN_LIMIT),answer=OM_LOCAL_MISSING;
    if(equal(state,"found") || equal(state,"E_IMMUTABLE")) {
        int i=0;
        while(i<count && candidates[i].node!=node) ++i;
        contract_require(node>0 && i<count);
        if(equal(state,"found")) answer=node-1;
        else {
            contract_require(equal(use->kind,"write") && !equal(candidates[i].kind,"var"));
            answer=OM_LOCAL_IMMUTABLE;
        }
    } else contract_require(!node && equal(state,use->identity?"E_ID":"E_NAME"));
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return answer;
}
