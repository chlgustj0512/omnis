int om_conversion_plan(const char *name,int width,int sign,int *out) {
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    Value args[]={{.type=TY_TEXT,.text=name},logic_index(width),logic_index(sign)};
    GcRoot root;
    gc_push(&root,args,3);
    Value reply=run_core_args(address_fn[11],args,(const int[]){0,1,2});
    Value result=unwrap(reply);
    if(reply.tag!=V_OK || !(result.length==1 || result.length==5 || result.length==9))
        om_fail("E_RV_CONVERSION","정수 변환이 잘못된 명령 수를 반환했습니다.");
    int n=(int)result.length;
    for(int i=0;i<n;i++) {
        unsigned item;
        if(!num_bounded_unsigned(result.storage->items[i].number,1087,&item))
            om_fail("E_RV_CONVERSION","정수 변환에 잘못된 명령 값이 있습니다.");
        out[i]=(int)item;
    }
    gc_pop(&root);
    release_since(gc_base,gc_base_bytes);
    return n;
}
