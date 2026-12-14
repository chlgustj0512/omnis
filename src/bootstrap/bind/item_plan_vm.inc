/* Only counts and addresses cross this boundary. Signed arbitrary-precision
   values stay in the checked AST. The VM never sees a filename or pointer. */
static int item_fn=-1;
static void prepare_items(void) {
    if(legacy_module_missing("목록수정")) return;
    int fn=find_callable("목록수정::위치계획");
    Type row=layout_row_type(fn,0,1),r=functions[fn].result;
    source_record(row,6,(const char*[]){"site","want","size","hits","chosen","same"},
                  (Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_BOOLEAN});
    contract_require(types[r].family==F_RESULT && types[r].first==compound_type(F_LIST,TY_INTEGER,0));
    source_record(types[r].second,2,(const char*[]){"ordinal","reason"},(Type[]){TY_INTEGER,TY_TEXT});
    fold_require_pure(&fn,1);
    item_fn=fn;
}
const char *om_item_plan(const OmItemFact *rows,int count,unsigned *positions,int *failed) {
    contract_require(item_fn>=0 && count>0 && count<=OM_ITEM_LIMIT);
    Value data=layout_list(functions[item_fn].inputs[0]->declared,count);
    GcRoot keep; gc_push(&keep,&data,1);
    for(int i=0;i<count;++i) {
        Value *r=layout_row(&data,i,6);
        const OmItemFact *v=rows+i;
        r[0]=natural(v->site); r[1]=natural(v->want); r[2]=natural(v->size);
        r[3]=natural(v->hits); r[4]=natural(v->chosen); r[5]=truth(v->same);
    }
    Value reply=fold_call(item_fn,&data);
    contract_require(reply.tag==V_OK || reply.tag==V_ERR);
    Value result=unwrap(reply);
    const char *error=NULL;
    if(reply.tag==V_OK) {
        contract_require(result.length==(unsigned)count);
        for(int i=0;i<count;++i) {
            unsigned n=(unsigned)bounded(result.storage->items[i],rows[i].size);
            contract_require(n>0 && n==rows[i].chosen && rows[i].hits==1 && !rows[i].same &&
                             (!rows[i].want || n==rows[i].want));
            for(int j=0;j<i;++j) contract_require(rows[j].site!=rows[i].site || positions[j]!=n);
            positions[i]=n;
        }
    } else {
        static const char *const codes[]={"E_MISSING","E_INDEX","E_PRIOR","E_MULTIPLE","E_SAME","E_OVERLAP"};
        Value *r=result.storage->items;
        *failed=bounded(r[0],count)-1;
        for(size_t i=0;i<sizeof(codes)/sizeof(*codes);++i)
            if(equal(r[1].text,codes[i])) error=codes[i];
        contract_require(*failed>=0 && error);
    }
    gc_pop(&keep);release_since(gc_base,gc_base_bytes);
    return error;
}
