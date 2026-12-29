/* OM-RV1 state extension. Bit 0 is the outer constructor. Unwrapping
   consumes exactly one bit, including when the payload is another sum. */
#define OMNIS_RV_STATES 1
enum { ST_TEXT=13,RVST_EMPTY=14,RVST_MAX_DEPTH=16,ST_TEXT_BYTES=1024 };
_Static_assert(MAX_DEPTH*2032+ST_TEXT_BYTES<=RV_RAM_SIZE,"text and stack must not overlap");
#ifdef OMNIS_RV_ROM
#include "rom_emit.inc"
#else
#include "ram_emit.inc"
#endif
void om_state_path(const int *,int,int,uint64_t *);
void om_state_at(int,int,int,uint64_t *);

static int state_legacy(Type t) {
    return types[t].family==F_RESULT && types[t].second==TY_TEXT &&
           (machine_scalar(types[t].first)||types[t].first==TY_INTEGER);
}
static void state_type(Type t,int depth,int *leaves) {
    if(rv_checked(t)) {
#ifdef OMNIS_RV_ROM
        if(depth>=RVST_MAX_DEPTH)
            om_fail("E_RV_DEPTH","상태 중첩이 최소 %d단계입니다. 보드 한도는 %d단계입니다.",depth+1,RVST_MAX_DEPTH);
#else
        if(depth>=RVST_MAX_DEPTH)
            om_fail("E_RV_DEPTH","시험 보드의 상태 중첩 한도는 16단계입니다.");
#endif
        state_type(types[t].first,depth+1,leaves);
        state_type(types[t].second,depth+1,leaves);
        return;
    }
#ifdef OMNIS_RV_ROM
    if(++*leaves>128) om_fail("E_RV_LIMIT","한 자료형의 결과 경로가 최소 %d개입니다. 한도는 128개입니다.",*leaves);
#else
    if(++*leaves>128) om_fail("E_RV_LIMIT","한 자료형의 결과 경로가 128개를 넘습니다.");
#endif
    if(t!=TY_NONE && t!=TY_INTEGER && t!=TY_BOOLEAN && t!=TY_LOGIC && t!=TY_TEXT && !machine_scalar(t))
        om_fail("E_RV_TYPE","보드 상태에 담을 수 없는 자료형입니다.");
}
static void state_collect(RvEmit *e,CoreFunction *f,RvLayout *l) {
    if(e->rx) return;
    for(int pc=0;pc<f->count;pc++) {
        if(l->depth[pc]<0) continue;
        CoreInst *i=f->code+pc;
        Type t=i->type;
#ifdef OMNIS_RV_ROM
        if(!e->range_site&&state_legacy(t)&&(i->op==IR_BINARY||i->op==IR_UNARY)) e->range_site=i;
#endif
        if((rv_checked(t)&&!state_legacy(t)) || (t==TY_TEXT&&i->op!=IR_STORE) ||
           ((i->op==IR_VARIANT||i->op==IR_MAKE_VARIANT)&&i->a==V_ERR)) {
            if(!e->states) e->states=om_alloc(sizeof(StatePlan));
            if(i->op==IR_CONST&&t==TY_TEXT) {
                location(i->source); current_line=i->line;
#ifdef OMNIS_RV_ROM
                state_string(e->states,i->literal->text,i);
#else
                state_string(e->states,i->literal->text,1);
#endif
            }
        }
    }
}
static void state_flag(RvEmit *e,int pos,int side) {
    if(side) rv_addi(e,T0,0,1);
    rv_sd(e,side?T0:0,pos);
}
static void state_wrap(RvEmit *e,int flag,int slot,Type inner) {
    if(rv_checked(inner)) {
        rv_ld(e,T0,flag+slot+1);
        rv_i(e,19,T0,1,T0,1);
        rv_ld(e,T1,flag+slot);
        rv_r(e,6,0,T0,T0,T1);
        rv_sd(e,T0,flag+slot);
    }
    rv_get(e,T0,slot+1);
    rv_set(e,slot,T0);
}
static void state_open(RvEmit *e,int flag,int top,Type t) {
    rv_ld(e,12,flag+top);
    if(rv_checked(types[t].first)||rv_checked(types[t].second)) {
        rv_i(e,19,T0,5,12,1);
        rv_sd(e,T0,flag+top);
        rv_addi(e,T1,0,1);
        rv_r(e,7,0,12,12,T1);
    }
}
static void state_propagate(RvEmit *e,int flag,int top,Type t) {
    rv_ld(e,12,flag+top);
    if(!e->states) {
        RV_OVER(RV_SAME,12,0,rv_epilogue(e));
        return;
    }
    rv_addi(e,T0,0,1);
    rv_r(e,7,0,T1,12,T0);
    /* Failure returns the complete right-hand payload and its remaining
       state bits. Its type is identical in caller and callee. */
    RV_OVER(RV_SAME,T1,0,rv_get(e,A0,top); rv_epilogue(e));
    if(rv_checked(types[t].first)) {
        rv_i(e,19,T0,5,12,1);
        rv_sd(e,T0,flag+top);
    }
}
/* Checked arithmetic uses an implicit E_RANGE reason. In a mixed program
   replace its unused word with the interned E_RANGE handle before unwrapping. */
static void state_range(RvEmit *e,CoreInst *i,int h) {
    if(!e->states || !state_legacy(i->type) || (i->op!=IR_BINARY&&i->op!=IR_UNARY)) return;
    int k=h-(i->op==IR_BINARY?2:1);
    rv_ld(e,T0,e->layout->shadow+e->operands+k);
#ifdef OMNIS_RV_ROM
    RV_OVER(RV_SAME,T0,0,rv_li(e,T1,(unsigned)state_string(e->states,"E_RANGE",NULL)); rv_set(e,k,T1));
#else
    RV_OVER(RV_SAME,T0,0,rv_set(e,k,0));
#endif
}

static void state_array(RvEmit *e,CoreInst *i,int k) {
    Type item=types[i->a].first;
    int count=(int)types[i->a].array_length,width=packed_width(item);
    int sign=fixed(item)&&fixed_bits[item]<0;
    uint64_t plan[4];
    om_state_at(count,width,sign,plan);
    if(plan[0]!=(unsigned)count||plan[1]!=(unsigned)width||plan[2]!=(unsigned)(64-width)||
       plan[3]!=plan[2]+1024u*(sign&&width!=64))
        om_fail("E_RV_STATE_RULE","배열 조회 명령이 자료형과 다릅니다.");
    rv_get(e,T0,k); rv_get(e,T1,k+1);
    rv_i(e,19,12,3,T1,(int)plan[0]); /* SLTIU also rejects negative positions. */
    rv_i(e,19,12,4,12,1);
    rv_sd(e,12,e->layout->shadow+e->operands+k);
    rv_addi(e,T2,0,0);
    RvLocal missing=rv_when(e,RV_DIFFERENT,12,0);
    rv_addi(e,T2,0,(int)plan[1]);
    rv_r(e,0,1,T1,T1,T2);
    rv_r(e,5,0,T2,T0,T1);
    if(plan[2]) {
        rv_i(e,19,T2,1,T2,(int)plan[2]);
        rv_i(e,19,T2,5,T2,(int)plan[3]);
    }
    rv_here(e,&missing);
    rv_set(e,k,T2);
}

static int rv_type(Type);
static void state_exits(RvEmit *e,Type t,int *codes,int depth) {
    if(rv_checked(t)) {
        core_require(depth<RVST_MAX_DEPTH);
        int code=types[t].family==F_OPTION?1:types[t].family==F_OBSERVATION?3:5;
        codes[depth]=code;
        state_exits(e,types[t].first,codes,depth+1);
        codes[depth]=code+1;
        state_exits(e,types[t].second,codes,depth+1);
        return;
    }
    int leaf=t==TY_NONE?RVST_EMPTY:rv_type(t);
    uint64_t path[2],header=(unsigned)leaf,mask=0;
    om_state_path(codes,depth,leaf,path);
    for(int j=0;j<depth;j++) {
        header|=(uint64_t)codes[j]<<(8+3*j);
        mask|=(uint64_t)!(codes[j]&1)<<j;
    }
    if(mask!=path[0]||header!=path[1]) om_fail("E_RV_STATE_RULE","출력 경로가 자료형과 다릅니다.");
    rv_li(e,T0,path[0]);
    RV_OVER(RV_DIFFERENT,T0,12,rv_li(e,A1,path[1]); rv_fields(e,FORM_I,115,0,0,0,0,1));
}
static void state_stop(RvEmit *e,Type t) {
    if(e->states&&rv_checked(t)) {
        int codes[RVST_MAX_DEPTH];
        state_exits(e,t,codes,0);
        rv_stop(e,RV_BAD);
    } else rv_stop(e,e->rx?rx_type(t):rv_type(t));
}
