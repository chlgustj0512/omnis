/* A task has 128 KiB. Even at 64 frames of 2032 bytes each, 1024
   bytes remain below the stack. Reserve that region for transient high
   words and additional task inputs. A call, spawn, send or return first evaluates all operands.
   No scratch value must be live across another expression or call. */
enum { VR_TAG=16, VR_WORDS=16, VR_BITS=64*VR_WORDS, VR_EXTRA=VR_WORDS-1 };
enum { VR_ARG_WORDS=(RV_RAM_SIZE-MAX_DEPTH*2032)/8 };
_Static_assert(VR_ARG_WORDS>=8*VR_EXTRA && VR_ARG_WORDS<=256,"argument area overlaps frames");
typedef struct VrWord {
    uint64_t *unknown; /* allocated only for types containing three-valued logic */
    uint16_t *offset;
    unsigned refs; /* list lanes in the unpacked payload, low word first */
    Type *lists; /* exact list type of each marked lane */
    int bits,options,visiting,height,compare_depth,chunk;
    Type leaf;
} VrWord;

/* A list is a leaf for storage but comparison descends to the items. */
static void vr_nest(VrWord *w,const VrWord *part) {
    if(part->height>=w->height) w->height=part->height+1;
    if(part->compare_depth>=w->compare_depth) w->compare_depth=part->compare_depth+1;
}

static void vr_append(VrWord *w,const VrWord *part,int offset) {
    if(!part->unknown) return;
    if(!w->unknown) w->unknown=om_alloc(sizeof(uint64_t)*VR_WORDS);
    int shift=offset%64;
    for(int j=0;j*64<part->bits;j++) {
        int index=offset/64+j;
        w->unknown[index]|=part->unknown[j]<<shift;
        if(shift && index+1<VR_WORDS) w->unknown[index+1]|=part->unknown[j]>>(64-shift);
    }
}

/* The array constructor and both index operations share this one-word
   layout. No list handle or guest address travels through a channel. */
static int vr_array_width(Type t) {
    int bits=packed_width(t);
    if(!bits)
        om_fail("E_VIRT_CHANNEL","%s 배열은 기기의 한 단어에 담을 수 없습니다. 고정 폭 정수, 비트열, 판정으로 만든 1~64비트 배열을 사용하세요.",type_name(t));
    return bits;
}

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
    if(vl_data(t)) {
        w->bits=64;
        w->refs=1;
        w->lists=&w->leaf;
        w->compare_depth=1;
    }
    else if(t==TY_BOOLEAN) w->bits=1;
    else if(t==TY_LOGIC) {
        static uint64_t bit=2;
        w->bits=2;
        w->unknown=&bit;
    }
    else if(io->files && types[t].family==F_FILE_CHUNK) {
        w->bits=io->disk?64:VF_BITS;
        w->chunk=1;
    }
    else if(machine_scalar(t)) w->bits=scalar_width(t);
    else if(types[t].family==F_ARRAY) w->bits=vr_array_width(t);
    else if(types[t].family==F_OPTION) {
        VrWord *inner=vr_plan(io,types[t].first,depth+1);
        vr_nest(w,inner);
        w->bits=inner->bits+1;
        w->options=inner->options+1;
        w->leaf=inner->leaf;
        w->chunk=inner->chunk;
        w->refs=inner->refs;
        w->lists=inner->lists;
        if(w->refs && inner->options && vl_data(w->leaf))
            om_fail("E_VIRT_CHANNEL","겹친 선택 안의 목록은 먼저 대조해 꺼내세요.");
        if(w->options>64)
            om_fail("E_VIRT_RECORD_WIDTH","선택 표시의 중첩은 이 기기에서 64단계까지 가능합니다.");
        if(w->bits<=VR_BITS) vr_append(w,inner,1);
    } else if(types[t].family==F_RECORD) {
        CoreRecord *r=core_records+t;
        if(!r->count) w->bits=1; /* unique empty value, encoded as zero */
        else w->offset=om_alloc((size_t)r->count*sizeof(*w->offset));
        for(int j=0;j<r->count;j++) {
            VrWord *part=vr_plan(io,r->fields[j],depth+1);
            /* The published record schema has no array field descriptor.
               In particular, never label packed lanes as a signed field. */
            if(types[part->leaf].family==F_ARRAY)
                om_fail("E_VIRT_CHANNEL","이 기기의 묶음 칸에는 배열을 넣을 수 없습니다. 배열을 별도로 전달하세요.");
            w->chunk|=part->chunk;
            vr_nest(w,part);
            /* A timer can stop outside a precise stack map. Keep every
               reference intact in one word for that scan too. Presence
               bits precede the payload and may use the preceding gap. */
            if(part->refs) w->bits=((w->bits+part->options+63)/64)*64-part->options;
            if(w->bits+part->bits>VR_BITS)
                om_fail("E_VIRT_RECORD_WIDTH","%s 묶음의 %d번째 칸까지 %d비트가 필요합니다. 이 기기의 한 값은 최대 %d비트입니다.",
                        types[t].spelling,j+1,w->bits+part->bits,VR_BITS);
            w->offset[j]=(uint16_t)w->bits;
            if(part->refs) {
                if(!w->lists) w->lists=om_alloc(VR_WORDS*sizeof(Type));
                int first=(w->bits+part->options)/64;
                w->refs|=part->refs<<first;
                for(unsigned bits=part->refs,k=0;bits;bits>>=1,k++)
                    if(bits&1) w->lists[first+k]=part->lists[k];
            }
            vr_append(w,part,w->bits);
            w->bits+=part->bits;
        }
    } else om_fail("E_VIRT_CHANNEL","이 기기의 묶음에는 고정 폭 정수, 비트열, 판정, 논리, 선택과 이들로 만든 묶음을 넣을 수 있습니다. 작업 안에서는 단일 값 목록도 지원합니다.");
    if(w->bits>VR_BITS)
        om_fail("E_VIRT_RECORD_WIDTH","%s 값에 %d비트가 필요합니다. 이 기기의 한 값은 최대 %d비트입니다.",
                types[t].spelling,w->bits,VR_BITS);
    core_require(w->bits>0);
    if(!w->refs && w->bits>io->max_bits) io->max_bits=w->bits;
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

#include "targets/virt/record_frames.inc"
#include "targets/virt/record_bits.inc"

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
    /* The test board accepts the two shifts but has no ANDI decoder. */
    if(e->boot && !offset && w->bits<=11) rv_i(e,19,reg,7,reg,(int)vr_low(w->bits));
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
    vr_slice(e,T0,pos+w->options,w->bits-w->options,fixed_signed(w->leaf));
    rv_set(e,slot,T0);
}
static void vr_pack(RvEmit *e,VrWord *words,Type t,int base,int count,const int *slots,int copy) {
    CoreRecord *r=core_records+t;
    VrWord *record=words+t;
    if(record->bits>64) {
        vr_assemble(e,words,t,base,count,slots,copy);
        return;
    }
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
static VrWord *vr_list_comparison(VirtIO *io,CoreInst *i) {
    if(i->op!=IR_BINARY || !io->words) return NULL;
    VrWord *w=io->words+i->a;
    if(!w->refs || w->chunk || types[w->leaf].family!=F_RECORD) return NULL;
    if(w->compare_depth>VALUE_COMPARE_DEPTH)
        om_fail("E_VIRT_LIST","목록 항목까지 비교 깊이가 %d단계를 넘습니다. 안쪽 칸을 꺼내 비교하세요.",VALUE_COMPARE_DEPTH);
    core_require(i->a==i->b && (equal(i->primitive,"=")||equal(i->primitive,"!=")));
    return w;
}
static void vr_compare(RvEmit *e,VrWord *w,CoreInst *i,int base) {
    if(w->chunk)
        om_fail("E_VIRT_FILE","조각을 포함한 묶음이나 선택 전체의 비교는 아직 지원하지 않습니다. 조각을 꺼내 직접 비교하세요.");
    core_require(!w->refs);
    int same=equal(i->primitive,"=");
    if(!same&&!equal(i->primitive,"!="))
        om_fail("E_VIRT_CHANNEL","묶음에는 같음과 다름 비교를 사용하세요.");
    if(w->bits>64) {
        vr_compare_many(e,w,base,same);
        rv_set(e,base,T0);
        return;
    }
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
        rv_li(e,T0,w->unknown[0]);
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
        case IR_VARIANT: case IR_MAKE_VARIANT: {
            /* Clear the unused tail before a collection can observe the
               result. Packed constructors already have the payload on top. */
            VirtIO *io=e->boot->tasks->io;
            VrPayload out=vr_payload(io,i->type);
            if(!out.refs || !out.extra) return 0;
            Type inner=i->op==IR_MAKE_VARIANT?payload_type(i->type,i->a):0;
            int used=inner?vr_extra(io,inner):0;
            for(int j=used+1;j<=out.extra;j++) vr_set(e,h-!!inner,j,0);
            return 0;
        }
        case IR_MAKE_RECORD: case IR_MAKE_COPY: {
            int copy=i->op==IR_MAKE_COPY;
            vr_pack(e,words,i->type,h-i->b-copy,i->b,i->arg_slots,copy);
            return 1;
        }
        case IR_LOAD: vr_move(e,e->operands+h,1+i->a,i->type); return 0;
        case IR_STORE: vr_move(e,1+i->a,e->operands+h-1,i->type); return 0;
        case IR_PAYLOAD: vr_move(e,e->operands+h-2,e->operands+h-1,i->type); return 0;
        case IR_RETURN: vr_exchange(e,i->type,e->operands+h-1,0,1); return 0;
        case IR_RECORD:
            for(int j=0;j*64<words[i->type].bits;j++) vr_set(e,h,j,0);
            return 1;
        case IR_COPY: return 1;
        case IR_PUT:
            if(types[i->b].family!=F_RECORD) return 0;
            vr_pack(e,words,i->b,h-2,1,&i->a,1);
            return 1;
        case IR_FIELD:
            if(words[i->a].bits>64) vr_extract(e,words+i->type,words[i->a].offset[i->b],h-1);
            else vr_field(e,words+i->type,words[i->a].offset[i->b],h-1);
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
