/* Register-only calls between one compiled program and its monitor. The
   operation, element type, child PC and input order are fixed by checked IR.
   There is no service selector or guest memory address in the request. */
typedef struct VcSite {
    CoreInst *op;
    int address;
    struct VcSite *next;
} VcSite;
typedef struct VcText {
    const char *value;
    int id;
    struct VcText *next;
} VcText;
typedef struct VcRoots {
    CoreInst *op;
    struct VcRoots *next;
    int pc,frame,count;
    uint32_t before,after;
    unsigned char slots[];
} VcRoots;
typedef struct VirtIO {
    VcRoots *roots,*tail,*pending;
    unsigned budget;
    int table,entries,table_bytes;
    VcSite *first,*last,*cursor;
    VcText *text;
    int literals,slot,serve,finish,deny,reply,cycle,operation[CH_COUNT];
} VirtIO;
enum { VC_FUEL=3, VC_OFFER=4, VC_REASONS=CH_EMPTY+1 };

static int vc_active(const RvEmit *e) { return e->boot&&e->boot->tasks&&e->boot->tasks->io; }
static void vc_prepare(VirtTasks *v) {
    for(int k=0;k<function_count;k++) {
        CoreFunction *f=core_functions+k;
        if(!f->source) continue;
        for(int j=0;j<f->count;j++) if(f->code[j].op==IR_CHANNEL||f->code[j].op==IR_START) {
            v->io=om_alloc(sizeof(VirtIO));
            v->io->budget=16000000;
            return;
        }
    }
}

static int vc_scalar(Type t) {
    return t==TY_BOOLEAN || t==TY_LOGIC || t==TY_INTEGER || machine_scalar(t);
}
static int vc_wire(Type t) { return vc_scalar(t) && t!=TY_INTEGER; }
static void vc_reject(void) {
    om_fail("E_VIRT_CHANNEL","가상 기기에서 연결로 주고받는 값은 판정, 논리, 고정 폭 정수와 비트열입니다. 작업 입력과 결과의 자료형도 확인하세요.");
}
static void vc_type(Type t) {
    Family kind=types[t].family;
    if(vc_scalar(t)||t==TY_TEXT||kind==F_START_ERROR||kind==F_CHANNEL_ERROR) return;
    if(channel_end(kind) && vc_wire(types[t].first)) return;
    if(kind==F_TASK && vc_scalar(types[t].first) &&
       (types[t].second==TY_TEXT||types[types[t].second].family==F_CHANNEL_ERROR)) return;
    if(kind==F_RESULT && !rv_checked(types[t].first) && !rv_checked(types[t].second)) {
        vc_type(types[t].first); vc_type(types[t].second);
        return;
    }
    vc_reject();
}
static void vc_contract(CoreFunction *f) {
    vc_type(f->result);
    for(int j=0;j<f->params;j++) vc_type(f->locals[j]);
}
static int vc_tag(Type t) {
    if(vc_scalar(t)) return rv_type(t);
    if(types[t].family!=F_RESULT || !vc_scalar(types[t].first) ||
       (types[t].second!=TY_TEXT && types[types[t].second].family!=F_CHANNEL_ERROR)) vc_reject();
    Type inner=types[t].first;
    if(inner==TY_BOOLEAN||inner==TY_LOGIC) return rv_type(inner);
    if(bit_width(inner)) return 127+bit_width(inner);
    return rv_unsigned(inner)?RV_URESULT:RV_RESULT;
}

/* Errors use word-sized symbols. The manifest retains every literal exactly,
   including embedded newlines. Never splice user strings into serial records. */
static int vc_symbol(VirtIO *io,const char *s,int create) {
    if(equal(s,"E_RANGE")) return 0;
    for(int j=1;j<VC_REASONS;j++) if(equal(s,channel_errors[j])) return j;
    for(VcText *p=io->text;p;p=p->next) if(equal(s,p->value)) return p->id;
    core_require(create);
    VcText *p=om_alloc(sizeof(*p));
    p->id=VC_REASONS+io->literals++; p->value=s; p->next=io->text; io->text=p;
    return p->id;
}
/* A suspended function keeps only values that can still carry endpoints.
   The verified stack types include previously evaluated arguments. An
   ordinary call saves its prefix to memory, an ECALL leaves x28..x31 live. */
static int vc_endpoint(Type t) {
    if(types[t].family==F_RESULT)
        return channel_end(types[types[t].first].family)||channel_end(types[types[t].second].family);
    return channel_end(types[t].family);
}
static int vc_arguments(CoreInst *i) {
    if(i->op==IR_CALL) return i->b;
    if(i->op==IR_START) return i->b+i->c;
    return i->c<=CH_DIRECT?0:i->c==CH_SEND?2:1;
}
static void vc_roots(VirtIO *io,CoreFunction *f,RvLayout *l,int pc,
                     CoreStackType *s,const uint32_t *live) {
    CoreInst *i=f->code+pc;
    int call=i->op==IR_CALL,base=l->depth[pc]-vc_arguments(i);
    core_require(base>=0 && l->frame>0 && l->frame<=2032);
    unsigned char slots[254];
    int count=0;
    uint32_t regs=0;
    for(int j=0;j<f->slots;j++) {
        if(live && !(live[j/32]&(UINT32_C(1)<<(j%32)))) continue;
        if(vc_endpoint(f->locals[j])) slots[count++]=(unsigned char)(1+j);
    }
    for(;s;s=s->prev) {
        int j=s->depth-1;
        if(j>=base || !vc_endpoint(s->type)) continue;
        if(!call && j<4) regs|=UINT32_C(1)<<(VREG+j);
        else slots[count++]=(unsigned char)(l->entry[0]+j);
    }
    VcRoots *r=om_alloc(sizeof(*r)+(size_t)count);
    r->op=i; r->frame=l->frame; r->count=count;
    memcpy(r->slots,slots,(size_t)count);
    r->before=r->after=regs;
    if(i->op==IR_START) {
        CoreFunction *child=core_functions+i->a;
        for(int j=0;j<i->b;j++) if(vc_endpoint(child->locals[j]))
            r->before|=UINT32_C(1)<<(A0+j);
    } else if(!call) {
        if(vc_arguments(i)) r->before|=UINT32_C(1)<<A0;
        if(vc_endpoint(i->type)) r->after|=UINT32_C(1)<<A0;
    }
    if(io->tail) io->tail->next=r; else io->roots=r;
    io->tail=r;
    io->entries+=call?1:2;
}
static void vc_record(RvEmit *e,CoreInst *i,int address) {
    VirtIO *io=e->boot->tasks->io;
    VcRoots *r=io->pending;
    core_require(r && r->op==i && address>0 && !(address&3));
    if(e->code) core_require(r->pc==address); else r->pc=address;
    io->pending=r->next;
}
static void vc_collect(VirtIO *io,CoreFunction *f,RvLayout *l) {
    Allocation *start=allocations;
    size_t bytes=allocated;
    CoreStackType **entries=NULL;
    verify_entries(f,l->depth,&entries);
    /* Reuse the interpreter's backwards may-read proof, including back
       edges. On budget exhaustion retain all endpoint-capable locals. */
    CoreFunction copy=*f;
    copy.needed_slots=NULL;
    int words=(f->slots+f->iterators+31)/32;
    size_t cost=(size_t)f->count*(40+sizeof(uint32_t)*words)+1024;
    if(words && cost<=8388608 && cost+8388608<=available_bytes() &&
       !prepare_slot_liveness(&copy,&io->budget,NULL)) copy.needed_slots=NULL;
    Allocation *end=allocations;
    size_t end_bytes=allocated;
    for(int j=0;j<f->count;j++) {
        if(l->depth[j]<0) continue;
        CoreInst *i=f->code+j;
        location(i->source); current_line=i->line;
        if(i->op==IR_WAIT||i->op==IR_SCOPE||i->op==IR_CLEANUP||i->op==IR_CANCEL||i->op==IR_CANCELLED)
            om_fail("E_VIRT_CHANNEL","이 기기에서 작업표 기다림, 작업 구역과 취소는 아직 지원하지 않습니다.");
        if(i->type) vc_type(i->type);
        if((i->op==IR_UNARY && i->b==EX_TEXT_LENGTH) || (i->op==IR_BINARY && i->c==EX_TEXT_AT))
            om_fail("E_VIRT_CHANNEL","이 기기에서 글자는 오류 사유와 같음 비교에만 쓸 수 있습니다.");
        if(i->op==IR_CONST&&i->type==TY_TEXT) (void)vc_symbol(io,i->literal->text,1);
        if(i->op==IR_START) {
            CoreFunction *child=core_functions+i->a;
            core_require(child->source && child->params==i->b);
            (void)vc_tag(child->result);
            for(int n=0;n<i->b;n++) {
                Type t=child->locals[n];
                if(!vc_scalar(t)&&!channel_end(types[t].family)) vc_reject();
            }
        } else if(i->op!=IR_CALL && (i->op!=IR_CHANNEL || i->c==CH_SENDER || i->c==CH_CODE)) continue;
        vc_roots(io,f,l,j,entries[j],copy.needed_slots?copy.needed_slots+(size_t)j*words:NULL);
        if(i->op==IR_CALL) continue;
        VcSite *site=om_alloc(sizeof(*site));
        site->op=i;
        if(io->last) io->last->next=site; else io->first=site;
        io->last=site;
    }
    discard_between(start,bytes,end,end_bytes);
}
static int vc_instruction(RvEmit *e,CoreInst *i,int h) {
    VirtIO *io=e->boot->tasks->io;
    int flags=e->layout->shadow+e->operands;
    rv_addi(e,VC_FUEL,VC_FUEL,-1);
    rv_guard(e,RV_AT_LEAST,VC_FUEL,0,RV_LIMIT);
    if(i->op==IR_CONST && i->type==TY_TEXT) {
        rv_li(e,T0,(unsigned)vc_symbol(io,i->literal->text,0));
        rv_set(e,h,T0);
        return 1;
    }
    if(i->op==IR_MAKE_VARIANT) {
        core_require(h>0 && types[i->type].family==F_RESULT);
        state_flag(e,flags+h-1,variants[i->a].side);
        return 1;
    }
    if(i->op==IR_PROPAGATE) {
        rv_ld(e,12,flags+h-1);
        RV_OVER(RV_SAME,12,0,rv_get(e,A0,h-1); rv_epilogue(e));
        return 1;
    }
    if(i->op==IR_CALL) {
        rv_call_rule(e,i,h);
        vc_record(e,i,e->resume);
        return 1;
    }
    int base;
    if(i->op==IR_START) {
        base=h-vc_arguments(i);
        for(int j=0;j<i->b;j++) rv_get(e,A0+i->arg_slots[j],base+j);
        if(i->c) rv_get(e,VC_OFFER,h-1);
    } else if(i->op==IR_CHANNEL) {
        /* Receiver and sender carry the same index. Access rights live in
           the monitor. Error codes already use their text symbol numbers. */
        if(i->c==CH_SENDER||i->c==CH_CODE) return 1;
        int argc=vc_arguments(i);
        base=h-argc;
        for(int j=0;j<argc;j++) rv_get(e,A0+j,base+j);
    } else return 0;
    VcSite *site=io->cursor;
    core_require(site && site->op==i && base>=0);
    if(e->code) core_require(site->address==e->pc); else site->address=e->pc;
    io->cursor=site->next;
    vc_record(e,i,e->pc);
    rv_i(e,115,0,0,0,0);
    rv_set(e,base,A0);
    rv_sd(e,12,flags+base);
    return 1;
}
static void vc_range(RvEmit *e,CoreInst *i,int h) {
    if(!state_legacy(i->type) || (i->op!=IR_BINARY && i->op!=IR_UNARY)) return;
    int k=h-(i->op==IR_BINARY?2:1);
    rv_ld(e,T0,e->layout->shadow+e->operands+k);
    RV_OVER(RV_SAME,T0,0,rv_set(e,k,0));
}
