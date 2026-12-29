/* Binary combinational domain only. Wires 0,1 are constants. Interning
   immutable gates produces a topological single-driver graph by construction. */
#define NET_LIMIT 16384
typedef struct NetWord NetWord;
struct NetWord { int pin[64], fail; const Number *literal; int neg; NetWord *fields; };
typedef struct { char op; int a,b,live,depth,chain,value,select; CoreInst *at; } NetGate;
typedef struct {
    NetGate gates[NET_LIMIT]; int heads[NET_LIMIT],count,work,live,depth;
    CoreInst *at; int *active; NetWord *inputs,output; int four_state;
} Net;
static Type net_payload(Type t) {
    return types[t].family==F_RESULT&&types[t].second==TY_TEXT?types[t].first:t;
}
static int net_width(Type t) {
    int width=packed_width(t);
    if(width) return width;
    om_fail("E_NET_TYPE","이 자료형을 1~64개의 회로 선에 담을 수 없습니다.");
    return 0;
}
static void net_op_error(void) {
    om_fail("E_NET_OP","조합 회로로 바꿀 수 없는 계산입니다. 일반 실행기를 사용하세요.");
}
static int net_new(Net *n,char op,int a,int b) {
    if(n->count>=NET_LIMIT) om_fail("E_NET_LIMIT","회로 연결 수의 한도를 넘었습니다.");
    int k=n->count++;
    n->gates[k]=(NetGate){.op=op,.a=a,.b=b,.at=n->at};
    return k;
}
#ifdef OMNIS_GATE_RECIPES
#include "gates.inc"
#else
static int gate(Net *n,char op,int a,int b) {
    if(a>b) {int tmp=a; a=b; b=tmp;}
    if(!n->four_state||b<=1) {
        if(a==b) return op=='^'?0:a;
        if(a==0) return op=='&'?0:b;
        if(a==1) {
            if(op=='&') return b;
            if(op=='|') return 1;
            NetGate *g=&n->gates[b];
            if(g->op=='^'&&g->a==1) return g->b;
        }
    } else {
        /* Z & 1 and X ^ X both yield X. Only controlling constants
           preserve the full four-state truth table here. */
        if(op=='&'&&a==0) return 0;
        if(op=='|'&&a==1) return 1;
    }
    unsigned h=((unsigned)a*251u+(unsigned)b*65599u+(unsigned)op)%NET_LIMIT;
    for(int k=n->heads[h];k;k=n->gates[k].chain) {
        NetGate *g=&n->gates[k];
        if(g->op==op&&g->a==a&&g->b==b) return k;
    }
    int k=net_new(n,op,a,b),x=n->gates[a].depth,y=n->gates[b].depth;
    n->gates[k].depth=1+(x>y?x:y);
    n->gates[k].chain=n->heads[h]; n->heads[h]=k;
    return k;
}
static int net_not(Net *n,int a) { return gate(n,'^',1,a); }
static int net_mux(Net *n,int s,int yes,int no) {
    if(yes==no||s<2) return s?yes:no;
    if(n->four_state) {
        int pin=net_new(n,'?',yes,no);
        n->gates[pin].select=s;
        int depth=n->gates[yes].depth;
        if(n->gates[no].depth>depth) depth=n->gates[no].depth;
        if(n->gates[s].depth>depth) depth=n->gates[s].depth;
        n->gates[pin].depth=depth+1;
        return pin;
    }
    int x=gate(n,'&',s,yes),y=gate(n,'&',net_not(n,s),no);
    return gate(n,'|',x,y);
}
#endif
static NetWord net_const(uint64_t bits) {
    NetWord r={0};
    for(int k=0;k<64;k++) r.pin[k]=(int)((bits>>k)&1);
    return r;
}
#ifndef OMNIS_GATE_RECIPES
/* Build the less-than predicate from low to high bits. The highest
   differing bit decides. Signed ordering reverses the sign bit. */
static int net_less(Net *n,const NetWord *a,const NetWord *b,int width,int sign) {
    int lt=0;
    for(int k=0;k<width;k++) {
        int different=gate(n,'^',a->pin[k],b->pin[k]);
        lt=net_mux(n,different,sign&&k==width-1?a->pin[k]:b->pin[k],lt);
    }
    return lt;
}
#endif
static NetWord net_shift(Net *n,CoreInst *i,NetWord a,NetWord b) {
    int width=bit_width(i->a),dst=bit_width(net_payload(i->type));
    int end=equal(i->primitive,"slice")?width-dst+1:width;
    NetWord off={0};
    if(b.literal) {
        Number v=b.neg?num_neg(*b.literal):*b.literal;
        off=net_const(v.sign<0||!v.word?UINT64_MAX:v.n);
    } else {
        int size=net_width(i->b);
        for(int k=0;k<64;k++)
            off.pin[k]=k<size?b.pin[k]:fixed_bits[i->b]<0?b.pin[size-1]:0;
    }
    NetWord limit=net_const((unsigned)end);
    a.fail=net_not(n,net_less(n,&off,&limit,64,0));
    for(int s=0;(1<<s)<end;s++) {
        NetWord old=a;
        int step=equal(i->primitive,"shift_left")?-(1<<s):(1<<s);
        for(int k=0;k<width;k++) {
            int j=k+step;
            a.pin[k]=net_mux(n,off.pin[s],j<0||j>=width?0:old.pin[j],old.pin[k]);
        }
    }
    return a;
}
static NetWord net_sum(Net *n,CoreInst *i,NetWord a,NetWord b) {
    const char *op=i->primitive; char calc=*fixed_operator(op);
    if(calc!='+'&&calc!='-') net_op_error();
    Type t=net_payload(i->type);
    int w=net_width(t),neg=fixed_bits[t]<0,sub=calc=='-',carry=sub,prev=0;
    NetWord r={0};
    for(int k=0;k<w;k++) {
        prev=carry;
#ifdef OMNIS_GATE_RECIPES
        r.pin[k]=gate_recipe(n,sub?G_SUB:G_ADD,a.pin[k],b.pin[k],prev,&carry);
#else
        int x=a.pin[k],y=sub?net_not(n,b.pin[k]):b.pin[k];
        int p=gate(n,'^',x,y);
        r.pin[k]=gate(n,'^',p,carry);
        int g=gate(n,'&',x,y),c=gate(n,'&',p,carry);
        carry=gate(n,'|',g,c);
#endif
    }
    int over=neg?gate(n,'^',prev,carry):sub?net_not(n,carry):carry;
    if(i->type!=t) r.fail=over;
    else if(!strncmp(op,"saturate",8))
        for(int k=0;k<w;k++) {
            int bound=neg?(k==w-1?a.pin[w-1]:net_not(n,a.pin[w-1])):!sub;
            r.pin[k]=net_mux(n,over,bound,r.pin[k]);
        }
    return r;
}
static NetWord net_unary(Net *n,CoreInst *i,NetWord a) {
    const char *op=i->primitive;
    if(equal(op,"+")||equal(op,"reinterpret")) return a;
    if(equal(op,"-")) {
        if(a.literal) { a.neg=!a.neg; return a; }
        return net_sum(n,i,net_const(0),a);
    }
    if(equal(op,"bit_not")||equal(op,"not")) {
        for(int k=0;k<net_width(i->a);k++) a.pin[k]=net_not(n,a.pin[k]);
        return a;
    }
    if(a.literal&&fixed(net_payload(i->type))&&fixed_arity(op)==1) {
        Value v=fixed_convert(op,i->type,a.neg?num_neg(*a.literal):*a.literal);
        NetWord r=net_const(v.number.sign<0?0-v.number.n:v.number.n);
        r.fail=v.tag==V_ERR; return r;
    }
    net_op_error(); return a;
}
static NetWord net_binary(Net *n,CoreInst *i,NetWord a,NetWord b) {
    const char *op=i->primitive;
    if(bit_checked(op)) return net_shift(n,i,a,b);
    int w=net_width(i->a);
    NetWord r={0};
    if(equal(op,"concat")) {
        r=b;
        memcpy(r.pin+net_width(i->b),a.pin,(size_t)w*sizeof(int)); return r;
    }
    if(bit_arity(op)==2||equal(op,"and")||equal(op,"or")) {
        char g=equal(op,"bit_and")||equal(op,"and")?'&':equal(op,"bit_xor")?'^':'|';
        for(int k=0;k<w;k++) r.pin[k]=gate(n,g,a.pin[k],b.pin[k]);
        return r;
    }
    if(fixed(i->a)&&(fixed_math(op)||fixed_arity(op)==2)) return net_sum(n,i,a,b);
    if(equal(op,"=")||equal(op,"!=")) {
        int different=0;
        for(int k=0;k<w;k++) different=gate(n,'|',different,gate(n,'^',a.pin[k],b.pin[k]));
        r.pin[0]=equal(op,"!=")?different:net_not(n,different);
    } else if(precedence(op)==30&&fixed(i->a)) {
        int rev=equal(op,">")||equal(op,"<=");
        int lt=net_less(n,rev?&b:&a,rev?&a:&b,w,fixed_bits[i->a]<0);
        r.pin[0]=strlen(op)==2?net_not(n,lt):lt;
    } else net_op_error();
    return r;
}
/* Symbolically execute the verified, forward-only core. Each conditional
   has its own local environment and pending failure. Merge only at return. */
typedef struct {
    CoreFunction *f;
    int pc,sp,pending;
    NetWord *frame;
} NetPath;
static NetWord net_call(Net *n,int index,NetWord *args,int *slots,int depth);
static void net_check_word(Net *n,Type t) {
    if(n->four_state&&types[t].family==F_RECORD) {
        for(Node *field=record_decls[t]->child;field;field=field->next)
            (void)net_width(field->declared);
    } else (void)net_width(net_payload(t));
}
static NetWord net_select_word(Net *n,int cond,NetWord yes,NetWord no,Type t) {
    NetWord value={0};
    if(types[t].family==F_RECORD&&n->four_state) {
        value.fields=om_alloc((size_t)core_records[t].count*sizeof(NetWord));
        for(int k=0;k<core_records[t].count;k++)
            value.fields[k]=net_select_word(n,cond,yes.fields[k],no.fields[k],core_records[t].fields[k]);
    } else {
        for(int k=0;k<net_width(net_payload(t));k++)
            value.pin[k]=net_mux(n,cond,yes.pin[k],no.pin[k]);
    }
    value.fail=net_mux(n,cond,yes.fail,no.fail); return value;
}
static size_t net_frame_size(CoreFunction *f) {
    return ((size_t)f->slots+(size_t)f->stack_size+1)*sizeof(NetWord);
}
static NetWord net_path(Net *n,NetPath p,int depth) {
    if(depth>48) om_fail("E_NET_LIMIT","회로의 호출·분기가 너무 깊습니다.");
    CoreFunction *f=p.f;
    NetWord *stack=p.frame+f->slots;
    while(p.pc<f->count) {
        CoreInst *i=f->code+p.pc++;
        n->at=i; location(i->source); current_line=i->line;
        if(++n->work>50000) om_fail("E_NET_LIMIT","펼친 회로가 너무 큽니다.");
        Type t=i->type;
        switch(i->op) {
            case IR_TICK: break;
            case IR_CONST:
                if(t==TY_INTEGER) stack[p.sp++]=(NetWord){.literal=&i->literal->number};
                else if(bit_width(t)) stack[p.sp++]=net_const(i->literal->number.n);
                else if(t==TY_BOOLEAN) stack[p.sp++]=net_const((unsigned)i->literal->boolean);
                else net_op_error();
                break;
            case IR_DROP: --p.sp; break;
            case IR_STORE:
                if(t!=TY_INTEGER) net_check_word(n,t);
                p.frame[i->a]=stack[--p.sp]; break;
            case IR_LOAD: stack[p.sp++]=p.frame[i->a]; break;
            case IR_MAKE_LIST: {
                if(types[t].family!=F_ARRAY) net_op_error();
                (void)net_width(t);
                int part=net_width(types[t].first);
                NetWord result={0};
                p.sp-=i->a;
                for(int k=0;k<i->a;++k)
                    memcpy(result.pin+k*part,stack[p.sp+k].pin,(size_t)part*sizeof(int));
                stack[p.sp++]=result; break;
            }
            case IR_ARRAY_OP: {
                if(i->b!=ARR_GET) net_op_error();
                (void)net_width(i->a);
                int part=net_width(t);
                NetWord item={0};
                memcpy(item.pin,stack[p.sp-1].pin+i->c*part,(size_t)part*sizeof(int));
                stack[p.sp-1]=item; break;
            }
            case IR_FIELD:
                if(!n->four_state) net_op_error();
                stack[p.sp-1]=stack[p.sp-1].fields[i->b]; break;
            case IR_MAKE_COPY: case IR_MAKE_RECORD: {
                if(!n->four_state) net_op_error();
                net_check_word(n,t);
                size_t bytes=(size_t)core_records[t].count*sizeof(NetWord);
                NetWord result={.fields=om_alloc(bytes)};
                p.sp-=i->b;
                if(i->op==IR_MAKE_COPY) memcpy(result.fields,stack[p.sp-1].fields,bytes);
                for(int k=0;k<i->b;k++) result.fields[i->arg_slots[k]]=stack[p.sp+k];
                if(i->op==IR_MAKE_COPY) --p.sp;
                stack[p.sp++]=result; break;
            }
            case IR_UNARY:
                stack[p.sp-1]=net_unary(n,i,stack[p.sp-1]); break;
            case IR_BINARY:
                --p.sp;
                stack[p.sp-1]=net_binary(n,i,stack[p.sp-1],stack[p.sp]); break;
            case IR_CALL:
                p.sp-=i->b;
                stack[p.sp]=net_call(n,i->a,stack+p.sp,i->arg_slots,depth+1);
                ++p.sp; break;
            case IR_PROPAGATE:
                (void)net_width(net_payload(t));
                p.pending=gate(n,'|',p.pending,stack[p.sp-1].fail);
                stack[p.sp-1].fail=0; break;
            case IR_MAKE_VARIANT:
                if(i->a!=V_OK||net_payload(t)==t) net_op_error();
                (void)net_width(net_payload(t)); break;
            case IR_RETURN: {
                NetWord r=stack[p.sp-1]; r.fail=gate(n,'|',p.pending,r.fail);
                return r;
            }
            case IR_JUMP:
                if(i->a<p.pc) net_op_error();
                p.pc=i->a; break;
            case IR_BRANCH: case IR_SHORT: {
                if(t!=TY_BOOLEAN) net_op_error();
                int cond=stack[p.sp-1].pin[0],yes=i->b,no=i->a;
                if(i->op==IR_BRANCH) --p.sp;
                else { no=p.pc; if(!i->a) cond=net_not(n,cond); }
                if(no<p.pc||yes<p.pc) net_op_error();
                NetPath branch=p; branch.pc=yes; p.pc=no;
                branch.frame=om_alloc(net_frame_size(f));
                memcpy(branch.frame,p.frame,net_frame_size(f));
                NetWord a=net_path(n,branch,depth+1),b=net_path(n,p,depth+1);
                n->at=i; location(i->source); current_line=i->line;
                return net_select_word(n,cond,a,b,f->result);
            }
            default: net_op_error();
        }
    }
    net_op_error(); return net_const(0);
}
static NetWord net_call(Net *n,int index,NetWord *args,int *slots,int depth) {
    if(n->active[index]) om_fail("E_NET_CYCLE","조합 회로에서는 함수가 자신을 다시 호출할 수 없습니다.");
    n->active[index]=1;
    CoreFunction *f=&core_functions[index];
    location(f->source); net_check_word(n,f->result);
    NetPath path={.f=f,.frame=om_alloc(net_frame_size(f))};
    for(int j=0;j<f->params;j++) {
        int slot=slots?slots[j]:j;
        net_check_word(n,f->locals[slot]); path.frame[slot]=args[j];
    }
    NetWord r=net_path(n,path,depth);
    n->active[index]=0; return r;
}
static Net *net_build(int entry) {
    Net *n=om_alloc(sizeof(*n));
    n->count=2; n->gates[1].value=1;
    n->active=om_alloc((size_t)function_count*sizeof(int));
    CoreFunction *f=&core_functions[entry];
    n->inputs=om_alloc(((size_t)f->params+1)*sizeof(NetWord));
    for(int j=0;j<f->params;j++) {
        location(functions[entry].inputs[j]);
        for(int k=0;k<net_width(f->locals[j]);k++)
            n->inputs[j].pin[k]=net_new(n,'i',j,k);
    }
    n->output=net_call(n,entry,n->inputs,NULL,0);
    int err=n->output.fail;
    n->gates[err].live=1;
    for(int k=0;k<net_width(net_payload(f->result));k++) {
        int pin=net_mux(n,err,0,n->output.pin[k]);
        n->output.pin[k]=pin; n->gates[pin].live=1;
    }
    for(int k=n->count-1;k>=2;k--) {
        NetGate *g=n->gates+k;
        if(!g->live||g->op=='i') continue;
        if(g->a>=k||g->b>=k) om_fail("E_INTERNAL","회로에 순환 연결이 있습니다.");
        n->gates[g->a].live=n->gates[g->b].live=1;
        n->live++; if(g->depth>n->depth) n->depth=g->depth;
    }
    return n;
}
/* No names, comments or paths from user input are interpolated in HDL. */
static Buffer net_hdl(Net *n,CoreFunction *f) {
    Type t=net_payload(f->result);
    Buffer h={0}; char line[128];
    append(&h,"module omnis(\n");
    for(int j=0;j<f->params;j++) {
        snprintf(line,sizeof(line),"  input wire [%d:0] in%d,\n",net_width(f->locals[j])-1,j);
        append(&h,line);
    }
    if(t!=f->result) append(&h,"  output wire failed,\n");
    snprintf(line,sizeof(line),"  output wire [%d:0] out\n);\n",net_width(t)-1);
    append(&h,line);
    for(int k=0;k<n->count;k++) {
        NetGate *g=n->gates+k;
        if(!g->live) continue;
        if(k<2) snprintf(line,sizeof(line),"wire n%d = 1'b%d;\n",k,k);
        else if(g->op=='i') snprintf(line,sizeof(line),"wire n%d = in%d[%d];\n",k,g->a,g->b);
        else snprintf(line,sizeof(line),"wire n%d = n%d %c n%d;\n",k,g->a,g->op,g->b);
        append(&h,line);
    }
    for(int k=0;k<net_width(t);k++) {
        snprintf(line,sizeof(line),"assign out[%d] = n%d;\n",k,n->output.pin[k]);
        append(&h,line);
    }
    if(t!=f->result) {
        snprintf(line,sizeof(line),"assign failed = n%d;\n",n->output.fail);
        append(&h,line);
    }
    append(&h,"endmodule\n"); return h;
}
static void net_map(Net *n,int entry,Buffer h) {
    CoreFunction *f=&core_functions[entry]; Type t=net_payload(f->result);
    printf("{\"format\":\"net1\",\"sha256\":\"%s\",\"depth\":%d,\"gates\":%d,",revision_hash(h.data,h.length),n->depth,n->live);
    print_origin(f->source,f->source->line);
    fputs(",\"inputs\":[",stdout);
    for(int j=0;j<f->params;j++) {
        Node *in=functions[entry].inputs[j];
        printf("%s{\"port\":\"in%d\",\"name\":",j?",":"",j);
        print_core_string(in->name); fputs(",\"type\":",stdout); print_core_string(types[f->locals[j]].spelling);
        putchar(','); print_origin(in,in->line); fputs(",\"pins\":",stdout);
        print_numbers(n->inputs[j].pin,net_width(f->locals[j])); putchar('}');
    }
    fputs("],\"result\":",stdout); print_core_string(types[f->result].spelling);
    fputs(",\"out\":",stdout); print_numbers(n->output.pin,net_width(t));
    if(t!=f->result) printf(",\"failed\":%d",n->output.fail);
    fputs(",\"logic\":[",stdout);
    int first=1;
    for(int k=2;k<n->count;k++) {
        NetGate *g=n->gates+k;
        if(!g->live||g->op=='i') continue;
        printf("%s{\"pin\":%d,\"op\":\"%c\",\"a\":%d,\"b\":%d,\"unit\":%d,",first?"":",",k,g->op,g->a,g->b,g->at->source->unit);
        print_origin(g->at->source,g->at->line); putchar('}'); first=0;
    }
    puts("]}");
}
static void print_net_word(Type t,uint64_t value) {
    int width=net_width(t);
    uint64_t bits=value&fixed_mask(width);
    if(types[t].family==F_ARRAY) {
        Type item=types[t].first;
        int part=net_width(item);
        fputs("배열[",stdout);
        for(unsigned k=0;k<types[t].array_length;++k) {
            if(k) fputs(", ",stdout);
            print_net_word(item,bits>>(k*part));
        }
        putchar(']');
    } else if(bit_width(t)) {
        char s[67]; fputs(bit_string(s,width,bits),stdout);
    } else if(t==TY_BOOLEAN) fputs(bits?"참":"거짓",stdout);
    else {
        int negative=fixed_bits[t]<0&&(bits>>(width-1));
        printf("%s%llu",negative?"-":"",(unsigned long long)(negative?((0-bits)&fixed_mask(width)):bits));
    }
}
static void net_sim(Net *n,CoreFunction *f,int argc,char **argv) {
    location(f->source);
    if(argc!=f->params) om_fail("E_NET_INPUT","선언 순서대로 입력마다 비트열 하나를 넣으세요.");
    for(int j=0;j<argc;j++) {
        Value v=bit_literal(argv[j]); int w=net_width(f->locals[j]);
        if(bit_width(v.type)!=w) om_fail("E_NET_INPUT","in%d 입력은 %d칸이어야 합니다.",j,w);
        for(int k=0;k<w;k++) n->gates[n->inputs[j].pin[k]].value=(int)((v.number.n>>k)&1);
    }
    for(int k=2;k<n->count;k++) {
        NetGate *g=n->gates+k;
        if(!g->live||g->op=='i') continue;
        int a=n->gates[g->a].value,b=n->gates[g->b].value;
        g->value=g->op=='&'?a&b:g->op=='|'?a|b:a^b;
    }
    Type t=net_payload(f->result); int w=net_width(t);
    uint64_t v=0;
    for(int k=0;k<w;k++) v|=(uint64_t)n->gates[n->output.pin[k]].value<<k;
    if(n->gates[n->output.fail].value) { puts("실패(\"E_RANGE\")"); return; }
    if(t!=f->result) fputs("성공(",stdout);
    print_net_word(t,v);
    puts(t!=f->result?")":"");
}
static Net *compile_net(int entry) {
    portable_core=1;
    compile_core(entry);
    return net_build(entry);
}
static int net_cli(int argc,char **argv) {
    const char *op=argv[1];
    int packed=0; (void)load_checked(argv[2],&packed);
    int entry=find_callable(argv[3]);
    Net *n=compile_net(entry); CoreFunction *f=&core_functions[entry];
    if(equal(op,"sim-circuit")) net_sim(n,f,argc-4,argv+4);
    else {
        Buffer h=net_hdl(n,f);
        if(equal(op,"netlist")) net_map(n,entry,h);
        else if(equal(op,"build-circuit")) publish_bytes(argv[4],h.data,h.length,0,0);
        else {
            size_t size; const char *data=read_file_bytes(argv[4],ONS_LIMIT,&size);
            if(size!=h.length||memcmp(data,h.data,size)) om_fail("E_NET_VERIFY","회로 파일이 원본에서 재생성한 내용과 다릅니다.");
            puts("OK");
        }
    }
    return 0;
}
