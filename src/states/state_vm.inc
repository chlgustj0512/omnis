/* Consume validated, bounded scalar replies from the same isolated generator. */
static void om_state_reply(int fn,Value *args,int n,uint64_t *out,int count) {
    GcRoot root;
    gc_push(&root,args,n);
    Value reply=run_core_args(address_fn[fn],args,(const int[]){0,1,2});
    Value result=unwrap(reply);
    if(reply.tag!=V_OK || (int)result.length!=count)
        om_fail("E_RV_STATE_RULE","보드 상태 규칙이 잘못된 결과를 반환했습니다.");
    for(int j=0;j<count;j++)
        if(!num_nonnegative_i64(list_item(result,j).number,out+j))
            om_fail("E_RV_STATE_RULE","보드 상태 규칙의 값이 범위를 벗어났습니다.");
    gc_pop(&root);
    release_since(gc_base,gc_base_bytes);
}
void om_state_path(const int *codes,int depth,int leaf,uint64_t *out) {
    if(address_fn[0]<0) address_load();
    begin_execution_budget(0);
    Value args[]={wiring_indices(codes,depth),logic_index(leaf)};
    om_state_reply(12,args,2,out,2);
}
void om_state_at(int size,int width,int sign,uint64_t *out) {
    if(address_fn[0]<0) address_load();
    begin_execution_budget(0);
    Value args[]={logic_index(size),logic_index(width),logic_index(sign)};
    om_state_reply(13,args,3,out,4);
}
