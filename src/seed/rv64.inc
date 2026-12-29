/* OM-RV1, a closed program on a small RV64IM verification board.
   First lay out all reachable functions. Then resolve every jump relative
   to the instruction's address. No host assembler or linker is involved. */
#define RV_ROM 0x10000u
#define RV_MAX_CODE 0x100000u
#define RV_RAM 0x200000u
#define RV_RAM_SIZE 0x20000u
#define RV_ELF 4096u
#define RV_BREAK 0x00100073u
enum { RV_INT,RV_BOOL,RV_TRUTH,RV_RANGE,RV_DOMAIN,RV_LIMIT,RV_BAD,RV_UINT,RV_RESULT,RV_URESULT,
       RV_ZERO_DIVIDE=10,RV_EXACT=11,RV_POWER_DOMAIN=12 };
enum { RA=1,SP=2,T0=5,T1=6,T2=7,A0=10,A1=11,BUDGET=18,DEPTH=19,VREG=28 };
typedef struct { int start,frame,shadow,*offset,*depth,*ticks,*constants; } RvLayout;
typedef struct { int sign; unsigned num,den; } RxSmall;
typedef struct RxLink RxLink;
typedef struct {
    RvLayout *functions,*layout;
    int pc,operands;
    int *rx;
    RxLink *link;
    int omit;
    RxSmall *pool;
    int pool_count;
    unsigned char *code;
} RvEmit;
static void rv_put(unsigned char *p,uint64_t value,int size) {
    for(int j=0;j<size;++j) { p[j]=(unsigned char)value; value>>=8; }
}
static void rv_header(unsigned char *p,size_t size) {
    memset(p,0,RV_ELF);
    memcpy(p,"\177ELF\2\1\1",7);
    rv_put(p+16,2,2); rv_put(p+18,243,2); rv_put(p+20,1,4);
    rv_put(p+24,RV_ROM,8); rv_put(p+32,64,8);
    rv_put(p+52,64,2); rv_put(p+54,56,2); rv_put(p+56,1,2);
    /* One read+execute PT_LOAD. Stack RAM is supplied by the board. */
    rv_put(p+64,1,4); rv_put(p+68,5,4); rv_put(p+72,RV_ELF,8);
    rv_put(p+80,RV_ROM,8); rv_put(p+88,RV_ROM,8);
    rv_put(p+96,size,8); rv_put(p+104,size,8); rv_put(p+112,RV_ELF,8);
}
static void rv_word(RvEmit *e,uint32_t w) {
    if(e->omit) return;
    if((unsigned)e->pc>=RV_MAX_CODE) om_fail("E_RV_LIMIT","기계어가 1 MiB를 넘습니다.");
    if(e->code) rv_put(e->code+e->pc,w,4);
    e->pc+=4;
}
static void rv_i(RvEmit *e,unsigned opcode,int rd,int fn,int rs,int imm) {
    core_require(imm>=-2048&&imm<=2047);
    rv_word(e,((unsigned)imm<<20)|(rs<<15)|(fn<<12)|(rd<<7)|opcode);
}
static void rv_addi(RvEmit *e,int d,int s,int n) { rv_i(e,0x13,d,0,s,n); }
static void rv_li(RvEmit *e,int d,uint64_t n) {
    if(n<=2047) rv_addi(e,d,0,(int)n);
    else {
        rv_li(e,d,n>>11); rv_i(e,0x13,d,1,d,11);
        if(n&2047) rv_addi(e,d,d,(int)(n&2047));
    }
}
static void rv_r(RvEmit *e,int fn,int ext,int d,int a,int b) {
    rv_word(e,((unsigned)ext<<25)|(b<<20)|(a<<15)|(fn<<12)|(d<<7)|0x33);
}
static void rv_sd(RvEmit *e,int reg,int slot) {
    unsigned u=(unsigned)slot*8;
    core_require(u<2048);
    rv_word(e,((u>>5)<<25)|(reg<<20)|(SP<<15)|(3<<12)|((u&31)<<7)|0x23);
}
static void rv_ld(RvEmit *e,int reg,int slot) { rv_i(e,3,reg,3,SP,slot*8); }
static void rv_j(RvEmit *e,int rd,int target) {
    int delta=target-e->pc;
    core_require(delta>=-1048576&&delta<1048576&&!(delta&3));
    unsigned u=(unsigned)delta;
    rv_word(e,((u&0x100000)<<11)|((u&0x7fe)<<20)|((u&0x800)<<9)|(u&0xff000)|(rd<<7)|0x6f);
}
/* All local conditional skips are small and forward. Longer edges use JAL. */
static void rv_if(RvEmit *e,int fn,int a,int b,int skip) {
    core_require(skip>0&&skip<32&&!(skip&3));
    rv_word(e,(b<<20)|(a<<15)|(fn<<12)|(skip<<7)|0x63);
}
static void rv_stop(RvEmit *e,int reason) { rv_addi(e,A1,0,reason); rv_word(e,RV_BREAK); }
static void rv_guard(RvEmit *e,int fn,int a,int b,int reason) {
    rv_if(e,fn,a,b,12); rv_stop(e,reason);
}
static void rv_goto(RvEmit *e,int target) { rv_j(e,0,e->layout->offset[target]); }
/* The first four expression values occupy t3..t6. Save only the live
   prefix across calls. Deeper expressions spill into their frame slots. */
static void rv_get(RvEmit *e,int r,int k) {
    if(!e->rx&&k<4) rv_addi(e,r,VREG+k,0); else rv_ld(e,r,e->operands+k);
}
static void rv_set(RvEmit *e,int k,int r) {
    if(!e->rx&&k<4) rv_addi(e,VREG+k,r,0); else rv_sd(e,r,e->operands+k);
}
#include "rv_fixed.inc"
#include "rv_bits.inc"
#include "rv_exact.inc"
static int rv_type(Type t) {
    if(types[t].family==F_ARRAY&&packed_width(t)) return RV_UINT;
    if(bit_width(t)) return 63+bit_width(t);
    if(rv_checked(t)&&bit_width(types[t].first)) return 127+bit_width(types[t].first);
    if(fixed(t)) return rv_unsigned(t)?RV_UINT:RV_INT;
    if(rv_checked(t)) return rv_unsigned(types[t].first)?RV_URESULT:RV_RESULT;
    if(t==TY_INTEGER) return RV_INT;
    if(t==TY_BOOLEAN) return RV_BOOL;
    if(t==TY_LOGIC) return RV_TRUTH;
    om_fail("E_RV_TYPE","이 자료형은 기계어 대상에서 아직 지원하지 않습니다. 일반 실행기를 사용하세요.");
}
static void rv_binary(RvEmit *e,CoreInst *i) {
    const char *s=i->primitive;
    if(equal(s,"+")||equal(s,"-")) {
        int sub=equal(s,"-");
        rv_r(e,0,sub?32:0,T2,T0,T1);
        /* Signed overflow: result changed sign, and either the input signs
           differ (subtract) or the result differs from both inputs (add). */
        rv_r(e,4,0,A0,T0,T2);
        rv_r(e,4,0,A1,sub?T0:T2,T1);
        rv_r(e,7,0,A0,A0,A1);
        rv_guard(e,5,A0,0,RV_RANGE);
    } else if(equal(s,"*")) {
        rv_r(e,1,1,A0,T0,T1); rv_r(e,0,1,T2,T0,T1);
        rv_i(e,0x13,A1,5,T2,0x400+63); /* srai */
        rv_guard(e,0,A0,A1,RV_RANGE);
    } else if(equal(s,"%")&&i->a==TY_INTEGER&&i->b==TY_INTEGER&&i->type==TY_INTEGER) {
        /* REM by zero returns its dividend at the ISA level. Omnis must
           stop at the operator instead. MIN % -1 is exactly zero. */
        rv_guard(e,1,T1,0,RV_ZERO_DIVIDE);
        rv_r(e,6,1,T2,T0,T1);
    } else if(equal(s,"and")||equal(s,"or")) {
        /* The decisive left operand has already short-circuited. */
        rv_addi(e,T2,T1,0);
        if(i->type==TY_LOGIC) {
            rv_addi(e,A0,0,2); rv_addi(e,A1,0,equal(s,"or"));
            rv_if(e,1,T0,A0,12); rv_if(e,0,T1,A1,8); rv_addi(e,T2,0,2);
        }
    } else if(equal(s,"=")||equal(s,"!=")) {
        rv_r(e,4,0,T2,T0,T1);
        if(equal(s,"=")) rv_i(e,0x13,T2,3,T2,1);
        else rv_r(e,3,0,T2,0,T2);
        if(i->type==TY_LOGIC) {
            rv_addi(e,A0,0,2);
            rv_if(e,0,T0,A0,8); rv_if(e,1,T1,A0,8); rv_addi(e,T2,0,2);
        }
    } else if(equal(s,"<")||equal(s,">")||equal(s,"<=")||equal(s,">=")) {
        int swap=equal(s,">")||equal(s,"<=");
        rv_r(e,rv_unsigned(i->a)?3:2,0,T2,swap?T1:T0,swap?T0:T1);
        if(s[1]) rv_i(e,0x13,T2,4,T2,1);
    } else om_fail("E_RV_OP","이 계산은 아직 기계어로 만들 수 없습니다: %s",s);
}
static int rv_min_pair(CoreFunction *f,int pc) {
    if(pc<0||pc+1>=f->count) return 0;
    CoreInst *a=f->code+pc,*b=a+1;
    if(a->op!=IR_CONST||a->type!=TY_INTEGER||b->op!=IR_UNARY||!equal(b->primitive,"-")) return 0;
    Number n=a->literal->number;
    return n.word&&n.sign>0&&n.n==(UINT64_C(1)<<63);
}
/* Combine adjacent budget tests only when a jump cannot bypass the
   first test and the reported source location stays identical. */
static void rv_ticks(CoreFunction *f,RvLayout *l) {
    l->ticks=om_alloc((size_t)f->count*sizeof(int));
    unsigned char *target=om_alloc((size_t)f->count);
    for(int j=0;j<f->count;++j) {
        CoreInst *i=f->code+j;
        if(i->op==IR_JUMP||i->op==IR_BRANCH||i->op==IR_TAG_BRANCH) target[i->a]=1;
        if(i->op==IR_BRANCH||i->op==IR_TAG_BRANCH||i->op==IR_SHORT) target[i->b]=1;
        if(i->op==IR_BRANCH||i->op==IR_ITER_NEXT) target[i->c]=1;
    }
    for(int j=0;j<f->count;++j) {
        CoreInst *i=f->code+j;
        if(i->op!=IR_TICK||l->depth[j]<0) continue;
        int first=j;
        while(j+1<f->count&&!target[j+1]&&f->code[j+1].op==IR_TICK
              &&f->code[j+1].source==i->source&&f->code[j+1].line==i->line
              &&j-first<2047) ++j;
        l->ticks[first]=j-first+1;
    }
}
static void rv_inst(RvEmit *e,CoreFunction *f,int pc) {
    RvLayout *l=e->layout;
    int h=l->depth[pc],top=h-1;
    if(h<0) return;
    CoreInst *i=f->code+pc; Type t=i->type;
    location(i->source); current_line=i->line;
    /* The only representable text is the E_RANGE error in a result.
       Reading or constructing arbitrary strings remains unsupported. */
    if(e->rx&&t) (void)rx_type(t);
    else if(t&&!(t==TY_TEXT&&i->op==IR_STORE)) (void)rv_type(t);
    int flag=l->shadow+e->operands;
    switch(i->op) {
        case IR_TICK:
            if(l->ticks[pc]) { rv_addi(e,BUDGET,BUDGET,-l->ticks[pc]); rv_guard(e,5,BUDGET,0,RV_LIMIT); }
            break;
        case IR_CONST: {
            if(e->rx&&numeric(t)) {
                if(l->constants[pc]) { rv_li(e,T0,l->constants[pc]); rv_set(e,h,T0); }
                else rx_constant(e,i->literal->number,h);
                break;
            }
            uint64_t bits;
            if(t==TY_INTEGER) {
                Number n=i->literal->number;
                if(!n.word||n.d!=1||(n.n>(uint64_t)INT64_MAX+(n.sign<0)&&!rv_min_pair(f,pc)&&!rv_u64_literal(f,pc)))
                    om_fail("E_RV_RANGE","이 정수는 첫 기계어 대상의 부호 있는 64비트 범위를 넘습니다.");
                bits=n.sign<0?0-n.n:n.n;
            } else bits=bit_width(t)?i->literal->number.n:(unsigned)i->literal->boolean;
            if(!e->rx&&h<4) rv_li(e,VREG+h,bits);
            else { rv_li(e,T0,bits); rv_set(e,h,T0); }
            break;
        }
        case IR_LOAD:
            if(rv_checked(t)) { rv_ld(e,T0,l->shadow+1+i->a); rv_sd(e,T0,flag+h); }
            if(!e->rx&&h<4) rv_ld(e,VREG+h,1+i->a);
            else { rv_ld(e,T0,1+i->a); rv_set(e,h,T0); }
            break;
        case IR_STORE:
            if(rv_checked(t)) { rv_ld(e,T0,flag+top); rv_sd(e,T0,l->shadow+1+i->a); }
            rv_get(e,T0,top); rv_sd(e,T0,1+i->a);
            if(e->rx) rv_set(e,top,0);
            break;
        case IR_DROP: if(e->rx) rv_set(e,top,0); break;
        case IR_MAKE_LIST: {
            if(types[t].family!=F_ARRAY) om_fail("E_RV_TYPE","지원하지 않는 모음입니다.");
            int part=packed_width(types[t].first),base=h-i->a;
            rv_addi(e,T2,0,0);
            for(int k=0;k<i->a;++k) {
                rv_get(e,T0,base+k);
                if(part<64) {
                    rv_i(e,0x13,T0,1,T0,64-part);
                    rv_i(e,0x13,T0,5,T0,64-part);
                }
                if(k) rv_i(e,0x13,T0,1,T0,k*part);
                rv_r(e,6,0,T2,T2,T0);
            }
            rv_set(e,base,T2); break;
        }
        case IR_ARRAY_OP: {
            if(i->b==ARR_LENGTH) {
                rv_li(e,T0,types[i->a].array_length);
            } else if(i->b==ARR_GET) {
                int part=packed_width(t);
                rv_get(e,T0,top);
                if(i->c) rv_i(e,0x13,T0,5,T0,i->c*part);
                if(part<64) {
                    rv_i(e,0x13,T0,1,T0,64-part);
                    rv_i(e,0x13,T0,5,T0,64-part+(fixed(t)&&fixed_bits[t]<0?0x400:0));
                }
            } else om_fail("E_RV_OP","이 배열 연산에는 일반 실행기를 사용하세요.");
            rv_set(e,top,T0); break;
        }
        case IR_UNARY:
            if(e->rx&&numeric(i->a)) {
                if(equal(i->primitive,"-")) {
                    int whole=rx_integer_site(e,i->a==TY_INTEGER);
                    rx_operand(e,top,20,24,whole); rv_set(e,top,0);
                    rx_invoke(e,whole?RX_intNeg:RX_negate); rv_set(e,top,A0);
                } else if(!equal(i->primitive,"+")) om_fail("E_RV_OP","지원되지 않는 단항 계산입니다.");
                break;
            }
            if(i->b==EX_FIXED&&bit_arity(i->primitive)) { rv_bitop(e,i,top,0); break; }
            if(i->b==EX_FIXED||fixed(i->a)) { rv_narrow(e,i,top,0); break; }
            if(rv_min_pair(f,pc-1)) break;
            rv_get(e,T0,top);
            if(equal(i->primitive,"-")) {
                rv_r(e,0,32,T1,0,T0);
                rv_if(e,0,T0,0,16); rv_guard(e,1,T1,T0,RV_RANGE);
                rv_set(e,top,T1);
            } else if(equal(i->primitive,"not")) {
                if(t==TY_LOGIC) { rv_addi(e,T1,0,2); rv_if(e,0,T0,T1,8); }
                rv_i(e,0x13,T0,4,T0,1); rv_set(e,top,T0);
            } else if(!equal(i->primitive,"+")) om_fail("E_RV_OP","지원되지 않는 단항 계산입니다.");
            break;
        case IR_BINARY:
            if(e->rx&&numeric(i->a)&&numeric(i->b)) { rx_binary(e,i,top-1); break; }
            if(i->c==EX_FIXED&&bit_arity(i->primitive)) { rv_bitop(e,i,top-1,1); break; }
            if(rv_checked(i->a)) om_fail("E_RV_OP","결과를 먼저 대조해 숫자를 꺼내세요.");
            if(i->c==EX_FIXED||(fixed(i->a)&&fixed_math(i->primitive))) {
                rv_narrow(e,i,top-1,1); break;
            }
            rv_get(e,T0,top-1); rv_get(e,T1,top);
            rv_binary(e,i); rv_set(e,top-1,T2); break;
        case IR_SHORT:
            rv_get(e,T0,top); rv_addi(e,T1,0,i->a);
            rv_if(e,1,T0,T1,8); rv_goto(e,i->b); break;
        case IR_CALL: {
            int remaining=h-i->b;
            for(int k=0;!e->rx&&k<remaining&&k<4;++k) rv_sd(e,VREG+k,e->operands+k);
            for(int k=0;k<i->b;++k) {
                int slot=i->arg_slots[k];
                if(rv_checked(core_functions[i->a].locals[slot])) rv_ld(e,20+slot,flag+remaining+k);
                rv_get(e,A0+slot,remaining+k);
                if(e->rx) rv_set(e,remaining+k,0);
            }
            rv_guard(e,1,DEPTH,0,RV_LIMIT);
            rv_j(e,RA,e->functions[i->a].start);
            for(int k=0;!e->rx&&k<remaining&&k<4;++k) rv_ld(e,VREG+k,e->operands+k);
            rv_set(e,remaining,A0);
            if(rv_checked(t)) rv_sd(e,12,flag+remaining);
            break;
        }
        case IR_RETURN:
            rv_get(e,A0,top);
            if(rv_checked(t)) rv_ld(e,12,flag+top);
            rv_epilogue(e); break;
        case IR_VARIANT:
            if(!rv_checked(t)||i->a!=V_OK) om_fail("E_RV_TYPE","직접 쓴 실패 값은 아직 기계어에서 지원하지 않습니다.");
            rv_sd(e,0,flag+h); rv_set(e,h,0); break;
        case IR_PAYLOAD:
            rv_get(e,T0,top); rv_set(e,top-1,T0); break;
        case IR_TAG_BRANCH:
            rv_ld(e,12,flag+top); rv_if(e,1,12,0,8); rv_goto(e,i->a);
            rv_goto(e,i->b); break;
        case IR_PROPAGATE:
            rv_ld(e,12,flag+top); rv_if(e,0,12,0,20);
            rv_epilogue(e); break;
        case IR_JUMP: rv_goto(e,i->a); break;
        case IR_BRANCH:
            rv_get(e,T0,top); rv_if(e,1,T0,0,8); rv_goto(e,i->a);
            if(t==TY_LOGIC) { rv_addi(e,T1,0,2); rv_if(e,1,T0,T1,8); rv_goto(e,i->c); }
            rv_goto(e,i->b); break;
        case IR_ITER_INIT:
            if(t!=TY_INTEGER) om_fail("E_RV_OP","모음 반복에는 일반 실행기를 사용하세요.");
            rv_get(e,T0,top);
            if(e->rx) { rx_count(e); rv_set(e,top,0); }
            else rv_guard(e,5,T0,0,RV_DOMAIN);
            rv_sd(e,T0,1+f->slots+i->a); break;
        case IR_ITER_NEXT:
            rv_ld(e,T0,1+f->slots+i->a);
            rv_if(e,1,T0,0,8); rv_goto(e,i->c);
            rv_addi(e,T0,T0,-1); rv_sd(e,T0,1+f->slots+i->a); break;
        case IR_END: rv_stop(e,RV_BAD); break;
        default: om_fail("E_RV_OP","아직 기계어로 옮길 수 없는 명령입니다: %s",core_names[i->op]);
    }
}
static void rv_pass(RvEmit *e,int entry) {
    e->pc=0;
    rv_li(e,SP,RV_RAM+RV_RAM_SIZE); rv_li(e,BUDGET,1000000-steps); rv_li(e,DEPTH,MAX_DEPTH);
    if(e->rx) rx_start(e);
    rv_j(e,RA,e->functions[entry].start);
    Type result=core_functions[entry].result;
    rv_stop(e,e->rx?rx_type(result):rv_type(result));
    for(int k=0;k<function_count;++k) {
        CoreFunction *f=core_functions+k;
        if(!f->source) continue;
        RvLayout *l=e->layout=e->functions+k;
        l->start=e->pc; e->operands=1+f->slots+f->iterators;
        rv_addi(e,DEPTH,DEPTH,-1);
        if(e->rx) rx_frame(e,l->frame);
        else rv_addi(e,SP,SP,-l->frame);
        rv_sd(e,RA,0);
        for(int j=0;j<f->params;++j) {
            rv_sd(e,A0+j,1+j);
            if(rv_checked(f->locals[j])) rv_sd(e,20+j,l->shadow+1+j);
        }
        for(int pc=0;pc<f->count;++pc) {
            l->offset[pc]=e->pc; rv_inst(e,f,pc);
        }
        l->offset[f->count]=e->pc;
    }
    if(e->rx) rx_runtime(e);
}
static int rv_elf_name(const char *path) {
    const char *ext=strrchr(path,'.');
    if(ext&&!_stricmp(ext,".elf")) return 1;
    if(ext&&!_stricmp(ext,".bin")) return 0;
    om_fail("E_RV_FILE","기계어 파일 이름은 .elf 또는 .bin으로 끝나야 합니다.");
}
static void rv_map(RvEmit *e) {
    printf("{\"profile\":\"OM-RV1\",\"base\":%u,\"bytes\":%d,\"sha256\":",RV_ROM,e->pc);
    print_core_string(revision_hash((const char *)e->code,(size_t)e->pc));
    if(e->rx) printf(",\"numeric\":\"exact\",\"arithmeticStart\":%u",RV_ROM+e->rx[RX_copy]);
    if(e->link&&e->link->optimize) printf(",\"arithmeticBytes\":%d,\"integerSites\":%d",
                                         e->pc-e->rx[RX_copy],e->link->integer_sites);
    else if(e->link) printf(",\"arithmeticBytes\":%d,\"omittedBytes\":%d",
                       e->pc-e->rx[RX_copy],e->link->full-(e->pc-e->rx[RX_copy]));
    fputs(",\"functions\":[",stdout);
    int printed=0;
    for(int k=0;k<function_count;++k) {
        CoreFunction *f=core_functions+k;
        if(!f->source) continue;
        RvLayout *l=e->functions+k;
        if(printed++) putchar(',');
        fputs("{\"name\":",stdout); print_core_string(f->source->name);
        if(f->source->module) { fputs(",\"module\":",stdout); print_core_string(f->source->module); }
        printf(",\"start\":%u,\"end\":%u,\"frame\":%d,",RV_ROM+l->start,RV_ROM+l->offset[f->count],l->frame);
        print_origin(f->source,f->source->line);
        fputs(",\"sites\":[",stdout);
        const CoreInst *prev=NULL;
        for(int pc=0;pc<f->count;++pc) {
            const CoreInst *i=f->code+pc;
            if(l->offset[pc]==l->offset[pc+1]||(prev&&prev->source==i->source&&prev->line==i->line)) continue;
            if(prev) putchar(',');
            printf("{\"pc\":%u,",RV_ROM+l->offset[pc]); print_origin(i->source,i->line); putchar('}');
            prev=i;
        }
        fputs("]}",stdout);
    }
    puts("]}");
}
static RvEmit rv_emit_entry(int entry,unsigned prefix,int exact) {
    compile_core(entry);
    if(types[core_functions[entry].result].family==F_ARRAY)
        om_fail("E_RV_TYPE","이 보드의 종료값으로 반환할 배열 칸을 선택하세요.");
    RvEmit e={.functions=om_alloc((size_t)function_count*sizeof(RvLayout))};
    if(exact) e.rx=om_alloc(RX_LABELS*sizeof(int));
    if(exact>=2) { e.link=om_alloc(sizeof(RxLink)); e.link->optimize=exact==3; }
    for(int k=0;k<function_count;++k) {
        CoreFunction *f=core_functions+k;
        if(!f->source) continue;
        RvLayout *l=e.functions+k;
        location(f->source);
        if(exact) {
            (void)rx_type(f->result);
            for(int j=0;j<f->params;++j) (void)rx_type(f->locals[j]);
        } else {
            (void)rv_type(f->result);
            for(int j=0;j<f->params;++j) (void)rv_type(f->locals[j]);
        }
        int cells=1+f->slots+f->iterators+f->stack_size;
        for(int pc=0;pc<f->count;pc++) if(rv_checked(f->code[pc].type)) l->shadow=cells;
        for(int j=0;j<f->params;j++) if(rv_checked(f->locals[j])) l->shadow=cells;
        l->frame=(8*(cells+l->shadow)+15)&~15;
        if(l->frame>2032||f->params>8) om_fail("E_RV_LIMIT","함수당 입력 8개 또는 호출 공간 2032바이트 한도를 넘습니다.");
        l->depth=om_alloc((size_t)f->count*sizeof(int));
        l->offset=om_alloc(((size_t)f->count+1)*sizeof(int));
        verify_depths(f,l->depth);
        rv_ticks(f,l);
    }
    if(exact) rx_pool(&e);
    rv_pass(&e,entry);
    unsigned size=(unsigned)e.pc;
    unsigned char *file=om_alloc(prefix+size);
    if(prefix) rv_header(file,size);
    e.code=file+prefix;
    rv_pass(&e,entry); core_require((unsigned)e.pc==size);
    return e;
}
static RvEmit rv_make(const char *path,const char *name,unsigned prefix,int exact) {
    int packed=0; (void)load_checked(path,&packed);
    return rv_emit_entry(find_entry(name),prefix,exact);
}
static int rv_compile(const char *path,const char *out,const char *name,int exact) {
    unsigned prefix=out&&rv_elf_name(out)?RV_ELF:0;
    RvEmit e=rv_make(path,name,prefix,exact);
    if(!out) rv_map(&e);
    else {
        publish_bytes(out,(const char *)(e.code-prefix),prefix+(unsigned)e.pc,0,0);
        puts("RV64 기계어를 저장했습니다.");
    }
    return 0;
}
