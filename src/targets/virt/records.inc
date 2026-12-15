/* The task ABI has one 64-bit value register and a separate result tag.
   Keep the complete immutable record in the register. Neither a frame
   pointer nor any authority can be embedded in a transmitted value. */
enum { VR_TAG=16 };
typedef struct VrWord {
    uint64_t unknown;          /* high bit of each three-valued logic field */
    unsigned char *offset;
    int bits,options,visiting,height;
    Type leaf;
} VrWord;

static VrWord *vr_plan(VirtIO *io,Type t,int depth) {
    if(!io->words) io->words=om_alloc((size_t)type_count*sizeof(VrWord));
    VrWord *w=io->words+t;
    /* A partially laid out record already has a nonzero width after
       its first field. Check the active path before any cache hit.
       Cached suffixes must respect the same nesting bound as new ones. */
    if(w->visiting || depth+w->height>128)
        om_fail("E_VIRT_CHANNEL","재귀 묶음 또는 128단계를 넘는 묶음은 이 기기에서 지원하지 않습니다.");
    if(w->bits) return w;
    w->visiting=1;
    w->leaf=t;
    if(t==TY_BOOLEAN) w->bits=1;
    else if(t==TY_LOGIC) { w->bits=2; w->unknown=2; }
    else if(machine_scalar(t)) w->bits=bit_width(t)?bit_width(t):abs(fixed_bits[t]);
    else if(types[t].family==F_OPTION) {
        VrWord *inner=vr_plan(io,types[t].first,depth+1);
        w->height=inner->height+1;
        w->bits=inner->bits+1;
        w->options=inner->options+1;
        w->leaf=inner->leaf;
        w->unknown=inner->unknown<<1;
    } else if(types[t].family==F_RECORD) {
        CoreRecord *r=core_records+t;
        if(!r->count) w->bits=1; /* unique empty value, encoded as zero */
        else w->offset=om_alloc((size_t)r->count);
        for(int j=0;j<r->count;j++) {
            VrWord *part=vr_plan(io,r->fields[j],depth+1);
            if(part->height>=w->height) w->height=part->height+1;
            if(w->bits+part->bits>64)
                om_fail("E_VIRT_RECORD_WIDTH","%s 묶음의 %d번째 칸까지 %d비트가 필요합니다. 이 기기의 한 값은 최대 64비트입니다.",
                        types[t].spelling,j+1,w->bits+part->bits);
            w->offset[j]=(unsigned char)w->bits;
            w->unknown|=part->unknown<<w->bits;
            w->bits+=part->bits;
        }
    } else om_fail("E_VIRT_CHANNEL","이 기기의 묶음에는 고정 폭 정수, 비트열, 판정, 논리, 선택과 이들로 만든 묶음을 넣을 수 있습니다.");
    if(w->bits>64)
        om_fail("E_VIRT_RECORD_WIDTH","%s 값에 %d비트가 필요합니다. 이 기기의 한 값은 최대 64비트입니다.",
                types[t].spelling,w->bits);
    core_require(w->bits>0);
    w->visiting=0;
    return w;
}

static Type vr_result(Type t) {
    while(types[t].family==F_RESULT) t=types[t].first;
    return types[t].family==F_RECORD?t:0;
}
static uint64_t vr_low(int bits) { return UINT64_MAX>>(64-bits); }

/* Extract a range and extend only the sign of a signed leaf. */
static void vr_slice(RvEmit *e,int reg,int offset,int width,int sign) {
    int left=64-offset-width;
    core_require(width>0 && offset>=0 && left>=0);
    if(left) rv_i(e,19,reg,1,reg,left);
    if(width<64) rv_i(e,19,reg,5,reg,(sign?0x400:0)+64-width);
}

/* Options carry a low prefix of presence bits in the packed field. For
   option<option<T>>, 00 is none, 01 is some(none), 11 is some(some).
   Outside a record the existing ABI puts the first missing level in a
   separate register (1, 2 or 0). Payload bits under an absence are zero. */
static void vr_read(RvEmit *e,VrWord *w,int slot,int reg,int offset) {
    rv_get(e,reg,slot);
    if(w->options) {
        int tag=e->layout->shadow+e->operands+slot;
        rv_ld(e,T2,tag);
        RV_OVER(RV_SAME,T2,0,rv_addi(e,reg,0,0));
        rv_addi(e,T2,T2,-1);
        vr_slice(e,T2,0,w->options,0);
        rv_i(e,19,reg,1,reg,w->options);
        rv_r(e,6,0,reg,reg,T2);
    }
    /* Clip and position together. A field ending at bit 63 needs only
       the left shift: it already discards every out-of-field sign bit. */
    int left=64-w->bits;
    core_require(offset>=0 && offset<=left);
    if(!offset && w->bits<=11) rv_i(e,19,reg,7,reg,(int)vr_low(w->bits));
    else {
        if(left) rv_i(e,19,reg,1,reg,left);
        if(left>offset) rv_i(e,19,reg,5,reg,left-offset);
    }
}
static void vr_field(RvEmit *e,VrWord *w,int pos,int slot) {
    rv_get(e,T0,slot);
    if(w->options) {
        rv_addi(e,T1,T0,0);
        vr_slice(e,T1,pos,w->options,0);
        rv_addi(e,T1,T1,1);
        vr_slice(e,T1,0,w->options,0);
        rv_sd(e,T1,e->layout->shadow+e->operands+slot);
    }
    vr_slice(e,T0,pos+w->options,w->bits-w->options,fixed(w->leaf)&&fixed_bits[w->leaf]<0);
    rv_set(e,slot,T0);
}
static void vr_pack(RvEmit *e,VrWord *words,Type t,int base,int count,const int *slots,int copy) {
    CoreRecord *r=core_records+t;
    VrWord *record=words+t;
    int started=0;
    if(copy) {
        uint64_t keep=vr_low(record->bits);
        for(int j=0;j<count;j++) {
            int k=slots[j];
            keep&=~(vr_low(words[r->fields[k]].bits)<<record->offset[k]);
        }
        if(keep) {
            rv_get(e,T0,base);
            rv_li(e,T1,keep);
            rv_r(e,7,0,T0,T0,T1);
            started=1;
        }
    }
    /* Source expressions have already run once, in written order. Map the
       resulting stack slots to declaration order, never reorder evaluation. */
    for(int j=0;j<count;j++) {
        int k=slots[j],offset=record->offset[k];
        vr_read(e,words+r->fields[k],base+copy+j,started?T1:T0,offset);
        if(started) rv_r(e,6,0,T0,T0,T1);
        started=1;
    }
    rv_set(e,base,started?T0:0);
}
static void vr_compare(RvEmit *e,VrWord *w,CoreInst *i,int base) {
    int same=equal(i->primitive,"=");
    if(!same&&!equal(i->primitive,"!="))
        om_fail("E_VIRT_CHANNEL","묶음에는 같음과 다름 비교를 사용하세요.");
    if(w->options) {
        vr_read(e,w,base,T0,0);
        vr_read(e,w,base+1,T1,0);
    } else {
        rv_get(e,T0,base);
        rv_get(e,T1,base+1);
    }
    rv_r(e,4,0,A0,T0,T1);
    if(w->unknown) {
        /* A definite difference anywhere wins over an unknown elsewhere.
           Ignore both bits of each logic field with an unknown operand. */
        rv_r(e,6,0,T2,T0,T1);
        rv_li(e,T0,w->unknown);
        rv_r(e,7,0,T2,T2,T0);
        rv_i(e,19,T0,5,T2,1);
        rv_r(e,6,0,T0,T0,T2);
        rv_i(e,19,T0,4,T0,-1);
        rv_r(e,7,0,A0,A0,T0);
    }
    if(same) rv_i(e,19,T0,3,A0,1);
    else rv_r(e,3,0,T0,0,A0);
    if(w->unknown) {
        RV_OVER(RV_DIFFERENT,A0,0,
            RV_OVER(RV_SAME,T2,0,rv_addi(e,T0,0,LOGIC_UNKNOWN)));
    }
    rv_set(e,base,T0);
}
static int vr_instruction(RvEmit *e,CoreInst *i,int h) {
    VrWord *words=e->boot->tasks->io->words;
    if(!words) return 0;
    switch(i->op) {
        case IR_MAKE_RECORD: case IR_MAKE_COPY: {
            int copy=i->op==IR_MAKE_COPY;
            vr_pack(e,words,i->type,h-i->b-copy,i->b,i->arg_slots,copy);
            return 1;
        }
        case IR_RECORD: rv_set(e,h,0); return 1;
        case IR_COPY: return 1;
        case IR_PUT:
            if(types[i->b].family!=F_RECORD) return 0;
            vr_pack(e,words,i->b,h-2,1,&i->a,1);
            return 1;
        case IR_FIELD:
            vr_field(e,words+i->type,words[i->a].offset[i->b],h-1);
            return 1;
        case IR_BINARY:
            if((types[i->a].family==F_RECORD||types[i->a].family==F_OPTION) && words[i->a].bits) {
                vr_compare(e,words+i->a,i,h-2);
                return 1;
            }
            return 0;
        default: return 0;
    }
}
