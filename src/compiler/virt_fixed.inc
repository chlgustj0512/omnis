/* The board lowers an exact intermediate to a high and low register
   pair. The checked flag is separate: every 64-bit pattern remains data. */
static inline int rv_checked_in(const TypeInfo *info,Type t) {
    Family kind=info[t].family;
    return kind==F_OPTION||kind==F_OBSERVATION||kind==F_RESULT||kind==F_TASK_REASON;
}
static int rv_checked(Type t) { return rv_checked_in(run_types(),t); }
#include "conversion.inc"
/* T0 and T1 are the inputs, T2 the low word and A0 the high word. */
#include "targets/widths/widths.inc"
static void rv_narrow(RvEmit *e,CoreInst *i,int k,int binary) {
    const TypeInfo *info=e->program.info;
    const char *op=i->primitive;
    int checked=fixed_result_in(info,i->type);
    Type dst=checked?info[i->type].first:i->type;
    if(equal(op,"of")||(!binary&&equal(op,"+"))) return;
    rv_get(e,T0,k);
    if(equal(op,"widen")) {
        rv_conversion(e,CV_WIDEN,scalar_width_in(info,i->a),!fixed_unsigned_in(info,i->a));
        return;
    }
    int low_only=!strncmp(op,"wrap",4),unsigned_product=0;
    if(binary) {
        char calc=*fixed_operator(op); int uns=fixed_unsigned_in(info,i->a);
        rv_get(e,T1,k+1); rv_pair(e,calc,uns,low_only);
        unsigned_product=uns&&calc=='*';
    } else if(equal(op,"-")) {
        rv_conversion(e,CV_NEGATE,scalar_width_in(info,i->a),!fixed_unsigned_in(info,i->a));
        rv_pair(e,'-',fixed_unsigned_in(info,i->a),0);
    } else {
        int bits=fixed_in(info,i->a)?scalar_width_in(info,i->a):64;
        rv_conversion(e,low_only?CV_WRAP:CV_EXTEND,bits,!fixed_unsigned_in(info,i->a));
    }
    int width=scalar_width_in(info,dst),uns=fixed_unsigned_in(info,dst);
    rv_width_emit(e,k,NULL,width,uns,low_only?0:checked?1:unsigned_product?3:2);
    rv_set(e,k,T0);
}
static void rv_epilogue(RvEmit *e) {
    rv_ld(e,RA,0); rv_addi(e,SP,SP,e->layout->frame);
    rv_addi(e,DEPTH,DEPTH,1); rv_i(e,0x67,0,0,RA,0);
}
static int rv_u64_literal(const TypeInfo *info,CoreFunction *f,int pc) {
    ++pc;
    if(pc<f->count&&f->code[pc].op==IR_UNARY&&equal(f->code[pc].primitive,"+")) ++pc;
    return pc<f->count&&f->code[pc].op==IR_UNARY&&equal(f->code[pc].primitive,"of")&&
           scalar_key_in(info,f->code[pc].type)==64;
}
