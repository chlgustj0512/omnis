/* Optional lowering for a verified pure batch or file fold. The executable
   image, instruction count, parameter slots and nominal record type stay intact.
   Each eligible value lives entirely in a Value, including across GC points. */
#define OM_VALUE_INPUTS 1
static int om_inputs_active;
static uint64_t om_inputs_count;
static uint16_t *om_input_masks;
_Static_assert(MAX_PARAMS<=16,"input slot mask");

static int om_input_shape(Type t) {
    if(types[t].family!=F_RECORD) return 0;
    const CoreRecord *r=&core_records[t];
    if(r->count<1 || r->count>OM_INPUT_WORDS) return 0;
    for(int k=0;k<r->count;++k)
        if(r->fields[k]!=TY_INTEGER && r->fields[k]!=TY_BOOLEAN && r->fields[k]!=TY_LOGIC) return 0;
    return 1;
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
               i->type==f->locals[i->a] && (unsigned)next->b<(unsigned)core_records[i->type].count &&
               next->type==core_records[i->type].fields[next->b]) seen|=bit;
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
static int om_input_direct(const CoreFunction *f,int pc,Type type) {
    int above=0;
    for(int end=pc+4*MAX_PARAMS;pc<f->count && pc<end;++pc) {
        const CoreInst *i=&f->code[pc];
        if(i->op==IR_TICK) continue;
        if(i->op==IR_CONST || i->op==IR_LOAD) {
            if(++above>=MAX_PARAMS) return 0;
            continue;
        }
        if(i->op==IR_MAKE_RECORD && i->b>0 && i->b<=above) {
            above-=i->b-1;
            continue;
        }
        if(i->op!=IR_CALL || above>=i->b) return 0;
        int slot=i->arg_slots[i->b-1-above];
        return (om_input_masks[i->a]&(1u<<slot)) && core_functions[i->a].locals[slot]==type;
    }
    return 0;
}

static int om_input_pack(const CoreFunction *f,int pc,const CoreInst *make,Value *v) {
    Type type=make->type;
    const CoreRecord *r=&core_records[type];
    if(make->b!=r->count || !om_input_shape(type) || !om_input_direct(f,pc,type)) return 0;
    if(r->count==1 && r->fields[0]==TY_INTEGER) {
        if(make->arg_slots[0]!=0 || v->type!=TY_INTEGER || v->inline_type) return 0;
        /* The existing inline_type GC path follows both big-integer limbs.
           No pointer into a movable stack or list is retained. */
        v->inline_type=TY_INTEGER;
        v->type=type;
    } else {
        /* Build off-stack: a late fallback must preserve all original
           operands, including named arguments supplied out of order.
           The null storage pointer is intentional. GC sees no heap edges. */
        Value packed={.type=type,.input={0},.length=(unsigned)r->count};
        unsigned seen=0;
        for(int p=0;p<r->count;++p) {
            int slot=make->arg_slots[p];
            if((unsigned)slot>=(unsigned)r->count || (seen&(1u<<slot)) ||
               v[p].type!=r->fields[slot] || v[p].inline_type) return 0;
            seen|=1u<<slot;
            if(v[p].type==TY_INTEGER) {
                const Number *n=&v[p].number;
                if(!n->word || n->d!=1) return 0;
                packed.input.words[slot]=n->n;
                if(n->sign<0) packed.input.negative|=1u<<slot;
            } else {
                packed.input.words[slot]=(unsigned)v[p].boolean;
            }
        }
        *v=packed;
    }
    ++om_inputs_count;
    return 1;
}

static Value om_input_field(Value v,const CoreInst *i) {
    if(!om_inputs_active) return v.storage->items[i->b];
    if(v.inline_type) {
        core_require(v.inline_type==TY_INTEGER && v.type==i->a && i->type==TY_INTEGER &&
                     i->b==0 && core_records[v.type].count==1);
        return unwrap(v);
    }
    if(v.storage) return v.storage->items[i->b];
    core_require(v.type==i->a && v.length<=OM_INPUT_WORDS && (unsigned)i->b<v.length &&
                 core_records[v.type].fields[i->b]==i->type);
    uint64_t word=v.input.words[i->b];
    if(i->type==TY_INTEGER) {
        int sign=(v.input.negative&(1u<<i->b))?-1:word!=0;
        return (Value){.type=TY_INTEGER,.number={.word=1,.sign=sign,.n=word,.d=1}};
    }
    core_require(i->type==TY_BOOLEAN || i->type==TY_LOGIC);
    return (Value){.type=i->type,.boolean=(int)word};
}
