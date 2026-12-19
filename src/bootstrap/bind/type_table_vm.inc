/* This bridge moves only bounded fields between the file reader and the
   isolated VM. The VM decodes a raw byte window and returns typed cells. */
static int table_fn=-1,header_fn=-1;
static void prepare_types(void) {
    if(legacy_module_missing("자료표")) return;
    contract_require(om_body_ready());
    int fn=find_callable("자료표::조각읽기");
    Function *f=functions+fn;
    contract_require(f->params==2 && types[f->result].family==F_RESULT && types[f->result].second==TY_TEXT);
    source_record(f->inputs[0]->declared,13,
        (const char*[]){"version","machine","tasks","level","arrays","origins","phase","total","index","family","first","left","declarations"},
        (Type[]){TY_INTEGER,TY_INTEGER,TY_BOOLEAN,TY_INTEGER,TY_BOOLEAN,TY_INTEGER,TY_INTEGER,
                 TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER});
    contract_require(layout_row_type(fn,1,2)==TY_INTEGER);
    Type r=types[f->result].first;
    contract_require(types[r].family==F_RECORD && core_records[r].count==9);
    Type list=core_records[r].fields[8];
    contract_require(types[list].family==F_LIST);
    source_record(r,9,(const char*[]){"phase","total","index","family","first","left","declarations","used","cells"},
        (Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,list});
    source_record(types[list].first,4,(const char*[]){"offset","size","number","step"},
        (Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER});
    fold_require_pure(&fn,1);
    table_fn=fn;
    if(legacy_module_missing("함수표")) return;
    fn=find_callable("함수표::조각읽기");
    f=functions+fn;
    contract_require(f->params==2 && types[f->result].family==F_RESULT && types[f->result].second==TY_TEXT);
    source_record(f->inputs[0]->declared,9,
        (const char*[]){"version","origins","types","phase","total","index","params","left","declarations"},
        (Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER});
    contract_require(layout_row_type(fn,1,2)==TY_INTEGER);
    source_record(types[f->result].first,8,
        (const char*[]){"phase","total","index","params","left","declarations","used","words"},
        (Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,list});
    fold_require_pure(&fn,1);
    header_fn=fn;
}
int om_headers_ready(void) { return header_fn>=0; }
int om_types_ready(void) { return table_fn>=0; }
int om_type_chunk(OmTypeTable *t,const unsigned char *bytes,int n) {
    contract_require(om_types_ready() && n>0 && n<=OM_TYPE_WINDOW+OM_TYPE_LOOKAHEAD);
    int fn=t->headers?header_fn:table_fn;
    contract_require(fn>=0);
    Function *f=functions+fn;
    Value args[2]={layout_list(f->inputs[0]->declared,t->headers?9:13),{0}};
    GcRoot keep; gc_push(&keep,args,2);
    Value *c=args[0].storage->items;
    if(t->headers) {
        c[0]=natural(t->version);c[1]=natural(t->origins);c[2]=natural(t->type_limit);
        c[3]=natural(t->phase);c[4]=natural(t->total);c[5]=natural(t->index);
        c[6]=natural(t->params);c[7]=natural(t->left);c[8]=natural(t->declarations);
    } else {
        c[0]=natural(t->version);c[1]=natural(t->machine);c[2]=truth(t->tasks);
        c[3]=natural(t->level);c[4]=truth(t->arrays);c[5]=natural(t->origins);
        c[6]=natural(t->phase);c[7]=natural(t->total);c[8]=natural(t->index);
        c[9]=natural(t->family);c[10]=natural(t->first);c[11]=natural(t->left);c[12]=natural(t->declarations);
    }
    args[1]=layout_list(f->inputs[1]->declared,n);
    for(int i=0;i<n;++i) args[1].storage->items[i]=natural(bytes[i]);
    Value reply=fold_call(fn,args);
    contract_require(reply.tag==V_OK || reply.tag==V_ERR);
    if(reply.tag==V_OK) {
        Value *r=unwrap(reply).storage->items;
        int limit=t->headers?t->origins:MAX_NODES;
        t->phase=bounded(r[0],OM_TYPE_END);t->total=bounded(r[1],limit);t->index=bounded(r[2],limit);
        if(t->headers) t->params=bounded(r[3],MAX_PARAMS);
        else { t->family=bounded(r[3],F_ARRAY);t->first=bounded(r[4],MAX_NODES); }
        int k=t->headers?4:5;
        t->left=bounded(r[k],t->headers?OM_ORIGIN_LIMIT:MAX_NODES);
        t->declarations=bounded(r[k+1],t->origins);
        t->used=bounded(r[k+2],1048576+n);
        Value cells=r[k+3];
        contract_require(cells.length>0 && cells.length<=OM_TYPE_WINDOW);
        t->count=(int)cells.length;
        for(int j=0;j<t->count;++j) {
            Value *v=cells.storage->items[j].storage->items;
            t->cells[j]=(OmTypeCell){bounded(v[0],OM_TYPE_WINDOW-1),bounded(v[1],3),
                                      bounded(v[2],1048576),bounded(v[3],OM_TYPE_END-1)};
        }
    }
    gc_pop(&keep);release_since(gc_base,gc_base_bytes);
    return reply.tag==V_OK;
}

static int find_fn=-1;
static void prepare_find(void) {
    if(legacy_module_missing("위치표")) return;
    int fn=find_callable("위치표::일치");
    Type row=layout_row_type(fn,1,2),result=functions[fn].result;
    source_record(functions[fn].inputs[0]->declared,4,
        (const char*[]){"result","token","first","second"},(Type[]){TY_INTEGER,TY_TEXT,TY_INTEGER,TY_INTEGER});
    source_record(row,5,(const char*[]){"pc","result","token","first","second"},
                  (Type[]){TY_INTEGER,TY_INTEGER,TY_TEXT,TY_INTEGER,TY_INTEGER});
    contract_require(types[result].family==F_RESULT && types[result].second==TY_TEXT);
    source_record(types[result].first,2,(const char*[]){"count","pc"},(Type[]){TY_INTEGER,TY_INTEGER});
    fold_require_pure(&fn,1);
    find_fn=fn;
}
static void find_fields(Value *v,const OmFindRow *r) {
    v[0]=natural(r->result);v[1]=string_arg(r->token);v[2]=natural(r->first);v[3]=natural(r->second);
}
int om_find_rows(const OmFindRow *q,const OmFindRow *rows,int n,int *pc) {
    contract_require(find_fn>=0 && n>0 && n<=OM_FIND_LIMIT);
    Function *f=functions+find_fn;
    Value args[2]={layout_list(f->inputs[0]->declared,4),{0}};
    GcRoot keep;gc_push(&keep,args,2);
    find_fields(args[0].storage->items,q);
    args[1]=layout_list(f->inputs[1]->declared,n);
    for(int i=0;i<n;++i) {
        Value *r=layout_row(args+1,i,5);
        r[0]=natural(rows[i].pc);
        find_fields(r+1,rows+i);
    }
    Value answer=fold_call(find_fn,args);
    contract_require(answer.tag==V_OK);
    Value *v=unwrap(answer).storage->items;
    int count=bounded(v[0],n);
    *pc=bounded(v[1],rows[n-1].pc);
    contract_require((count==1)==(*pc!=0));
    gc_pop(&keep);release_since(gc_base,gc_base_bytes);
    return count;
}
