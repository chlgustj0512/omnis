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
typedef struct { int start,frame,shadow,*offset,*depth,*ticks,*constants; int *entry; unsigned char *spawn,*positions; } RvLayout;
typedef struct { int sign; unsigned num,den; } RxSmall;
typedef struct RxLink RxLink;
#include "targets/virt/options.inc"
/* Borrowed only for the two emission passes. Each rule owns the shape of
   its table. No cross-command cache or reference into a loaded program. */
typedef struct {
    struct RvConstants *constants;
    struct RvArithmetic *arithmetic;
    struct RvWidths *widths;
    struct RvConversions *conversions;
    struct RvCalls *calls;
} RvRecipes;
typedef struct {
    /* No parser, declaration lookup or worker state survives preparation. */
    struct {
        CoreFunction *code;
        const TypeInfo *info;
        const int *slots;
        int declarations,functions,types,multiple,entry;
    } program;
    RvLayout *functions,*layout;
    struct TargetView *view;
    const unsigned char **jumps;
    VirtBoot *boot;
    RvRecipes *recipes;
    struct RvExplanation *explanation;
    struct StatePlan *states;
    CoreInst *range_site;
    unsigned char *file,*data;
    unsigned file_size,data_size;
    int pc,operands,measured,resume,omit,pool_count;
    struct RvFixups *fixups;
    struct RvHelpers *helpers;
    int *rx;
    RxLink *link;
    RxSmall *pool;
    unsigned char *code;
} RvEmit;
static void rv_put(unsigned char *p,uint64_t value,int size) {
    for(int j=0;j<size;++j) { p[j]=(unsigned char)value; value>>=8; }
}
#define rv_inspect_image rv_inspect_legacy
#include "targets/elf/header.inc"
#undef rv_inspect_image
#include "rom_image.inc"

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
static void rv_stop(RvEmit *e,int reason) { rv_addi(e,A1,0,reason); if(e->boot) rv_j(e,VT_LINK,e->boot->fault); else rv_fields(e,FORM_I,115,0,0,0,0,1); }
#include "target_guards.inc"
static void rv_guard(RvEmit *e,enum RvTest fn,int a,int b,int reason) {
    if(e->view&&e->code&&!e->omit&&(unsigned)reason<32)
        e->view->guards|=1u<<reason;
    RV_OVER(fn,a,b,rv_stop(e,reason));
    if(e->view && e->view->fault.expected && e->code && !e->omit &&
       e->view->fault.reason==reason && (unsigned)e->pc-4==e->view->fault.offset)
        e->view->fault.at_guard=reason;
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
#include "virt_fixed.inc"
#include "rv_bits.inc"
#include "rv_exact.inc"
#include "states.inc"
#include "targets/arithmetic/arithmetic.inc"
static int rv_min_pair(CoreFunction *f,int pc) {
    if(pc<0||pc+1>=f->count) return 0;
    CoreInst *a=f->code+pc,*b=a+1;
    if(a->op!=IR_CONST||a->type!=TY_INTEGER||b->op!=IR_UNARY||!equal(b->primitive,"-")) return 0;
    Number n=a->literal->number;
    return n.word&&n.sign>0&&n.n==(UINT64_C(1)<<63);
}
static unsigned char *rv_jump_targets(CoreFunction *f) {
    unsigned char *target=om_alloc((size_t)f->count);
    for(int j=0;j<f->count;++j) {
        int to[3],count=obc_destinations(f->code+j,to);
        for(int k=0;k<count;k++) target[to[k]]=1;
    }
    return target;
}
/* Serialized programs need not have come from the source checker. Prove
   each shortcut on the incoming edge, not just on the preceding bytes. */
static void rv_literal_proof(CoreFunction *f,int pc,const unsigned char *target,const TypeInfo *info) {
    CoreInst *i=f->code+pc;
    int convert=i->op==IR_UNARY&&equal(i->primitive,"of");
    int power=i->op==IR_BINARY&&i->type==TY_INTEGER&&equal(i->primitive,"^");
    if(!convert&&!power&&!rv_min_pair(f,pc-1)) return;
    int at=pc-1,neg=0;
    if(at>=0&&convert&&f->code[at].op==IR_UNARY) {
        const char *sign=f->code[at].primitive;
        neg=equal(sign,"-");
        if(neg||equal(sign,"+")) --at;
    }
    if(at>=0&&!target[pc]&&!target[at+1]&&f->code[at].op==IR_CONST&&f->code[at].type==TY_INTEGER) {
        Number n=f->code[at].literal->number;
        if(neg) n=num_neg(n);
        if(convert?fixed_literal_fits_in(info,n,i->type):!power||n.sign>=0) return;
    }
    instruction_location(i);
    om_fail("E_RV_PROOF","저장한 명령에서 상수의 범위와 유일한 입력 경로를 확인할 수 없습니다.");
}
/* Combine adjacent budget tests only when a jump cannot bypass the
   first test and the reported source location stays identical. */
static void rv_ticks(CoreFunction *f,RvLayout *l,const unsigned char **keep,const TypeInfo *obc_info) {
    l->ticks=om_alloc((size_t)f->count*sizeof(int));
    Allocation *base=allocations; size_t before=allocated;
    unsigned char *target=rv_jump_targets(f);
    for(int j=0;j<f->count;++j) {
        CoreInst *i=f->code+j;
        if(l->depth[j]<0) continue;
        if(obc_info) rv_literal_proof(f,j,target,obc_info);
        if(i->op!=IR_TICK) continue;
        int first=j;
        while(j+1<f->count&&!target[j+1]&&f->code[j+1].op==IR_TICK
              &&f->code[j+1].source==i->source&&f->code[j+1].line==i->line
              &&j-first<2047) ++j;
        l->ticks[first]=j-first+1;
    }
    if(keep) *keep=target;
    else release_since(base,before);
}
#include "virt_frames.inc"

#include "targets/virt/channel_ir.inc"
/* Options and observations use a separate tag word. A right branch
   terminates this chain: none has no payload, unconfirmed has an
   interned reason. Thus the lowest set bit across both tags is the
   first layer that can decide ordinary equality. */
static int rv_compare_observed(RvEmit *e,CoreInst *i,int flag,int base) {
    const TypeInfo *info=e->program.info;
    Type leaf=i->a;
    uint64_t observations=0;
    unsigned depth=0;
    while(info[leaf].family==F_OPTION || info[leaf].family==F_OBSERVATION) {
        if(depth>=64) return 0;
        if(info[leaf].family==F_OBSERVATION) observations|=UINT64_C(1)<<depth;
        ++depth;
        leaf=info[leaf].first;
    }
    if(!observations || !(leaf==TY_INTEGER||truth_type(leaf)||machine_scalar_in(info,leaf)||leaf==TY_TEXT)) return 0;
    int structural=i->c==EX_STRUCTURE_EQUAL;
    int same=structural||equal(i->primitive,"=");
    if(!same && !equal(i->primitive,"!=")) return 0;
    rv_ld(e,T0,flag+base);
    rv_ld(e,T1,flag+base+1);
    rv_r(e,4,0,A0,T0,T1); /* Different tags imply different structures. */
    rv_r(e,6,0,T2,T0,T1);
    if(structural) {
        /* Compare the payload only for identical paths with a value
           or a reason. A stale word behind none has no meaning. */
        rv_li(e,T0,~observations);
        rv_r(e,7,0,T0,T0,T2);
        rv_r(e,6,0,T0,T0,A0);
        RV_OVER(RV_DIFFERENT,T0,0,
            rv_get(e,T0,base);
            rv_get(e,T1,base+1);
            rv_r(e,4,0,A0,T0,T1));
        rv_i(e,19,A0,3,A0,1);
    } else {
        if(same) rv_i(e,19,A0,3,A0,1);
        else rv_r(e,3,0,A0,0,A0);
        rv_r(e,0,32,T0,0,T2);
        rv_r(e,7,0,T0,T0,T2); /* tags & -tags */
        rv_li(e,T1,observations);
        rv_r(e,7,0,T0,T0,T1);
        RV_OVER(RV_SAME,T0,0,rv_addi(e,A0,0,LOGIC_UNKNOWN));
        RV_OVER(RV_DIFFERENT,T2,0,
            rv_get(e,T0,base);
            rv_get(e,T1,base+1);
            rv_r(e,4,0,A0,T0,T1);
            if(same) rv_i(e,19,A0,3,A0,1);
            else rv_r(e,3,0,A0,0,A0);
            if(leaf==TY_LOGIC) {
                rv_r(e,6,0,T0,T0,T1);
                /* For 0/1/2, either operand is unknown iff bit 1 is
                   set. SRLI is shared with the small verification board. */
                rv_i(e,19,T0,5,T0,1);
                RV_OVER(RV_SAME,T0,0,rv_addi(e,A0,0,LOGIC_UNKNOWN));
            });
    }
    rv_set(e,base,A0);
    return 1;
}
/* T0 contains the packed suffix with the requested element at bit 0. */
static void rv_array_item(RvEmit *e,Type item,int width) {
    rv_conversion(e,CV_FIELD,width,fixed_signed_in(e->program.info,item));
}
static void rv_inst(RvEmit *e,CoreFunction *f,int pc) {
    const TypeInfo *info=e->program.info;
    RvLayout *l=e->layout;
    int h=l->depth[pc],top=h-1;
    if(h<0) return;
    CoreInst *i=f->code+pc; Type t=i->type;
    instruction_location(i);
    /* Only immutable, interned string constants enter the state extension. */
    /* Bare virt has no board text storage. Local reasons are interned
       symbols, valid for equality and matching, never guest addresses. */
    if(e->boot&&!vc_active(e) && text_read_instruction(i))
        om_fail("E_VIRT_TYPE","이 기기의 글자 기호는 전달하거나 같은지 비교할 수 있습니다. 길이와 위치 조회는 지원하지 않습니다.");
    if(vc_active(e)) { if(vc_instruction(e,i,h)) return; }
    else if(e->rx&&t) (void)rx_type(t);
    else if(t&&!(t==TY_TEXT&&i->op==IR_STORE)) (void)rv_type_in(info,t);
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
            if(t==TY_TEXT) bits=(unsigned)state_string(e->states,i->literal->text,0);
            else if(t==TY_INTEGER) {
                Number n=i->literal->number;
                if(!n.word||n.d!=1||(n.n>(uint64_t)INT64_MAX+(n.sign<0)&&!rv_min_pair(f,pc)&&!rv_u64_literal(info,f,pc)))
                    om_fail("E_RV_RANGE","이 정수는 첫 기계어 대상의 부호 있는 64비트 범위를 넘습니다.");
                bits=n.sign<0?0-n.n:n.n;
            } else bits=bit_width_in(info,t)?i->literal->number.n:(unsigned)i->literal->boolean;
            if(!e->rx&&h<4) rv_li(e,VREG+h,bits);
            else { rv_li(e,T0,bits); rv_set(e,h,T0); }
            break;
        }
        case IR_LOAD:
            if(rv_checked_in(info,t)) { rv_ld(e,T0,l->shadow+1+i->a); rv_sd(e,T0,flag+h); }
            if(!e->rx&&h<4) rv_ld(e,VREG+h,1+i->a);
            else { rv_ld(e,T0,1+i->a); rv_set(e,h,T0); }
            break;
        case IR_STORE:
            if(rv_checked_in(info,t)) { rv_ld(e,T0,flag+top); rv_sd(e,T0,l->shadow+1+i->a); }
            rv_get(e,T0,top); rv_sd(e,T0,1+i->a);
            if(e->rx) rv_set(e,top,0);
            break;
        case IR_DROP: if(e->rx) rv_set(e,top,0); break;
        case IR_MAKE_LIST: {
            if(info[t].family!=F_ARRAY) om_fail("E_RV_TYPE","지원하지 않는 모음입니다.");
            int part=packed_width_in(info,info[t].first),base=h-i->a;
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
            if(i->b==ARR_AT) {
                state_array(e,i,top-1);
                break;
            }
            if(i->b==ARR_LENGTH) {
                rv_li(e,T0,info[i->a].array_length);
            } else if(i->b==ARR_GET) {
                int part=packed_width_in(info,t);
                rv_get(e,T0,top);
                if(i->c) rv_i(e,0x13,T0,5,T0,i->c*part);
                rv_array_item(e,t,part);
            } else om_fail("E_RV_OP","이 배열 연산에는 일반 실행기를 사용하세요.");
            rv_set(e,top,T0); break;
        }
        case IR_UNARY:
            if(i->b==EX_TEXT_LENGTH){rom_text_length(e,top); break;}
            if(e->rx&&numeric(i->a)) {
                if(equal(i->primitive,"-")) {
                    int whole=rx_integer_site(e,i->a==TY_INTEGER);
                    rx_operand(e,top,20,24,whole); rv_set(e,top,0);
                    rx_invoke(e,whole?RX_intNeg:RX_negate); rv_set(e,top,A0);
                } else if(!equal(i->primitive,"+")) om_fail("E_RV_OP","지원되지 않는 단항 계산입니다.");
                break;
            }
            if(i->b==EX_FIXED&&bit_arity(i->primitive)) { rv_bitop(e,i,top,0); break; }
            if(i->b==EX_FIXED||fixed_in(info,i->a)) { rv_narrow(e,i,top,0); break; }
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
            if(i->c==EX_TEXT_AT){rom_text_at(e,top-1); break;}
            if((i->a==TY_TEXT||i->b==TY_TEXT) &&
               !(i->a==TY_TEXT&&i->b==TY_TEXT&&(equal(i->primitive,"=")||equal(i->primitive,"!="))))
                om_fail("E_RV_OP","보드 글자는 같음과 다름만 비교할 수 있습니다.");
            if(e->rx&&numeric(i->a)&&numeric(i->b)) { rx_binary(e,i,top-1); break; }
            if(i->c==EX_FIXED&&bit_arity(i->primitive)) { rv_bitop(e,i,top-1,1); break; }
            if(!e->rx && (info[i->a].family==F_OBSERVATION||info[i->a].family==F_OPTION)
               && rv_compare_observed(e,i,flag,top-1)) break;
            if(!e->rx && info[i->a].family==F_OPTION) {
                Type leaf=option_leaf(info,i->a);
                int levels=info[i->a].depth-info[leaf].depth;
                if(leaf==TY_INTEGER || channel_scalar_in(info,leaf)) {
                    /* Transient comparison layout only. Presence is distinct
                       from the entire value word, including the sign bit.
                       Three-valued logic also needs its unknown-bit mask. */
                    core_require(levels<=62);
                    uint64_t mask=UINT64_C(2)<<levels;
                    VrWord layout={.bits=levels+(leaf==TY_LOGIC?2:64),.options=levels,
                                   .leaf=leaf,.unknown=leaf==TY_LOGIC?&mask:NULL};
                    vr_compare(e,&layout,i,top-1);
                    break;
                }
            }
            if(rv_checked_in(info,i->a)) om_fail("E_RV_OP","결과를 먼저 대조해 숫자를 꺼내세요.");
            if(i->c==EX_FIXED||(fixed_in(info,i->a)&&fixed_math(i->primitive))) {
                rv_narrow(e,i,top-1,1); break;
            }
            rv_get(e,T0,top-1); rv_get(e,T1,top);
            rv_binary(e,i); rv_set(e,top-1,T2); break;
        case IR_SHORT:
            rv_get(e,T0,top); rv_addi(e,T1,0,i->a);
            RV_OVER(RV_DIFFERENT,T0,T1,rv_goto(e,i->b)); break;
        case IR_CALL: rv_call_rule(e,i,h); break;
        case IR_RETURN:
            rv_abi_require(l->entry[4]==12*rv_checked_in(info,t));
            rv_get(e,l->entry[3],top);
            if(l->entry[4]) rv_ld(e,l->entry[4],flag+top);
            rv_epilogue(e); break;
        case IR_VARIANT:
            core_require(rv_checked_in(info,t));
            state_flag(e,flag+h,variants[i->a].side);
            rv_set(e,h,0); break;
        case IR_MAKE_VARIANT: {
            /* Lowering chooses packed constructors for the whole program.
               A selected entry need not reach the task that requested them.
               Keep this path common to the board and both virt modes. */
            core_require(rv_checked_in(info,t));
            Type inner=payload_type_in(info,t,i->a);
            int side=variants[i->a].side;
            if(!inner) {
                state_flag(e,flag+h,side);
                rv_set(e,h,0);
                break;
            }
            core_require(h>0);
            if(rv_checked_in(info,inner)) {
                rv_ld(e,T0,flag+top);
                rv_i(e,19,T0,1,T0,1);
                if(side) rv_addi(e,T0,T0,1);
                rv_sd(e,T0,flag+top);
            } else state_flag(e,flag+top,side);
            break;
        }
        case IR_PAYLOAD:
            state_wrap(e,flag,top-1,t); break;
        case IR_TAG_BRANCH:
            state_open(e,flag,top,t);
            RV_OVER(RV_DIFFERENT,12,0,rv_goto(e,i->a));
            rv_goto(e,i->b); break;
        case IR_PROPAGATE:
            state_propagate(e,flag,top,t); break;
        case IR_JUMP: rv_goto(e,i->a); break;
        case IR_BRANCH:
            rv_get(e,T0,top); RV_OVER(RV_DIFFERENT,T0,0,rv_goto(e,i->a));
            if(t==TY_LOGIC) { rv_addi(e,T1,0,2); RV_OVER(RV_DIFFERENT,T0,T1,rv_goto(e,i->c)); }
            rv_goto(e,i->b); break;
        case IR_ITER_INIT: {
            int slot=1+f->slots+i->a;
            rv_get(e,T0,top);
            if(info[t].family==F_ARRAY) {
                rv_sd(e,T0,slot);
                rv_addi(e,T0,0,(int)info[t].array_length);
                slot=rv_position(e,f,i->a);
            } else if(t!=TY_INTEGER) om_fail("E_RV_OP","모음 반복에는 일반 실행기를 사용하세요.");
            else if(e->rx) { rx_count(e); rv_set(e,top,0); }
            else rv_guard(e,RV_AT_LEAST,T0,0,RV_DOMAIN);
            rv_sd(e,T0,slot); break;
        }
        case IR_ITER_NEXT: {
            int data=1+f->slots+i->a,array=info[t].family==F_ARRAY;
            int count=array?rv_position(e,f,i->a):data;
            rv_ld(e,T0,count);
            RV_OVER(RV_DIFFERENT,T0,0,rv_goto(e,i->c));
            rv_addi(e,T0,T0,-1); rv_sd(e,T0,count);
            if(array) {
                Type item=info[t].first;
                int part=packed_width_in(info,item);
                rv_ld(e,T0,data);
                /* Save the remaining bits before extending the low field.
                   A single element can occupy all 64 bits. */
                if(info[t].array_length>1) {
                    rv_i(e,0x13,T1,5,T0,part);
                    rv_sd(e,T1,data);
                }
                rv_array_item(e,item,part);
                rv_sd(e,T0,1+i->b);
            }
            break;
        }
        case IR_END: rv_stop(e,RV_BAD); break;
        default: om_fail("E_RV_OP","아직 기계어로 옮길 수 없는 명령입니다: %s",core_names[i->op]);
    }
    if(vc_active(e)) vc_range(e,i,h); else state_range(e,i,h);
}
/* A type refusal belongs to its declaration, including in linked packages. */
static Node *rv_output_node(CoreFunction *f) {
    return output_declaration(functions+(f-core_functions));
}
static Node *rv_input_node(CoreFunction *f,int slot) {
    return functions[f-core_functions].inputs[slot];
}
static void rv_declaration(Node *declaration,Type type) {
    location(declaration);
    if(target_view.active) target_view.subject=type;
}
static void rv_input_location(CoreFunction *f,int slot) {
    core_require(slot>=0 && slot<f->params);
    rv_declaration(rv_input_node(f,slot),f->locals[slot]);
}
static void rv_signature_type(RvEmit *e,Node *declaration,Type type) {
    rv_declaration(declaration,type);
    if(e->rx) (void)rx_type(type);
    else if(vc_active(e)) vc_type(e->boot->tasks->io,type);
    else (void)rv_type_in(e->program.info,type);
    target_view.subject=0;
}
#include "targets/virt/boot.inc"
static void rv_board_start(RvEmit *e,int entry) {
    e->pc=0;
    state_init(e);
    rv_li(e,SP,RV_RAM+RV_RAM_SIZE); rv_li(e,BUDGET,OM_STEP_LIMIT); rv_li(e,DEPTH,MAX_DEPTH);
    if(e->rx) rx_start(e);
    rv_j(e,RA,e->functions[entry].start);
    Type result=e->program.code[entry].result;
    state_stop(e,result);
}
static void rv_pass(RvEmit *e,int entry) {
    e->pc=0;
    if(e->boot) virt_start(e,entry);
    else rv_board_start(e,entry);
    for(int k=0;k<e->program.functions;++k) {
        CoreFunction *f=e->program.code+k;
        if(!f->source) continue;
        RvLayout *l=e->layout=e->functions+k;
        TargetScan scan={e->view,f,e->program.info,e->view?e->jumps[k]:NULL};
        rv_boundary(e,&l->start); e->operands=l->entry[0];
        rv_addi(e,DEPTH,DEPTH,-1);
        /* Extended calls already own their frame on entry. */
        if(f->params<=RV_REG_ARGS) rv_open_frame(e,l);
        rv_sd(e,RA,0);
        rv_frame_inputs(e,f->params);
        if(vc_active(e)) vr_inputs(e,f);
        for(int pc=0;pc<f->count;++pc) {
            rv_boundary(e,l->offset+pc);
            int observe=e->view&&e->code&&l->depth[pc]>=0;
            if(e->view) {
                CoreInst *i=f->code+pc;
                e->view->guards=0;
                e->view->fault.at_guard=0;
                e->view->operation=(i->op==IR_UNARY||i->op==IR_BINARY)&&i->primitive?
                                      i->primitive:core_names[i->op];
            }
            rv_inst(e,f,pc);
            if(e->view) e->view->operation=NULL;
            if(observe) target_observe(&scan,pc,e->rx!=NULL);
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
    rom_map(e);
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
/* The verifier uses the original declaration numbers. Only the target's
   private headers and layouts are packed. Preserve declaration order for
   code, literals and diagnostics, including mutually recursive calls. */
static void rv_select_obc(RvEmit *e,const VerifiedProgram *p,int entry) {
    int *slots=om_alloc((size_t)p->functions*sizeof(int));
    Allocation *base=allocations;
    size_t before=allocated;
    int *queue=om_alloc((size_t)p->functions*sizeof(int));
    int count=1;
    slots[entry]=1;
    queue[0]=entry;
    for(int k=0;k<count;++k) {
        const CoreFunction *f=p->code+queue[k];
        int pc=0;
        for(CoreInst *edge;(edge=core_next_call(f,&pc));) {
            int j=edge->a;
            core_contract(1,j>=0 && j<p->functions);
            if(slots[j]) continue;
            slots[j]=1;
            queue[count++]=j;
        }
    }
    release_since(base,before);
    /* Inspection reports address declarations by their original index. */
    int compact=!e->view && count<p->functions;
    e->program.functions=compact?count:p->functions;
    e->program.code=om_alloc((size_t)e->program.functions*sizeof(CoreFunction));
    int next=0;
    for(int j=0;j<p->functions;++j) if(slots[j]) {
        int k=compact?next++:j;
        e->program.code[k]=p->code[j];
        slots[j]=k+1;
    }
    if(compact) e->program.slots=slots;
    e->program.entry=slots[entry]-1;
}
static RvEmit rv_prepare_target(const VerifiedProgram *p,int entry,int exact,VirtBoot *boot,
                                CoreInput input,unsigned *meter) {
    int obc=input==RECHECK_OBC;
    RvEmit e={.program={.info=p->info,.types=p->types,.declarations=p->functions,
                        .multiple=p->multiple,.entry=entry},.boot=boot};
    if(target_view.active) e.view=&target_view;
    if(obc) rv_select_obc(&e,p,entry);
    else {
        e.program.code=p->code;
        e.program.functions=p->functions;
    }
    /* Serialized images retain the function origin but no separate input
       or output nodes. Only a source build can consult the syntax tree. */
    CoreFunction *root=e.program.code+e.program.entry;
    if(p->info[root->result].family==F_ARRAY) {
        rv_declaration(obc?root->source:rv_output_node(root),root->result);
        om_fail("E_RV_TYPE","이 보드의 종료값으로 반환할 배열 칸을 선택하세요.");
    }
    e.functions=om_alloc((size_t)e.program.functions*sizeof(RvLayout));
    if(e.view) e.jumps=om_alloc((size_t)e.program.functions*sizeof(*e.jumps));
    if(boot && boot->tasks) vc_prepare(boot->tasks);
    if(exact) e.rx=om_alloc(RX_LABELS*sizeof(int));
    if(exact>=2) { e.link=om_alloc(sizeof(RxLink)); e.link->optimize=exact==3; }
    /* A caller can materialize a parameter or result type before its
       definition, especially when the callee lives in a linked package.
       Check all selected declarations before inspecting any caller body. */
    for(int k=0;k<e.program.functions;++k) {
        CoreFunction *f=e.program.code+k;
        if(!f->source) continue;
        rv_signature_type(&e,obc?f->source:rv_output_node(f),f->result);
        for(int j=0;j<f->params;++j) rv_signature_type(&e,obc?f->source:rv_input_node(f,j),f->locals[j]);
    }
    for(int k=0;k<e.program.functions;++k) {
        CoreFunction *f=e.program.code+k;
        if(!f->source) continue;
        RvLayout *l=e.functions+k;
        location(f->source);
        l->depth=om_alloc((size_t)f->count*sizeof(int));
        l->offset=om_alloc(((size_t)f->count+1)*sizeof(int));
        /* Prove reachability once. Only the virtual task planner retains
           the operand types while it records roots for suspended calls. */
        CoreStackType **entries=NULL;
        Allocation *start=allocations;
        size_t before=allocated;
        verify_entries(p,f,l->depth,vc_active(&e)?&entries:NULL,meter,input);
        Allocation *end=allocations;
        size_t after=allocated;
        rv_frame_rule(&e,f,l,entries!=NULL);
        if(entries) {
            vc_collect(boot->tasks->io,f,l,entries);
            discard_between(start,before,end,after);
        }
        rv_ticks(f,l,e.view?e.jumps+k:NULL,obc?p->info:NULL);
        if(!vc_active(&e)) state_collect(&e,f,l);
    }
    if(vc_active(&e)) vc_plan_inputs(&e);
    if(exact) rx_pool(&e);
    else if(boot) {
        /* The virt image contains no board ROM segment. For local tag
           payloads use nonzero, image-local symbol numbers instead. A
           user-written "E_RANGE" and an arithmetic failure must agree. */
        if(e.states) {
            if(e.range_site) state_string(e.states,"E_RANGE",e.range_site);
            int id=0;
            for(RomWord *r=e.states->first;r;r=r->next) r->address=++id;
        }
    } else rom_plan(&e);
    return e;
}
/* Single builds own one workspace. A sequential batch can reuse already
   checked numeric recipes, never target addresses or live frame slots. */
typedef struct {
    struct RvConstants constants;
    struct RvArithmetic arithmetic;
    struct RvWidths widths;
    struct RvConversions conversions;
    struct RvCalls calls;
} RvRecipeStorage;
/* Both passes of a retained OM-RV1 plan can now run after later loads.
   The virt target and source inspection still use the current document. */
static RvEmit rv_emit_prepared(RvEmit e,unsigned prefix,RvRecipeStorage *storage) {
    RvRecipes recipes={&storage->constants,&storage->arithmetic,&storage->widths,
                       &storage->conversions,&storage->calls};
    e.recipes=&recipes;
    int entry=e.program.entry;
    VirtBoot *boot=e.boot;
    rv_pass(&e,entry);
    unsigned size=(unsigned)e.pc;
    rom_file(&e,prefix,boot && boot->tasks?vt_end(size):size);
    rv_positions(&e);
    RvFixups fixups={.total=(int)size};
    e.fixups=&fixups;
    rv_pass(&e,entry); core_require((unsigned)e.pc==size);
    if(vc_active(&e)) core_require(!boot->tasks->io->cursor && !boot->tasks->io->pending);
    rv_branch_check(!fixups.pending);
    rv_resolve(&e);
    e.fixups=NULL;
    e.recipes=NULL;
    if(e.view&&!e.rx&&!e.view->fault.expected) {
        e.view->code=e.program.code;
        e.view->functions=e.program.functions;
        e.view->layouts=e.functions;
        e.view->entry=entry;
        e.view->tasks=boot?boot->tasks:NULL;
    }
    return e;
}
static RvEmit rv_emit_target(int entry,unsigned prefix,int exact,VirtBoot *boot,RvExplanation *page) {
    if(boot && boot->tasks) compile_core_roots(entry,boot->tasks->roots,boot->tasks->count);
    else if(!uses_obc(task_run)) compile_core(entry);
    VerifiedProgram program=current_program();
    RvEmit plan=rv_prepare_target(&program,entry,exact,boot,uses_obc(task_run)?RECHECK_OBC:CHECK_SOURCE,
                                  portable_core?&obc_proof_work:NULL);
    plan.explanation=page;
    return rv_emit_prepared(plan,prefix,&(RvRecipeStorage){0});
}
static RvEmit rv_emit_entry(int entry,unsigned prefix,int exact) { return rv_emit_target(entry,prefix,exact,NULL,NULL); }
static RvEmit rv_make(const char *path,const char *name,unsigned prefix,int exact) {
    int packed=0; (void)load_checked(path,&packed);
    return rv_emit_entry(find_entry(name),prefix,exact);
}
static int rv_compile(const char *path,const char *out,const char *name,int exact) {
    unsigned prefix=out&&rv_elf_name(out)?RV_ELF:0;
    RvEmit e=rv_make(path,name,prefix,exact);
    if(!out) rv_map(&e);
    else {
        publish_bytes(out,(const char *)e.file,e.file_size,0,0);
        puts("RV64 기계어를 저장했습니다.");
    }
    return 0;
}
