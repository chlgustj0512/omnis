/* Same isolated typed generator as the address and field calculators.
   Rows, roots and the returned parents are 1-based, in emission order. */
void om_helper_plan(int base,int n,const int *width,const int *roots,int nr,
                    const int *starts,const int *edges,int *parent,int *ends) {
    require_generator(n>0 && n<=128 && nr>=0 && nr<=n);
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    Type graph=functions[address_fn[2]].inputs[3]->declared;
    Value rows={.type=graph,.storage=list_storage(n,n)};
    for(int i=0;i<n;++i) {
        int len=starts[i+1]-starts[i];
        require_generator(len>=0 && len<=n);
        rows.storage->items[i]=wiring_indices(edges+starts[i],len);
        rows.storage->used=++rows.length;
    }
    Value args[]={logic_index(base),wiring_indices(width,n),wiring_indices(roots,nr),rows};
    GcRoot keep;
    gc_push(&keep,args,4);
    Value reply=run_core_args(address_fn[2],args,(const int[]){0,1,2,3});
    Value result=unwrap(reply);
    if(reply.tag==V_ERR) {
        if(equal(result.text,"E_RV_LIMIT")) om_fail("E_RV_LIMIT","기계어가 1 MiB를 넘습니다.");
        om_fail("E_RV_GRAPH","보조 코드의 연결을 확인하세요. %s",result.text);
    }
    require_generator(reply.tag==V_OK && result.length==2u*(unsigned)n);
    for(int i=0;i<n;i++) {
        parent[i]=generator_index(result.storage->items[i],(unsigned)n);
        ends[i]=generator_index(result.storage->items[i+n],1048576u);
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
}
