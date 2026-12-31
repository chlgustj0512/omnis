/* The private generator is idle after expression planning. Reuse its loader,
   type checks, GC roots and interpreter. No source-heap handles cross over. */
#include "wiring_generator.c"
const char *om_address_data(size_t *bytes);
/* The early builders embed shorter versions of the Omnis rule library.
   Check exactly the functions supplied by that library, including purity. */
#if defined(OMNIS_ADDRESS_CORE_ONLY) && defined(OMNIS_ADDRESS_STATES_ONLY)
#error "Choose one address library"
#endif
/* Only the pre-packing builds used a direct, signed slot index.
   Keep their exact code generation without bypassing packed storage. */
#if defined(OMNIS_FLAT_ADDRESSES) && defined(OMNIS_PACKED_LISTS)
#error "Flat address reads require contiguous Value slots"
#endif
static int address_fn[]={
    -1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,-1,
#ifndef OMNIS_ADDRESS_CORE_ONLY
    -1,-1,
#ifndef OMNIS_ADDRESS_STATES_ONLY
    -1,-1,
#endif
#endif
};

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
    address_fn[1]=find_callable("주소::연결표");
    logic_pins=compound_type(F_LIST,TY_INTEGER,0);
    Type expected=compound_type(F_RESULT,logic_pins,TY_TEXT);
    for(int i=0;i<2;++i) {
        Function *f=functions+address_fn[i];
        require_generator(f->params==2 && f->result==expected &&
                          f->inputs[0]->declared==TY_INTEGER && f->inputs[1]->declared==logic_pins);
    }
    address_fn[2]=find_callable("주소::구간표");
    Function *blocks=functions+address_fn[2];
    Type graph=compound_type(F_LIST,logic_pins,0);
    require_generator(blocks->params==4 && blocks->result==expected &&
        blocks->inputs[0]->declared==TY_INTEGER && blocks->inputs[1]->declared==logic_pins &&
        blocks->inputs[2]->declared==logic_pins && blocks->inputs[3]->declared==graph);
    address_fn[3]=find_callable("주소::실행머리");
    Function *hdr=functions+address_fn[3];
    require_generator(hdr->params==2 && hdr->result==expected &&
        hdr->inputs[0]->declared==TY_INTEGER && hdr->inputs[1]->declared==logic_pins);
    address_fn[4]=find_callable("주소::원문표");
    Function *site=functions+address_fn[4];
    require_generator(site->params==2 && site->result==expected &&
        site->inputs[0]->declared==TY_INTEGER && site->inputs[1]->declared==logic_pins);
    address_fn[5]=find_callable("주소::상수명령");
    Function *constant=functions+address_fn[5];
    require_generator(constant->params==1 && constant->result==expected &&
        constant->inputs[0]->declared==TY_INTEGER);
    address_fn[6]=find_callable("주소::정수연산");
    Function *op=functions+address_fn[6];
    require_generator(op->params==2 && op->result==expected &&
        op->inputs[0]->declared==TY_TEXT && op->inputs[1]->declared==TY_INTEGER);
    address_fn[7]=find_callable("주소::두칸산술");
    address_fn[8]=find_callable("주소::폭맞춤");
    for(int i=7;i<=8;i++) {
        Function *rule=functions+address_fn[i];
        require_generator(rule->params==3 && rule->result==expected &&
            rule->inputs[0]->declared==(i==7?TY_TEXT:TY_INTEGER) &&
            rule->inputs[1]->declared==TY_INTEGER && rule->inputs[2]->declared==TY_INTEGER);
    }
    address_fn[9]=find_callable("주소::함수틀");
    address_fn[10]=find_callable("주소::호출순서");
    for(int j=9;j<=10;j++) {
        Function *rule=functions+address_fn[j];
        int n=j==9?6:4;
        require_generator(rule->params==n && rule->result==expected &&
            rule->inputs[n-1]->declared==logic_pins);
        for(int k=0;k<n-1;k++) require_generator(rule->inputs[k]->declared==TY_INTEGER);
    }
    address_fn[11]=find_callable("주소::변환준비");
    Function *conversion=functions+address_fn[11];
    require_generator(conversion->params==3 && conversion->result==expected &&
        conversion->inputs[0]->declared==TY_TEXT &&
        conversion->inputs[1]->declared==TY_INTEGER && conversion->inputs[2]->declared==TY_INTEGER);
#ifndef OMNIS_ADDRESS_CORE_ONLY
    address_fn[12]=find_callable("주소::상태경로");
    address_fn[13]=find_callable("주소::안전조회");
    for(int i=12;i<=13;i++) {
        Function *rule=functions+address_fn[i];
        require_generator(rule->params==i-10 && rule->result==expected);
        for(int j=0;j<rule->params;j++)
            require_generator(rule->inputs[j]->declared==((i==12&&j==0)?logic_pins:TY_INTEGER));
    }
#ifndef OMNIS_ADDRESS_STATES_ONLY
    address_fn[14]=find_callable("주소::글자위치");
    address_fn[15]=find_callable("주소::읽기머리");
    for(int i=14;i<16;i++) {
        Function *rule=functions+address_fn[i];
        require_generator(rule->params==2&&rule->result==expected&&rule->inputs[0]->declared==TY_INTEGER&&
                          rule->inputs[1]->declared==(i==14?logic_pins:TY_INTEGER));
    }
#endif
#endif
    fold_require_pure(address_fn,sizeof address_fn / sizeof address_fn[0]);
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
    int expected_count=mode?2*count:count;
    require_generator(reply.tag==V_OK && result.length==(unsigned)expected_count);
    for(int i=0;i<expected_count;++i) {
#ifdef OMNIS_FLAT_ADDRESSES
        Value v=result.storage->items[i];
#else
        Value v=list_item(result,i);
#endif
        int negative=v.number.sign<0;
        if(negative) v.number=num_neg(v.number);
        int x=generator_index(v,1048576u);
        out[i]=negative?-x:x;
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
}

#include "targets/blocks/graph_vm.inc"

#include "targets/elf/header_vm.inc"

#include "targets/profile/origin_vm.inc"

#include "targets/constants/constant_vm.inc"

#include "targets/arithmetic/arithmetic_vm.inc"

#include "targets/widths/width_vm.inc"

#include "targets/frames/frames_vm.inc"

#include "conversion_vm.inc"
#ifndef OMNIS_ADDRESS_CORE_ONLY
#include "state_vm.inc"
#ifndef OMNIS_ADDRESS_STATES_ONLY
#include "rom_vm.inc"
#endif
#endif
