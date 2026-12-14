/* The source interpreter alone owns source pointers and permanent IDs. */
int om_origin_plan(int start,const int *pairs,int count,int *out) {
    require_generator(count>0 && count<=128);
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    Value args[]={logic_index(start),wiring_indices(pairs,2*count)};
    GcRoot keep;
    gc_push(&keep,args,2);
    Value reply=run_core_args(address_fn[4],args,(const int[]){0,1});
    Value result=unwrap(reply);
    if(reply.tag==V_ERR) om_fail("E_RV_ORIGIN","원문 연결을 중단했습니다. %s",result.text);
    if(reply.tag!=V_OK || result.length%3 || result.length>(unsigned)(3*count))
        om_fail("E_RV_ORIGIN","원문 구간 수가 맞지 않습니다.");
    int n=(int)result.length;
    for(int i=0;i<n;i++) out[i]=generator_index(result.storage->items[i],1048576u);
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return n/3;
}
