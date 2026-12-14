/* The callable is pure and receives only a canonical operator spelling and a bit. */
int om_arithmetic_plan(const char *op,int uns,int *out) {
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    Value args[]={{.type=TY_TEXT,.text=op},logic_index(uns)};
    GcRoot keep;
    gc_push(&keep,args,2);
    Value reply=run_core_args(address_fn[6],args,(const int[]){0,1});
    Value result=unwrap(reply);
    if(reply.tag!=V_OK || !result.length || result.length>30 || result.length%6)
        om_fail("E_RV_PLAN","정수 연산의 명령 수가 잘못되었습니다.");
    int n=(int)result.length;
    for(int i=0;i<n;i++) {
        unsigned v;
        if(!num_bounded_unsigned(result.storage->items[i].number,2047,&v))
            om_fail("E_RV_PLAN","정수 연산의 명령 값이 잘못되었습니다.");
        out[i]=(int)v;
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return n;
}
