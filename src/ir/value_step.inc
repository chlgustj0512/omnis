/* Each verified value instruction replaces its inputs with one result.
   The caller owns frame layout, admission, charging, and the live bound.
   Leave all inputs in their published slots until evaluation has finished:
   even text operations and list copies can collect. sp is the local stack
   height, not the last height saved at a suspension. */
static inline int core_value_step(CoreMachine *m,CoreInst *i,int pc,Value *stack,int sp) {
    Type t=i->type;
    switch(i->op) {
        case IR_CHUNK_LENGTH: {
            unsigned length=stack[sp-1].length;
            stack[sp-1]=(Value){.type=t,.number={.word=1,.sign=length!=0,.n=length,.d=1}};
            return sp;
        }
        case IR_CHUNK_AT:
            stack[sp-2]=bytes_at(t,stack[sp-2],stack[sp-2].length,stack[sp-1]);
            return sp-1;
        case IR_UNARY:
            stack[sp-1]=unary_value((ExprKind)i->b,i->primitive,t,stack[sp-1]);
            return sp;
        case IR_BINARY: {
            int base=sp-2;
            Value right=stack[base+1];
            if(uses_obc(task_run)&&t==TY_INTEGER&&equal(i->primitive,"^")) core_require(right.number.sign>=0);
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
                if(i->b==ARR_FROM) slot=(int)run_types()[run_types()[t].first].array_length;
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

/* The frame owns and marks the original collection across suspensions.
   The two frame layouts supply their own destination, NULL for times. */
static int core_iter_next(CoreMachine *m,CoreInst *i,int pc,CoreIterator *it,Value *dest) {
    Type t=i->type;
    if(uses_obc(task_run)) core_require(it->collection.type==t);
    if(it->index==it->count) { it->collection=(Value){.type=t}; return 0; }
    if(dest) {
        *dest=each_item(it->collection,it->index);
        if(member_trace&&sequence_type(t))
            member_op(m,i,pc,"element",-1-i->b,iterator_trace_slot(m,i->a),1,run_types()[t].family==F_ARRAY?-1:0,it->count,(int)it->index,NULL,0);
        else if(operand_trace)
            operand_define(i,pc,"boundary",operand_place(m,-1-i->b),operand_place(m,0),0,"iter.next");
    }
    ++it->index;
    return 1;
}
