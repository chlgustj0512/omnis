/* Only octets cross the boundary of the private Omnis interpreter. */
void om_image_header(unsigned char *bytes,int length,int address,int align) {
    if(address_fn[0]<0) address_load();
    steps=obc_dispatches=0;
    int setup[]={address,align};
    Value args[]={logic_index(length),wiring_indices(setup,2)};
    GcRoot keep;
    gc_push(&keep,args,2);
    Value reply=run_core_args(address_fn[3],args,(const int[]){0,1});
    Value result=unwrap(reply);
    if(reply.tag==V_ERR) om_fail("E_RV_HEADER","실행 머리를 만들 수 없습니다. %s",result.text);
    if(reply.tag!=V_OK || result.length!=120)
        om_fail("E_RV_HEADER","실행 머리는 120바이트여야 합니다.");
    for(int i=0;i<120;i++)
        bytes[i]=(unsigned char)generator_index(result.storage->items[i],255u);
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
}
