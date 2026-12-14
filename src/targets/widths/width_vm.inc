/* The bytecode owns instruction choice. Only a bounded integer list crosses over. */
int om_width_plan(const char *op,int width,int uns,int mode,unsigned short *out) {
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    Value arg=op ? (Value){.type=TY_TEXT,.text=op} : logic_index(width);
    Value args[]={arg,logic_index(uns),logic_index(mode)};
    GcRoot keep;
    gc_push(&keep,args,3);
    Value reply=run_core_args(address_fn[op?7:8],args,(const int[]){0,1,2});
    Value result=unwrap(reply);
    if(reply.tag!=V_OK || !result.length || result.length>84 || result.length%6)
        om_fail("E_RV_WIDTH_PLAN","고정 폭 연산의 명령 수가 잘못되었습니다.");
    int n=(int)result.length;
    for(int i=0;i<n;++i) {
        unsigned v;
        if(!num_bounded_unsigned(result.storage->items[i].number,4095,&v))
            om_fail("E_RV_WIDTH_PLAN","고정 폭 명령의 값이 잘못되었습니다.");
        out[i]=(unsigned short)v;
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return n;
}
