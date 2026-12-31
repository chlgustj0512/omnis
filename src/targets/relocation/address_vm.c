/* The private generator is idle after expression planning. Reuse its loader,
   type checks, GC roots and interpreter. No source-heap handles cross over. */
#include "wiring_generator.c"
const char *om_address_data(size_t *bytes);
static int address_fn[2]={-1,-1};

static void address_load(void) {
    require_generator(!task_run->temps && logic_fn<0);
    reset_document();
    active_lock=NULL;
    obc_proof_work=0;
    begin_execution_budget(0);
    loaded_obc=portable_core=packed_constructors=core_function_count=0;
    size_t len;
    const char *image=om_address_data(&len);
    tool_document_location("<omnis>/relocation.obc");
    load_obc(image,len);
    address_fn[0]=find_callable("주소::위치표");
    address_fn[1]=find_callable("주소::이동표");
    logic_pins=compound_type(F_LIST,TY_INTEGER,0);
    Type expected=compound_type(F_RESULT,logic_pins,TY_TEXT);
    for(int i=0;i<2;++i) {
        Function *f=functions+address_fn[i];
        require_generator(f->params==2 && f->result==expected &&
                          f->inputs[0]->declared==TY_INTEGER && f->inputs[1]->declared==logic_pins);
    }
    fold_require_pure(address_fn,2);
    gc_begin();
}

void om_addresses(int mode,int base,const int *data,int count,int *out) {
    require_generator((mode==0 || mode==1) && count>0 && count<=128);
    if(address_fn[0]<0) address_load();
    begin_execution_budget(0);
    Value args[]={logic_index(base),wiring_indices(data,mode?3*count:count)};
    GcRoot keep;
    gc_push(&keep,args,2);
    Value reply=run_core_args(address_fn[mode],args,(const int[]){0,1});
    Value result=unwrap(reply);
    if(reply.tag==V_ERR) om_fail("E_RV_RELOC","주소 계산을 중단했습니다. %s",result.text);
    require_generator(reply.tag==V_OK && result.length==(unsigned)count);
    for(int i=0;i<count;++i) {
        Value v=result.storage->items[i];
        int negative=v.number.sign<0;
        if(negative) v.number=num_neg(v.number);
        int x=generator_index(v,1048576u);
        out[i]=negative?-x:x;
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
}
