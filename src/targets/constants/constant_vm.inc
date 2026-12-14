/* Crossing the VM boundary copies at most eleven (function, operand) pairs. */
int om_constant_plan(uint64_t value,int *out) {
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    Value arg={.type=TY_INTEGER,.number={.word=1,.sign=value!=0,.n=value,.d=1}};
    GcRoot keep;
    gc_push(&keep,&arg,1);
    Value reply=run_core_args(address_fn[5],&arg,(const int[]){0});
    Value result=unwrap(reply);
    if(reply.tag!=V_OK || !result.length || result.length>22 || result.length%2)
        om_fail("E_RV_CONSTANT","상수 명령의 수가 잘못되었습니다.");
    int n=(int)result.length;
    for(int i=0;i<n;i++) {
        unsigned v;
        if(!num_bounded_unsigned(result.storage->items[i].number,2047,&v))
            om_fail("E_RV_CONSTANT","상수 명령의 값이 범위를 벗어났습니다.");
        out[i]=(int)v;
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return n;
}
