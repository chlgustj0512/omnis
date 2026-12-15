/* A list built by one entry from a bounded traversal. The proof is about
   verified code, never the spelling, function name, or a successful run.
   Return the one-based source parameter. Zero keeps ordinary storage rules. */
static int om_region_output_input(const CoreFunction *f) {
    if(types[f->result].family!=F_LIST || f->iterators!=1) return 0;
    const CoreInst *code=f->code;
    int make=-1,init=-1,next=-1,add=-1,ret=-1;
    for(int p=0;p<f->count;++p) {
        const CoreInst *i=code+p;
        switch(i->op) {
            case IR_MAKE_LIST:
                if(make>=0 || i->a || i->type!=f->result) return 0;
                make=p; break;
            case IR_ITER_INIT:
                if(init>=0 || types[i->type].family!=F_LIST) return 0;
                init=p; break;
            case IR_ITER_NEXT:
                if(next>=0) return 0;
                next=p; break;
            case IR_BINARY:
                if(i->c==EX_APPEND) {
                    if(add>=0 || i->type!=f->result) return 0;
                    add=p;
                }
                break;
            case IR_RETURN:
                if(ret>=0) return 0;
                ret=p; break;
            case IR_PROPAGATE: return 0;
            default: break;
        }
    }
    if(make<0 || init<make+3 || next!=init+2 || add<=next || ret!=f->count-2 ||
       code[make+1].op!=IR_STORE || code[init-1].op!=IR_LOAD || code[init+1].op!=IR_TICK ||
       code[next].a!=code[init].a || code[next].b<0) return 0;
    int input=code[init-1].a, out=code[make+1].a, exit=code[next].c;
    if(input<0 || input>=f->params || out<f->params || out==code[next].b ||
       code[next].b==input || exit<=add+1 || exit>=ret || code[add+1].op!=IR_STORE ||
       code[add+1].a!=out || code[ret-1].op!=IR_LOAD || code[ret-1].a!=out) return 0;
    for(int p=exit;p<ret-1;++p) if(code[p].op!=IR_TICK) return 0;

    /* The empty accumulator has just two reads (append and final return)
       and two writes. It cannot escape to a helper, or alias the input. */
    int load=-1;
    for(int p=0;p<f->count;++p) {
        const CoreInst *i=code+p;
        if(i->op==IR_STORE && (i->a==input ||
           (i->a==out && p!=make+1 && p!=add+1))) return 0;
        if(i->op==IR_LOAD && i->a==out && p!=ret-1) {
            if(load>=0 || p<=next || p>=add) return 0;
            load=p;
        }
    }
    if(load<0) return 0;
    /* The element expression must consume exactly its own operands.
       No branch may enter it or the store that commits the new prefix. */
    int above=0;
    for(int p=load+1;p<add;++p) {
        const CoreInst *i=code+p;
        int take;
        switch(i->op) {
            case IR_TICK: continue;
            case IR_LOAD: case IR_CONST: take=0; break;
            case IR_UNARY: case IR_FIELD: take=1; break;
            case IR_BINARY: take=2; break;
            case IR_CALL: take=i->b; break;
            case IR_ARRAY_OP: take=i->b==ARR_AT?2:1; break;
            default: return 0;
        }
        if(above<take) return 0;
        above=above-take+1;
    }
    if(above!=1) return 0;

    /* Only the iterator can repeat the append. Every backward edge goes
       through its increment/check. Forward branches can skip an item. */
    for(int p=0;p<f->count;++p) {
        const CoreInst *i=code+p;
        int targets[3],count=0;
        switch(i->op) {
            case IR_JUMP: targets[count++]=i->a; break;
            case IR_SHORT: targets[count++]=i->b; break;
            case IR_TAG_BRANCH: targets[count++]=i->a; targets[count++]=i->b; break;
            case IR_BRANCH:
                targets[count++]=i->a; targets[count++]=i->b; targets[count++]=i->c; break;
            default: continue;
        }
        if(p<=next || p>=exit) return 0;
        for(int k=0;k<count;++k) {
            int dest=targets[k];
            if(dest==init+1 || dest==next) continue;
            if(dest<=p || dest>exit || (dest>load && dest<=add+1)) return 0;
        }
    }
    return input+1;
}
