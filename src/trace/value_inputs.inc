/* Optional lowering for a verified, effect-free batch only. The executable
   image, instruction count, parameter slots and nominal record type stay intact.
   Each eligible value lives entirely in a Value, including across GC points. */
#define OM_VALUE_INPUTS 1
static int om_inputs_active;
static unsigned long om_inputs_count;
static uint16_t *om_input_masks;
_Static_assert(MAX_PARAMS<=16,"input slot mask");

static int om_input_shape(Type t) {
    return types[t].family==F_RECORD && core_records[t].count==1 &&
           core_records[t].fields[0]==TY_INTEGER;
}

/* Inspect every load, even those in branches not taken by a particular test.
   No whole-record read may escape through a return, store or nested call. */
static void om_input_prepare(void) {
    core_require(loaded_obc);
    om_input_masks=om_alloc((size_t)function_count*sizeof(*om_input_masks));
    for(int fn=0;fn<function_count;++fn) {
        const CoreFunction *f=&core_functions[fn];
        unsigned candidates=0,seen=0;
        for(int k=0;k<f->params;++k)
            if(om_input_shape(f->locals[k])) candidates|=1u<<k;
        for(int pc=0; candidates && pc<f->count; ++pc) {
            const CoreInst *i=&f->code[pc];
            if((i->op!=IR_LOAD && i->op!=IR_STORE) || (unsigned)i->a>=(unsigned)f->params) continue;
            unsigned bit=1u<<i->a;
            if(!(candidates&bit)) continue;
            const CoreInst *next=pc+1<f->count?i+1:NULL;
            if(i->op==IR_LOAD && next && next->op==IR_FIELD && next->a==i->type &&
               next->b==0 && next->type==TY_INTEGER) seen|=bit;
            else candidates&=~bit;
        }
        om_input_masks[fn]=(uint16_t)(candidates&seen);
    }
    om_inputs_active=1;
    om_inputs_count=0;
}

/* From this constructor to the call allow only operations that cannot touch
   its value. Use the call's named-argument permutation, not declaration order.
   An unknown operation, branch or long region falls back to normal storage. */
static int om_input_pack(const CoreFunction *f,int pc,const CoreInst *make,Value *v) {
    if(make->b!=1 || !om_input_shape(make->type) || make->arg_slots[0]!=0 ||
       v->type!=TY_INTEGER || v->inline_type) return 0;
    int above=0;
    for(int end=pc+4*MAX_PARAMS;pc<f->count && pc<end;++pc) {
        const CoreInst *i=&f->code[pc];
        if(i->op==IR_TICK) continue;
        if(i->op==IR_CONST || i->op==IR_LOAD) {
            if(++above>=MAX_PARAMS) return 0;
            continue;
        }
        if(i->op==IR_MAKE_RECORD && above && i->b==1) continue;
        if(i->op!=IR_CALL || above>=i->b) return 0;
        int slot=i->arg_slots[i->b-1-above];
        if(!(om_input_masks[i->a]&(1u<<slot)) || core_functions[i->a].locals[slot]!=make->type)
            return 0;
        /* The existing inline_type GC path follows both big-integer limbs.
           No pointer into a movable stack or list is retained. */
        v->inline_type=TY_INTEGER;
        v->type=make->type;
        ++om_inputs_count;
        return 1;
    }
    return 0;
}

static Value om_input_field(Value v,const CoreInst *i) {
    if(!om_inputs_active || !v.inline_type) return v.storage->items[i->b];
    core_require(om_inputs_active && v.inline_type==TY_INTEGER && v.type==i->a &&
                 i->type==TY_INTEGER && i->b==0 && om_input_shape(v.type));
    return unwrap(v);
}
