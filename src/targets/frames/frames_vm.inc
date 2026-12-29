/* Inputs are already typed and bounded by the compiler, not user bytecode. */
int om_frame_plan(int call,const int *scalars,const int *items,int count,int *out) {
    if(address_fn[0]<0) address_load();
    begin_execution_budget(0);
    int n=call?3:5;
    Value args[6];
    for(int j=0;j<n;j++) args[j]=logic_index(scalars[j]);
    args[n]=wiring_indices(items,count);
    GcRoot root;
    gc_push(&root,args,n+1);
    Value reply=run_core_args(address_fn[9+call],args,(const int[]){0,1,2,3,4,5});
    Value result=unwrap(reply);
    if(reply.tag==V_ERR && equal(result.text,"E_RV_LIMIT")) {
#ifdef OMNIS_SOURCE_COMPILER
        /* Report a normal target refusal at the user's declaration. Only
           the caller owns the active JSON diagnostic and source position. */
        gc_pop(&root);
        release_since(gc_base,gc_base_bytes);
        return -1;
#else
        om_fail("E_RV_LIMIT","함수 입력 수 또는 호출 공간 2032바이트 한도를 넘습니다.");
#endif
    }
    if(reply.tag!=V_OK || result.length<5 || result.length>(unsigned)(call?9+3*count:5+4*count))
        om_fail("E_RV_ABI","함수 호출 배치의 길이가 잘못되었습니다.");
    int length=(int)result.length;
    for(int i=0;i<length;i++) {
        unsigned v;
        if(!num_bounded_unsigned(list_item(result,i).number,2032,&v))
            om_fail("E_RV_ABI","함수 호출 배치에 잘못된 값이 있습니다.");
        out[i]=(int)v;
    }
    gc_pop(&root);
    release_since(gc_base,gc_base_bytes);
    return length;
}
