/* The isolated checker loads this small image lazily for a direct run.
   Its own bootstrap header is always read by the independent C decoder. */
#include "type_table_vm.inc"
#include "item_plan_vm.inc"
static int profile_fn=-1,body_fn=-1;
static void prepare_body(void) {
    if(legacy_module_missing("본문규격")) return;
    int fn=find_callable("본문규격::요구기능");
    Type input=layout_row_type(fn,0,1),r=functions[fn].result;
    contract_require(types[r].family==F_RESULT && types[r].second==TY_TEXT);
    source_record(input,4,(const char*[]){"isType","name","detail","widthKey"},
                  (Type[]){TY_BOOLEAN,TY_TEXT,TY_TEXT,TY_INTEGER});
    source_record(types[r].first,9,
        (const char*[]){"fixedAt","bitsAt","tasksAt","scope","scopeAt","replaceAt","arrayAt","readAt","buildAt"},
        (Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER});
    fold_require_pure(&fn,1);
    body_fn=fn;
}
int om_body_ready(void) { return body_fn>=0; }
int om_body_requirements(const OmBodyFact *facts,int count,OmBodyReasons *out) {
    contract_require(om_body_ready() && count>=0 && count<=OM_FACT_LIMIT);
    Value data=layout_list(functions[body_fn].inputs[0]->declared,count);
    GcRoot keep;gc_push(&keep,&data,1);
    for(int k=0;k<count;++k) {
        const OmBodyFact *f=facts+k;
        Value *row=layout_row(&data,k,4);
        row[0]=truth(f->is_type);row[1]=string_arg(f->name);row[2]=string_arg(f->detail);
        row[3]=natural((unsigned)abs(f->width));
        if(f->width<0) row[3].number.sign=-1;
    }
    Value reply=fold_call(body_fn,&data);
    contract_require(reply.tag==V_OK || reply.tag==V_ERR);
    if(reply.tag==V_OK) {
        Value *r=unwrap(reply).storage->items;
        out->scope=bounded(r[3],7);
        for(int i=0;i<OM_REQ_TOTAL;++i) out->at[i]=bounded(r[i+(i>=OM_REQ_SCOPE)],count);
    }
    gc_pop(&keep);release_since(gc_base,gc_base_bytes);
    return reply.tag==V_OK;
}
static void prepare_profile(void) {
    if(legacy_module_missing("실행규격")) {
        contract_require(legacy_module_missing("본문규격") && legacy_module_missing("자료표"));
        return;
    }
    int fn=find_callable("실행규격::머리읽기");
    Type r=functions[fn].result;
    contract_require(types[r].family==F_RESULT && types[r].second==TY_TEXT);
    source_record(types[r].first,8,
        (const char*[]){"used","version","machine","tasks","scope","replaceable","arrays","textFlags"},
        (Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_BOOLEAN,TY_INTEGER,TY_BOOLEAN,TY_BOOLEAN,TY_INTEGER});
    signature(fn,1,(Type[]){compound_type(F_LIST,TY_INTEGER,0)},r);
    fold_require_pure(&fn,1);
    profile_fn=fn;
    prepare_body();
    prepare_types();
    prepare_find();
    prepare_items();
}
int om_profile_ready(void) { return profile_fn>=0; }
void om_profile_open(void) {
    size_t count;
    const char *bytes=om_builtin_profile(&count);
    tool_document_location("<omnis>/profile.obc");
    load_obc(bytes,count);
    prepare_profile();
    gc_begin();
    atexit(cleanup);
}
int om_profile_read(const unsigned char *bytes,int count,OmWireProfile *out) {
    contract_require(om_profile_ready() && count>=0 && count<=7);
    Value input=layout_list(functions[profile_fn].inputs[0]->declared,count);
    for(int i=0;i<count;i++) input.storage->items[i]=natural(bytes[i]);
    Value r=fold_call(profile_fn,&input);
    contract_require(r.tag==V_OK || r.tag==V_ERR);
    if(r.tag==V_OK) {
        Value *v=unwrap(r).storage->items;
        *out=(OmWireProfile){bounded(v[0],count),bounded(v[1],3),bounded(v[2],3),v[3].boolean,
                              bounded(v[4],7),v[5].boolean,v[6].boolean,bounded(v[7],3)};
    }
    release_since(gc_base,gc_base_bytes);
    return r.tag==V_OK;
}
