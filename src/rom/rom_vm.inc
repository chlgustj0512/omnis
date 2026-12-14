/* Use the isolated Omnis code generator. Return only bounded integers or octets. */
void om_rom_positions(int start,const int *sizes,int count,int *out) {
    require_generator(start>=0&&count>0&&count<=128);
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    Value args[]={logic_index(start),wiring_indices(sizes,count)};
    GcRoot root;
    gc_push(&root,args,2);
    Value reply=run_core_args(address_fn[14],args,(const int[]){0,1});
    Value list=unwrap(reply);
    if(reply.tag!=V_OK||(int)list.length!=count+1)
        om_fail("E_RV_TEXT_PLAN","글자 배치 규칙이 올바른 수의 위치를 반환하지 않았습니다.");
    for(int i=0;i<=count;i++) out[i]=generator_index(list.storage->items[i],2097152);
    gc_pop(&root);
    release_since(gc_base,gc_base_bytes);
}
void om_rom_header(unsigned char *file,int code,int data) {
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    Value args[]={logic_index(code),logic_index(data)};
    GcRoot root;
    gc_push(&root,args,2);
    Value reply=run_core_args(address_fn[15],args,(const int[]){0,1});
    Value list=unwrap(reply);
    if(reply.tag!=V_OK||list.length!=176)
        om_fail("E_RV_HEADER","두 구간을 담은 실행 머리는 176바이트여야 합니다.");
    for(int i=0;i<176;i++) file[i]=(unsigned char)generator_index(list.storage->items[i],255);
    gc_pop(&root);
    release_since(gc_base,gc_base_bytes);
}
