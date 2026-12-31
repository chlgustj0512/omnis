/* OM-RV1, a closed program on a small RV64IM verification board.
   First lay out all reachable functions. Then resolve every jump relative
   to the instruction's address. No host assembler or linker is involved. */

/* The same address library that address_vm.c loads selects the matching
   emitter. The core has no state paths. The next revision stores strings
   in RAM. Later bootstrap hosts can also load a read-only data segment. */
#ifndef OMNIS_ADDRESS_CORE_ONLY
#define OMNIS_RV_STATES 1
#ifndef OMNIS_ADDRESS_STATES_ONLY
#define OMNIS_RV_ROM 1
#endif
#endif
#define RV_ROM 0x10000u
#define RV_MAX_CODE 0x100000u
#define RV_RAM 0x200000u
#define RV_RAM_SIZE 0x20000u
#define RV_ELF 4096u
#define RV_BREAK 0x00100073u
enum { RV_INT,RV_BOOL,RV_TRUTH,RV_RANGE,RV_DOMAIN,RV_LIMIT,RV_BAD,RV_UINT,RV_RESULT,RV_URESULT,
       RV_ZERO_DIVIDE=10,RV_EXACT=11,RV_POWER_DOMAIN=12 };
enum { RA=1,SP=2,T0=5,T1=6,T2=7,A0=10,A1=11,BUDGET=18,DEPTH=19,VREG=28 };
typedef struct { int start,frame,shadow,*offset,*depth,*ticks,*constants; int entry[37]; } RvLayout;
typedef struct { int sign; unsigned num,den; } RxSmall;
typedef struct RxLink RxLink;
typedef struct {
    VerifiedProgram program;
    RvLayout *functions,*layout;
#ifdef OMNIS_RV_STATES
    struct StatePlan *states;
#endif
#ifdef OMNIS_RV_ROM
    CoreInst *range_site;
    unsigned char *file,*data;
    unsigned file_size,data_size;
#endif
    int pc,operands,measured;
    struct RvFixups *fixups;
    struct RvHelpers *helpers;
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
#ifdef OMNIS_RV_ROM
#define rv_inspect_image rv_inspect_legacy
#include "targets/elf/header.inc"
#undef rv_inspect_image
#include "rom_image.inc"
#else
#include "targets/elf/header.inc"
#endif

static void rv_word(RvEmit *e,uint32_t w) {
    if(e->omit) return;
    if((unsigned)e->pc>=RV_MAX_CODE) om_fail("E_RV_LIMIT","기계어가 1 MiB를 넘습니다.");
    if(e->code) rv_put(e->code+e->pc,w,4);
    e->pc+=4;
}
#include "fields.inc"
#include "relocation.inc"
static void rv_i(RvEmit *e,unsigned opcode,int rd,int fn,int rs,int imm) {
    core_require(imm>=-2048&&imm<=2047);
    rv_fields(e,FORM_I,(int)opcode,rd,fn,rs,0,imm);
}
static void rv_addi(RvEmit *e,int d,int s,int n) { rv_i(e,0x13,d,0,s,n); }
#include "targets/constants/constants.inc"
static void rv_r(RvEmit *e,int fn,int ext,int d,int a,int b) {
    rv_fields(e,FORM_R,0,d,fn,a,b,ext);
}
static void rv_sd(RvEmit *e,int reg,int slot) {
    unsigned u=(unsigned)slot*8;
    core_require(u<2048);
    rv_fields(e,FORM_S,0,0,3,SP,reg,(int)u);
}
static void rv_ld(RvEmit *e,int reg,int slot) { rv_i(e,3,reg,3,SP,slot*8); }
static void rv_stop(RvEmit *e,int reason) { rv_addi(e,A1,0,reason); rv_fields(e,FORM_I,115,0,0,0,0,1); }
static void rv_guard(RvEmit *e,enum RvTest fn,int a,int b,int reason) {
    RV_OVER(fn,a,b,rv_stop(e,reason));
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
#ifdef OMNIS_RV_STATES
#include "states.inc"
#endif
static int rv_type(Type t) {
#ifdef OMNIS_RV_STATES
    if(t==TY_TEXT) return ST_TEXT;
    if(rv_checked(t)&&!state_legacy(t)) {
        int count=0;
        state_type(t,0,&count);
        return RV_BAD; /* emitted by state_stop */
    }
#endif
    if(types[t].family==F_ARRAY&&packed_width(t)) return RV_UINT;
    if(bit_width(t)) return 63+bit_width(t);
    if(rv_checked(t)&&bit_width(types[t].first)) return 127+bit_width(types[t].first);
    if(fixed(t)) return fixed_unsigned(t)?RV_UINT:RV_INT;
    if(rv_checked(t)) return fixed_unsigned(types[t].first)?RV_URESULT:RV_RESULT;
    if(t==TY_INTEGER) return RV_INT;
    if(t==TY_BOOLEAN) return RV_BOOL;
    if(t==TY_LOGIC) return RV_TRUTH;
    om_fail("E_RV_TYPE","이 자료형은 기계어 대상에서 아직 지원하지 않습니다. 일반 실행기를 사용하세요.");
}
#include "targets/arithmetic/arithmetic.inc"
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
#include "targets/frames/frames.inc"

static void rv_inst(RvEmit *e,CoreFunction *f,int pc) {
    RvLayout *l=e->layout;
    int h=l->depth[pc],top=h-1;
    if(h<0) return;
    CoreInst *i=f->code+pc; Type t=i->type;
    instruction_location(i);
    /* Only immutable, interned string constants enter the state extension. */
    if(e->rx&&t) (void)rx_type(t);
    else if(t&&!(t==TY_TEXT&&i->op==IR_STORE)) (void)rv_type(t);
    int flag=l->shadow+e->operands;
    switch(i->op) {
        case IR_TICK:
            if(l->ticks[pc]) { rv_addi(e,BUDGET,BUDGET,-l->ticks[pc]); rv_guard(e,RV_AT_LEAST,BUDGET,0,RV_LIMIT); }
            break;
        case IR_CONST: {
            if(e->rx&&numeric(t)) {
                if(l->constants[pc]) { rv_li(e,T0,l->constants[pc]); rv_set(e,h,T0); }
                else rx_constant(e,i->literal->number,h);
                break;
            }
            uint64_t bits;
#ifdef OMNIS_RV_STATES
            if(t==TY_TEXT) bits=(unsigned)state_string(e->states,i->literal->text,0);
            else
#endif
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
                rv_conversion(e,CV_FIELD,part,0);
                if(k) rv_i(e,0x13,T0,1,T0,k*part);
                rv_r(e,6,0,T2,T2,T0);
            }
            rv_set(e,base,T2); break;
        }
        case IR_ARRAY_OP: {
#ifdef OMNIS_RV_STATES
            if(i->b==ARR_AT) {
                state_array(e,i,top-1);
                break;
            }
#endif
            if(i->b==ARR_LENGTH) {
                rv_li(e,T0,types[i->a].array_length);
            } else if(i->b==ARR_GET) {
                int part=packed_width(t);
                rv_get(e,T0,top);
                if(i->c) rv_i(e,0x13,T0,5,T0,i->c*part);
                rv_conversion(e,CV_FIELD,part,fixed_signed(t));
            } else om_fail("E_RV_OP","이 배열 연산에는 일반 실행기를 사용하세요.");
            rv_set(e,top,T0); break;
        }
        case IR_UNARY:
#ifdef OMNIS_RV_ROM
            if(i->b==EX_TEXT_LENGTH){rom_text_length(e,top); break;}
#endif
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
                RV_OVER(RV_SAME,T0,0,rv_guard(e,RV_DIFFERENT,T1,T0,RV_RANGE));
                rv_set(e,top,T1);
            } else if(equal(i->primitive,"not")) {
                RvLocal unknown={0};
                if(t==TY_LOGIC) { rv_addi(e,T1,0,2); unknown=rv_when(e,RV_SAME,T0,T1); }
                rv_i(e,0x13,T0,4,T0,1);
                if(t==TY_LOGIC) rv_here(e,&unknown);
                rv_set(e,top,T0);
            } else if(!equal(i->primitive,"+")) om_fail("E_RV_OP","지원되지 않는 단항 계산입니다.");
            break;
        case IR_BINARY:
#ifdef OMNIS_RV_ROM
            if(i->c==EX_TEXT_AT){rom_text_at(e,top-1); break;}
#endif
#ifdef OMNIS_RV_STATES
            if((i->a==TY_TEXT||i->b==TY_TEXT) &&
               !(i->a==TY_TEXT&&i->b==TY_TEXT&&(equal(i->primitive,"=")||equal(i->primitive,"!="))))
                om_fail("E_RV_OP","보드 글자는 같음과 다름만 비교할 수 있습니다.");
#endif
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
            RV_OVER(RV_DIFFERENT,T0,T1,rv_goto(e,i->b)); break;
        case IR_CALL: rv_call_rule(e,i,h); break;
        case IR_RETURN:
            rv_abi_require(l->entry[4]==12*rv_checked(t));
            rv_get(e,l->entry[3],top);
            if(l->entry[4]) rv_ld(e,l->entry[4],flag+top);
            rv_epilogue(e); break;
#ifdef OMNIS_RV_STATES
        case IR_VARIANT:
            core_require(rv_checked(t));
            state_flag(e,flag+h,variants[i->a].side);
            rv_set(e,h,0); break;
        case IR_PAYLOAD:
            state_wrap(e,flag,top-1,t); break;
        case IR_TAG_BRANCH:
            state_open(e,flag,top,t);
            RV_OVER(RV_DIFFERENT,12,0,rv_goto(e,i->a));
            rv_goto(e,i->b); break;
        case IR_PROPAGATE:
            state_propagate(e,flag,top,t); break;
#else
        case IR_VARIANT:
            if(!rv_checked(t)||i->a!=V_OK) om_fail("E_RV_TYPE","직접 쓴 실패 값은 아직 기계어에서 지원하지 않습니다.");
            rv_sd(e,0,flag+h); rv_set(e,h,0); break;
        case IR_PAYLOAD:
            rv_get(e,T0,top); rv_set(e,top-1,T0); break;
        case IR_TAG_BRANCH:
            rv_ld(e,12,flag+top); RV_OVER(RV_DIFFERENT,12,0,rv_goto(e,i->a));
            rv_goto(e,i->b); break;
        case IR_PROPAGATE:
            rv_ld(e,12,flag+top); RV_OVER(RV_SAME,12,0,rv_epilogue(e)); break;
#endif
        case IR_JUMP: rv_goto(e,i->a); break;
        case IR_BRANCH:
            rv_get(e,T0,top); RV_OVER(RV_DIFFERENT,T0,0,rv_goto(e,i->a));
            if(t==TY_LOGIC) { rv_addi(e,T1,0,2); RV_OVER(RV_DIFFERENT,T0,T1,rv_goto(e,i->c)); }
            rv_goto(e,i->b); break;
        case IR_ITER_INIT:
            if(t!=TY_INTEGER) om_fail("E_RV_OP","모음 반복에는 일반 실행기를 사용하세요.");
            rv_get(e,T0,top);
            if(e->rx) { rx_count(e); rv_set(e,top,0); }
            else rv_guard(e,RV_AT_LEAST,T0,0,RV_DOMAIN);
            rv_sd(e,T0,1+f->slots+i->a); break;
        case IR_ITER_NEXT:
            rv_ld(e,T0,1+f->slots+i->a);
            RV_OVER(RV_DIFFERENT,T0,0,rv_goto(e,i->c));
            rv_addi(e,T0,T0,-1); rv_sd(e,T0,1+f->slots+i->a); break;
        case IR_END: rv_stop(e,RV_BAD); break;
        default: om_fail("E_RV_OP","아직 기계어로 옮길 수 없는 명령입니다: %s",core_names[i->op]);
    }
#ifdef OMNIS_RV_STATES
    state_range(e,i,h);
#endif
}
static void rv_pass(RvEmit *e,int entry) {
    e->pc=0;
    /* ROM seals the entry before the prologue. RAM needs the stack first. */
#ifdef OMNIS_RV_ROM
    state_init(e);
#endif
    rv_li(e,SP,RV_RAM+RV_RAM_SIZE); rv_li(e,BUDGET,1000000-steps); rv_li(e,DEPTH,MAX_DEPTH);
    if(e->rx) rx_start(e);
#if defined(OMNIS_RV_STATES) && !defined(OMNIS_RV_ROM)
    state_init(e);
#endif
    rv_j(e,RA,e->functions[entry].start);
    Type result=e->program.code[entry].result;
#ifdef OMNIS_RV_STATES
    state_stop(e,result);
#else
    rv_stop(e,e->rx?rx_type(result):rv_type(result));
#endif
    for(int k=0;k<e->program.functions;++k) {
        CoreFunction *f=e->program.code+k;
        if(!f->source) continue;
        RvLayout *l=e->layout=e->functions+k;
        rv_boundary(e,&l->start); e->operands=l->entry[0];
        rv_addi(e,DEPTH,DEPTH,-1);
        if(e->rx) rx_frame(e,l->frame);
        else rv_addi(e,SP,SP,-l->frame);
        rv_sd(e,RA,0);
        rv_frame_inputs(e,f->params);
        for(int pc=0;pc<f->count;++pc) {
            rv_boundary(e,l->offset+pc); rv_inst(e,f,pc);
        }
        rv_boundary(e,l->offset+f->count);
    }
    if(e->rx) rx_runtime(e);
}
static int rv_elf_name(const char *path) {
    const char *ext=strrchr(path,'.');
    if(ext&&!_stricmp(ext,".elf")) return 1;
    if(ext&&!_stricmp(ext,".bin")) return 0;
    om_fail("E_RV_FILE","기계어 파일 이름은 .elf 또는 .bin으로 끝나야 합니다.");
}
#include "targets/profile/origins.inc"

static void rv_map(RvEmit *e) {
    RvTrace trace=rv_trace_plan(e);
    int at=0;
    printf("{\"profile\":\"OM-RV1\",\"base\":%u,\"bytes\":%d,\"sha256\":",RV_ROM,e->pc);
    print_core_string(revision_hash((const char *)e->code,(size_t)e->pc));
#ifdef OMNIS_RV_ROM
    rom_map(e);
#endif
    if(e->rx) printf(",\"numeric\":\"exact\",\"arithmeticStart\":%u",RV_ROM+e->rx[RX_copy]);
    if(e->link&&e->link->optimize) printf(",\"arithmeticBytes\":%d,\"integerSites\":%d",
                                         e->pc-e->rx[RX_copy],e->link->integer_sites);
    else if(e->link) printf(",\"arithmeticBytes\":%d,\"omittedBytes\":%d",
                       e->pc-e->rx[RX_copy],e->link->full-(e->pc-e->rx[RX_copy]));
    fputs(",\"functions\":[",stdout);
    int printed=0;
    for(int k=0;k<e->program.functions;++k) {
        CoreFunction *f=e->program.code+k;
        if(!f->source) continue;
        RvLayout *l=e->functions+k;
        if(printed++) putchar(',');
        fputs("{\"name\":",stdout); print_core_string(f->source->name);
        if(f->source->module) { fputs(",\"module\":",stdout); print_core_string(f->source->module); }
        printf(",\"start\":%u,\"end\":%u,\"frame\":%d,",RV_ROM+l->start,RV_ROM+l->offset[f->count],l->frame);
        print_origin_for(f->source,f->source->line,trace.multiple);
        fputs(",\"sites\":[",stdout);
        int comma=0;
        while(at<trace.length && trace.rows[at].first<l->offset[f->count]) {
            const RvRange *row=trace.rows+at++;
            if(!row->instruction) continue;
            rv_origin_require(row->fn==k);
            if(comma++) putchar(',');
            printf("{\"pc\":%u,",RV_ROM+row->first);
            print_origin_for(row->instruction->source,row->instruction->line,trace.multiple);
            putchar('}');
        }
        fputs("]}",stdout);
    }
    puts("]}");
}
static RvEmit rv_emit_entry(int entry,unsigned prefix,int exact) {
    compile_core(entry);
    if(types[core_functions[entry].result].family==F_ARRAY)
        om_fail("E_RV_TYPE","이 보드의 종료값으로 반환할 배열 칸을 선택하세요.");
    RvEmit e={.program={.code=core_functions,.functions=function_count},
              .functions=om_alloc((size_t)function_count*sizeof(RvLayout))};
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
        rv_frame_rule(f,l);
        l->depth=om_alloc((size_t)f->count*sizeof(int));
        l->offset=om_alloc(((size_t)f->count+1)*sizeof(int));
        verify_depths(f,l->depth);
        rv_ticks(f,l);
#ifdef OMNIS_RV_STATES
        state_collect(&e,f,l);
#endif
    }
    if(exact) rx_pool(&e);
#ifdef OMNIS_RV_ROM
    else rom_plan(&e);
#endif
    rv_pass(&e,entry);
    unsigned size=(unsigned)e.pc;
#ifdef OMNIS_RV_ROM
    rom_file(&e,prefix,size);
#else
    unsigned char *file=om_alloc(prefix+size);
    if(prefix) rv_header(file,size);
#endif
    rv_positions(&e);
    RvFixups fixups={.total=(int)size};
    e.fixups=&fixups;
#ifndef OMNIS_RV_ROM
    e.code=file+prefix;
#endif
    rv_pass(&e,entry); core_require((unsigned)e.pc==size);
    rv_branch_check(!fixups.pending);
    rv_resolve(&e);
    e.fixups=NULL;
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
#ifdef OMNIS_RV_ROM
        publish_bytes(out,(const char *)e.file,e.file_size,0,0);
#else
        publish_bytes(out,(const char *)(e.code-prefix),prefix+(unsigned)e.pc,0,0);
#endif
        puts("RV64 기계어를 저장했습니다.");
    }
    return 0;
}
