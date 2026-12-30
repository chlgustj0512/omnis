/* Each verified value instruction replaces its inputs with one result.
   The caller owns frame layout, admission, charging, and the live bound.
   Leave all inputs in their published slots until evaluation has finished:
   even text operations and list copies can collect. sp is the local stack
   height, not the last height saved at a suspension. */
static inline int core_value_step(CoreMachine *m,CoreInst *i,int pc,Value *stack,int sp) {
    Type t=i->type;
    switch(i->op) {
        case IR_UNARY:
            stack[sp-1]=unary_value((ExprKind)i->b,i->primitive,t,stack[sp-1]);
            return sp;
        case IR_BINARY: {
            int base=sp-2;
            Value right=stack[base+1];
            if(loaded_obc&&t==TY_INTEGER&&equal(i->primitive,"^")) core_require(right.number.sign>=0);
            unsigned length=member_trace&&i->c==EX_AT?stack[base].length:0;
            stack[base]=binary_value((ExprKind)i->c,i->primitive,t,stack[base],right);
            if(member_trace&&i->c==EX_AT) {
                unsigned pos=0;
                if(stack[base].tag==V_SOME) core_require(num_bounded_unsigned(right.number,length,&pos)&&pos>0);
                member_op(m,i,pc,"at",base,base,2,0,length,pos?(int)(pos-1):-1,NULL,0);
            }
            return base+1;
        }
        case IR_TEXT_TAKE: case IR_TEXT_REPLACE: {
            int base=sp-3;
            stack[base]=text_ternary_value(text_instruction(i->op),t,stack[base],stack[base+1],stack[base+2]);
            return base+1;
        }
        case IR_ARRAY_OP: {
            int base=sp-(i->b==ARR_AT?2:1);
            Value a=stack[base];
            unsigned pos=i->b==ARR_AT?zero_offset(a.length,stack[base+1]):(unsigned)i->c;
            Value value=array_value((ArrayOp)i->b,t,a,pos);
            if(member_trace) {
                int slot=-1;
                if(i->b==ARR_FROM) slot=(int)types[types[t].first].array_length;
                else if((i->b==ARR_AT||i->b==ARR_GET)&&pos<a.length) slot=(int)pos;
                member_op(m,i,pc,array_trace_words[i->b],base,base,sp-base,i->b==ARR_FROM?0:-1,a.length,slot,NULL,0);
            }
            stack[base]=value;
            return base+1;
        }
        case IR_LIST_REPLACE: {
            int base=sp-3;
            unsigned length=stack[base].length,position=list_position(stack[base],stack[base+1]);
            stack[base]=replace_list(t,stack[base],position,stack[base+2]);
            if(member_trace) {
                int slot=position?(int)position-1:-1;
                if(position) member_op(m,i,pc,"replacement-value",base+2,base+1,2,0,length,slot,NULL,0);
                member_op(m,i,pc,"replace",base,base,3,0,length,slot,NULL,0);
            }
            return base+1;
        }
        default: om_fail("E_INTERNAL","값 계산 명령이 아닙니다.");
    }
}
