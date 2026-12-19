/* The checker consumes facts and returns positions. No source pointers
   or executable bytes from the program under construction enter this VM. */
static int start_order_fn=-1,indices_fn=-1,declarations_fn=-1;
static void layout_expect(int ok) {
    if(!ok) om_fail("E_LAYOUT","옴니스가 돌려준 선언의 개수나 위치가 올바르지 않습니다.");
}
static Type layout_row_type(int fn,int index,int params) {
    contract_require(functions[fn].params==params);
    Type t=functions[fn].inputs[index]->declared;
    contract_require(types[t].family==F_LIST);
    return types[t].first;
}
static void prepare_layout(void) {
    if(legacy_module_missing("실행배치")) return;
    contract_require(om_wire_ready());
    int a=find_callable("실행배치::시작순서");
    int b=find_callable("실행배치::새배치");
    int c=find_callable("실행배치::선언배열");
    Type ints=compound_type(F_LIST,TY_INTEGER,0);
    Type rows=compound_type(F_LIST,ints,0);
    Type starts=layout_row_type(a,0,1);
    source_record(starts,3,(const char*[]){"unit","imported","exposed"},
                  (Type[]){TY_INTEGER,TY_BOOLEAN,TY_BOOLEAN});
    signature(a,1,(Type[]){compound_type(F_LIST,starts,0)},ints);
    Type sites=layout_row_type(b,1,2);
    source_record(sites,2,(const char*[]){"original","owner"},(Type[]){TY_INTEGER,TY_INTEGER});
    Type answer=functions[b].result;
    contract_require(types[answer].family==F_RESULT && types[answer].second==TY_TEXT);
    source_record(types[answer].first,2,(const char*[]){"calls","origins"},(Type[]){ints,ints});
    signature(b,2,(Type[]){compound_type(F_LIST,TY_BOOLEAN,0),compound_type(F_LIST,sites,0)},answer);
    Type facts=layout_row_type(c,1,2);
    source_record(facts,10,(const char*[]){"shape","family","first","second","origin","scoped",
                  "visibility","locals","iterators","commands"},
                  (Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_BOOLEAN,
                           TY_INTEGER,ints,TY_INTEGER,TY_INTEGER});
    signature(c,2,(Type[]){TY_INTEGER,compound_type(F_LIST,facts,0)},compound_type(F_RESULT,rows,TY_TEXT));
    fold_require_pure((int[]){a,b,c},3);
    start_order_fn=a; indices_fn=b; declarations_fn=c;
}
int om_layout_ready(void) { return declarations_fn>=0; }
static Value layout_list(Type type,int count) {
    Value v={.type=type};
    if(count) {
        v.storage=list_storage(count,count);
        v.storage->used=v.length=(unsigned)count;
    }
    return v;
}
static Value *layout_row(Value *list,int i,int size) {
    Value *row=&list->storage->items[i];
    *row=layout_list(types[list->type].first,size);
    return row->storage->items;
}
static int layout_read(Value list,int limit,int *out) {
    layout_expect(list.length<=(unsigned)limit);
    for(unsigned i=0;i<list.length;++i) out[i]=bounded(list.storage->items[i],limit);
    return (int)list.length;
}
int om_layout_starts(const OmEntry *entries,int count,int *order) {
    layout_expect(om_layout_ready() && count>=0 && count<=MAX_NODES);
    Value arg=layout_list(functions[start_order_fn].inputs[0]->declared,count);
    GcRoot keep; gc_push(&keep,&arg,1);
    for(int i=0;i<count;++i) {
        Value *r=layout_row(&arg,i,3);
        r[0]=natural(entries[i].unit);r[1]=truth(entries[i].imported);r[2]=truth(entries[i].exposed);
    }
    int result=layout_read(fold_call(start_order_fn,&arg),count,order);
    gc_pop(&keep); release_since(gc_base,gc_base_bytes);
    return result;
}
void om_layout_indices(const int *used,int functions_count,const OmSite *sites,int count,int *calls,int *origins) {
    layout_expect(om_layout_ready() && functions_count>=0 && functions_count<=MAX_NODES &&
                  count>=0 && count<=MAX_NODES && (count||functions_count));
    Function *fn=&functions[indices_fn];
    Value args[2]={0};
    GcRoot keep;gc_push(&keep,args,2);
    args[0]=layout_list(fn->inputs[0]->declared,functions_count);
    for(int i=0;i<functions_count;i++) args[0].storage->items[i]=truth(used[i]);
    args[1]=layout_list(fn->inputs[1]->declared,count);
    for(int i=0;i<count;i++) {
        Value *r=layout_row(&args[1],i,2);
        r[0]=natural(sites[i].original);r[1]=natural(sites[i].owner);
    }
    Value reply=fold_call(indices_fn,args);
    layout_expect(reply.tag==V_OK);
    Value *table=unwrap(reply).storage->items;
    layout_expect(layout_read(table[0],functions_count,calls)==functions_count);
    layout_expect(layout_read(table[1],count,origins)==count);
    gc_pop(&keep);release_since(gc_base,gc_base_bytes);
}
void om_layout_declare(int version,const OmDecl *rows,int count,OmFields *out) {
    layout_expect(om_layout_ready() && count>0 && count<=OM_DECL_GROUP);
    Type arg=functions[declarations_fn].inputs[1]->declared;
    Type locals=core_records[types[arg].first].fields[7];
    Value args[]={natural(version),layout_list(arg,count)};
    GcRoot keep;gc_push(&keep,args,2);
    for(int i=0;i<count;i++) {
        const OmDecl *d=rows+i;
        Value *r=layout_row(&args[1],i,10);
        r[0]=string_arg(d->shape);r[1]=natural(d->family);r[2]=natural(d->first);
        r[3]=natural(d->second);r[4]=natural(d->origin);r[5]=truth(d->scoped);
        r[6]=natural(d->visibility);
        layout_expect(d->slots>=0 && d->slots<=OM_ORIGIN_LIMIT);
        r[7]=layout_list(locals,d->slots);
        for(int k=0;k<d->slots;k++) r[7].storage->items[k]=natural(d->locals[k]);
        r[8]=natural(d->iterators);r[9]=natural(d->commands);
    }
    Value reply=fold_call(declarations_fn,args);
    layout_expect(reply.tag==V_OK);
    Value table=unwrap(reply);
    layout_expect(table.length==(unsigned)count);
    for(int i=0;i<count;i++) {
        Value fields=table.storage->items[i];
        layout_expect(fields.length && fields.length<=(unsigned)(OM_DECL_PREFIX+rows[i].slots)
                      && out[i].words && (int)fields.length<=out[i].capacity);
        out[i].count=(int)fields.length;
        for(unsigned k=0;k<fields.length;k++) {
            Value v=fields.storage->items[k];
            unsigned n; int negative=v.number.sign<0;
            layout_expect(v.type==TY_INTEGER && num_bounded_unsigned(negative?num_neg(v.number):v.number,
                                                                    negative?2u:INT_MAX,&n));
            out[i].words[k]=negative?-(int)n:(int)n;
        }
    }
    gc_pop(&keep);release_since(gc_base,gc_base_bytes);
}
