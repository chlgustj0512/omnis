/* Existing frame offsets, live references and the low-word calling
   convention are unchanged. Allocate extra words only at positions that
   the verified stack or local types actually use for a wide payload. */
typedef struct VrSlot { unsigned char start,count; } VrSlot;
/* A result reuses one payload area. Reserve the larger arm and retain
   every lane that can contain a list. The tag is stored separately. */
typedef struct { int extra; unsigned refs; } VrPayload;
static VrPayload vr_payload(VirtIO *io,Type t) {
    if(!io->words) return (VrPayload){0};
    if(types[t].family==F_RESULT) {
        VrPayload a=vr_payload(io,types[t].first),b=vr_payload(io,types[t].second);
        return (VrPayload){a.extra>b.extra?a.extra:b.extra,a.refs|b.refs};
    }
    VrWord *w=io->words+t;
    return (VrPayload){w->bits?(w->bits-w->options-1)/64:0,w->refs};
}
static int vr_extra(VirtIO *io,Type t) {
    return vr_payload(io,t).extra;
}
static void vr_frame(VirtIO *io,CoreFunction *f,RvLayout *l,CoreStackType **entries) {
    if(!io->words) return;
    io->return_refs|=vr_payload(io,f->result).refs>>1;
    int cells=l->entry[0]+f->stack_size;
    core_require(cells<=254);
    VrSlot slots[254]={0};
    for(int j=0;j<f->slots;j++) slots[j+1].count=(unsigned char)vr_extra(io,f->locals[j]);
    for(int j=0;j<f->count;j++) {
        CoreStackType *top=entries[j];
        if(!top) continue;
        int n=vr_extra(io,top->type),pos=l->entry[0]+top->depth-1;
        core_require(pos>=l->entry[0] && pos<cells);
        if(n>slots[pos].count) slots[pos].count=(unsigned char)n;
    }
    int size=l->frame/8;
    for(int k=1;k<cells;k++) if(slots[k].count) {
        if(size+slots[k].count>254)
            om_fail("E_VIRT_RECORD_FRAME","%s 함수의 묶음을 보관하면 호출 공간 2032바이트를 넘습니다.",f->source->name);
        slots[k].start=(unsigned char)size;
        size+=slots[k].count;
    }
    if(size==l->frame/8) return;
    if(!io->frames) io->frames=om_alloc((size_t)function_count*sizeof(*io->frames));
    VrSlot *map=om_alloc((size_t)cells*sizeof(*map));
    memcpy(map,slots,(size_t)cells*sizeof(*map));
    io->frames[f-core_functions]=map;
    l->frame=(size+1)/2*16;
}
static int vr_slot(VrSlot *map,int pos,int n) {
    core_require(map && n>0 && n<=map[pos].count);
    return map[pos].start+n-1;
}
static int vr_at(RvEmit *e,int pos,int n) {
    return vr_slot(e->boot->tasks->io->frames[e->layout-e->functions],pos,n);
}
static void vr_move(RvEmit *e,int dst,int src,Type t) {
    int n=vr_extra(e->boot->tasks->io,t);
    for(int j=1;j<=n;j++) {
        rv_ld(e,T0,vr_at(e,src,j));
        rv_sd(e,T0,vr_at(e,dst,j));
    }
}
static void vr_get(RvEmit *e,int reg,int slot,int lane) {
    if(lane) rv_ld(e,reg,vr_at(e,e->operands+slot,lane));
    else rv_get(e,reg,slot);
}
static void vr_set(RvEmit *e,int slot,int lane,int reg) {
    if(lane) rv_sd(e,reg,vr_at(e,e->operands+slot,lane));
    else rv_set(e,slot,reg);
}
/* In user mode SP always lies inside a nonempty frame. Rounding down
   locates this task's private scratch. The monitor derives it separately
   from its own context index, never from a user register. */
static void vr_scratch_base(RvEmit *e) {
    rv_i(e,19,T1,5,SP,17);
    rv_i(e,19,T1,1,T1,17);
}
static void vr_exchange(RvEmit *e,Type t,int pos,int offset,int write) {
    VirtIO *io=e->boot->tasks->io;
    VrPayload payload=vr_payload(io,t);
    int n=payload.extra;
    if(!n) return;
    core_require(offset>=0 && offset+n<=VR_ARG_WORDS);
    if(offset+n>io->scratch) io->scratch=offset+n;
    vr_scratch_base(e);
    for(int j=1;j<=n;j++) {
        int frame=vr_at(e,pos,j),byte=8*(offset+j-1);
        if(write) {
            rv_ld(e,T0,frame);
            rv_fields(e,FORM_S,0,0,3,T1,T0,byte);
        } else {
            rv_i(e,3,T0,3,T1,byte);
            rv_sd(e,T0,frame);
            if(payload.refs&(1u<<j)) rv_fields(e,FORM_S,0,0,3,T1,0,byte);
        }
    }
}
/* Propagation returns the error directly, without constructing a result
   in this frame. Do not leave another call's handles in the return area. */
static void vr_propagate(RvEmit *e,Type error,int pos) {
    VirtIO *io=e->boot->tasks->io;
    Type result=core_functions[e->layout-e->functions].result;
    VrPayload out=vr_payload(io,result);
    vr_exchange(e,error,pos,0,1);
    int used=vr_extra(io,error);
    if(out.refs && out.extra>used) {
        vr_scratch_base(e);
        for(int j=used;j<out.extra;j++) rv_fields(e,FORM_S,0,0,3,T1,0,8*j);
    }
}
static int vr_arguments(VirtIO *io,CoreFunction *f,int *offsets) {
    int size=0;
    for(int j=0;j<f->params;j++) {
        if(offsets) offsets[j]=size;
        size+=vr_extra(io,f->locals[j]);
    }
    return size;
}
/* Extra task values follow all high words in declaration order. The
   monitor and sender consult the same checked slot map. */
static int vr_spawn_offset(RvEmit *e,CoreFunction *f,int slot) {
    unsigned char *offsets=e->functions[f-core_functions].spawn;
    rv_abi_require(offsets && slot>=RV_REG_ARGS && slot<f->params);
    return offsets[slot-RV_REG_ARGS];
}
static void vr_spawn_input(RvEmit *e,CoreFunction *f,int slot,int pos) {
    int offset=vr_spawn_offset(e,f,slot);
    vr_scratch_base(e);
    rv_get(e,T0,pos);
    rv_fields(e,FORM_S,0,0,3,T1,T0,8*offset);
    if(rv_checked(f->locals[slot])) {
        rv_abi_require(e->layout->shadow!=0);
        rv_ld(e,T0,e->layout->shadow+e->operands+pos);
        rv_fields(e,FORM_S,0,0,3,T1,T0,8*(offset+1));
    }
}
static void vr_inputs(RvEmit *e,CoreFunction *f) {
    int offsets[MAX_PARAMS];
    if(!vr_arguments(e->boot->tasks->io,f,offsets)) return;
    for(int j=0;j<f->params;j++) vr_exchange(e,f->locals[j],1+j,offsets[j],0);
}
static void vr_arguments_out(RvEmit *e,CoreInst *i,int base) {
    CoreFunction *f=core_functions+i->a;
    int offsets[MAX_PARAMS];
    if(!vr_arguments(e->boot->tasks->io,f,offsets)) return;
    for(int j=0;j<i->b;j++) {
        int k=i->arg_slots[j];
        vr_exchange(e,f->locals[k],e->operands+base+j,offsets[k],1);
    }
}
