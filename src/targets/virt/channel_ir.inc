/* Calls between one compiled program and its monitor. The first eight
   value pairs use registers. Further words use fixed private offsets. The
   operation, element type, child PC and input order are fixed by checked IR.
   There is no service selector or guest memory address in the request. */
typedef struct VcSite {
    CoreInst *op;
    Type list_field;
    int address,data;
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
    int pc,frame,count,after_count;
    uint32_t before,after;
    unsigned char slots[];
} VcRoots;
typedef struct VirtIO {
    struct VrWord *words;
    struct VrSlot **frames;
    int max_bits,scratch,channel_extra,direct_extra,ticket_extra;
    unsigned return_refs;
    VcRoots *roots,*tail,*pending;
    unsigned budget;
    int table,entries,table_bytes;
    VcSite *first,*last,*cursor;
    VcText *text;
    int lists,list_shift,list_take,list_copy,list_limit,list_report,list_printed;
    int list_peers,list_lend,list_back,list_refresh,list_admit;
    int tickets,reserve,wait,extended,cancels,cancel,files,disk,moves,move,ordered_readers;
    int state_roots,state_workers,channel_choices;
    int scopes,signal,drain,events,issues,causes,symbol,start_error;
    int collect,scan,discard,retain,chain,reports;
    int literals,slot,serve,finish,deny,reply,cycle,operation[CH_COUNT];
} VirtIO;
/* Immutable slices carry a relative byte offset and a nonzero length.
   Even a 4096-byte slice fits in a single channel word. */
enum { VF_OFFSET=24, VF_LENGTH=13, VF_BITS=VF_OFFSET+VF_LENGTH };
#define VF_LIMIT (1u<<VF_OFFSET)
_Static_assert(FILE_CHUNK_LIMIT==(1<<(VF_LENGTH-1)),"file slice encoding");
static int vf_capability(Type t) {
    return types[t].family==F_FILE_READER||types[t].family==F_FILE_RECEIVER;
}
/* A list or choice is still private if it contains a file grant.
   Error arms and channel payloads have their own closed type sets. */
static int vf_private(Type t) {
    while(types[t].family==F_RESULT||types[t].family==F_TASK||
          types[t].family==F_OPTION||types[t].family==F_OBSERVATION||
          types[t].family==F_LIST) t=types[t].first;
    return vf_capability(t);
}
#include "targets/virt/list_ir.inc"
#include "targets/virt/records.inc"
enum { VC_FUEL=3, VC_OFFER=4, VC_REASONS=CH_EMPTY+1 };

static int vc_active(const RvEmit *e) { return e->boot&&e->boot->tasks&&e->boot->tasks->io; }
static int vc_spawn_op(CoreOp op) { return op==IR_START||op==IR_SCOPE||op==IR_CLEANUP; }
static int vi_list(Type t) { return types[t].family==F_LIST&&types[types[t].first].family==F_ISSUE; }
static int vi_report(Type t) {
    return types[t].family==F_RESULT&&types[types[t].second].family==F_START_ERROR&&
           types[types[t].first].family==F_OPTION&&vi_list(types[types[t].first].first);
}
static const char *vi_inspect(CoreInst *i) {
    switch(i->op) {
        case IR_ISSUES: return types[i->a].family==F_TASK?"issues":"children";
        case IR_REASON: return "reason";
        case IR_IS_CLEANUP: return "is_cleanup";
        case IR_ISSUE_ID: return "issue_id";
        case IR_UNARY: if(i->b==EX_LENGTH && vi_list(i->a)) return "length"; break;
        case IR_BINARY: if(i->c==EX_AT && vi_list(i->a)) return "at"; break;
        default: break;
    }
    return NULL;
}
static const char *vf_site(CoreInst *i) {
    switch(i->op) {
        case IR_FILE_OPEN: case IR_FILE_RECEIVE: case IR_FILE_MOVE:
        case IR_FILE_BYTE: case IR_FILE_CHUNK: case IR_FILE_CHUNK_MAX:
        case IR_CHUNK_AT: return core_names[i->op];
        case IR_BINARY:
            if(types[i->a].family==F_FILE_CHUNK) return "file.compare";
            break;
        default: break;
    }
    return NULL;
}
static int vc_symbol(VirtIO *io,const char *s,int create);
static void vc_prepare(VirtTasks *v) {
    int peers=v->count>1;
    int active=0,receipts=0,cancels=0,scopes=0,issues=0,lists=0,shift=0,choices=0;
    for(int k=0;k<function_count;k++) {
        CoreFunction *f=core_functions+k;
        if(!f->source) continue;
        if(vi_report(f->result)) issues=1;
        if(vr_result(f->result)) active=1;
        for(int j=0;j<f->count;j++) {
            CoreInst *i=f->code+j;
            /* Request the task state machinery from the value itself. A
               separate list or record must not be needed to carry a tag.
               Keep the scalar checked-arithmetic path when it suffices. */
            Family kind=types[i->type].family;
            if(kind==F_OPTION||kind==F_OBSERVATION||(kind==F_RESULT&&!state_legacy(i->type))||
               ((i->op==IR_VARIANT||i->op==IR_MAKE_VARIANT)&&i->a==V_ERR)) active=1;
            if(vi_inspect(i)) issues=1;
            if(i->op==IR_CHANNEL && i->c<=CH_DIRECT && types[i->a].family==F_OPTION) choices=1;
            Type seq=vl_list(i->type)?i->type:vl_type(i);
            if(seq) {
                active=lists=1;
                int n=vl_width(types[seq].first);
                if(n>shift) shift=n;
            }
            if(i->op==IR_CHANNEL||i->op==IR_START||i->op==IR_FIELD||
               i->op==IR_MAKE_RECORD||i->op==IR_RECORD) active=1;
            if(i->op==IR_WAIT||i->op==IR_CANCEL) receipts=1;
            if(i->op==IR_CANCEL) cancels=1;
            if(i->op==IR_SCOPE||i->op==IR_CLEANUP) scopes=receipts=1;
            if(vc_spawn_op(i->op)) {
                peers=1;
                CoreFunction *child=core_functions+i->a;
                for(int n=0;n<child->params;n++)
                    if(types[child->locals[n]].family==F_TASK) receipts=1;
            }
        }
    }
    if(v->list_reserve) vl_writers(v);
    if(issues) scopes=receipts=1;
    if(active||receipts||vt_serial(v)||v->file_in) {
        v->io=om_alloc(sizeof(VirtIO));
        v->io->lists=lists; v->io->list_shift=shift;
        v->io->list_peers=lists&&peers;
        v->io->files=!!v->file_in;
        v->io->disk=v->disk;
        if(v->disk) (void)vc_symbol(v->io,file_error_code(FILE_READ_FAILED),1);
        v->io->channel_choices=choices;
        v->io->budget=16000000;
        v->io->tickets=receipts;
        v->io->cancels=cancels;
        v->io->scopes=scopes;
        v->io->issues=issues;
    }
}

static int vc_word(Type t) {
    return vl_list(t) || t==TY_BOOLEAN || t==TY_LOGIC || t==TY_INTEGER || t==TY_TEXT || machine_scalar(t) || types[t].family==F_RECORD;
}
static void vc_reject(void) {
    om_fail("E_VIRT_CHANNEL","가상 기기에서 이 자료형은 지원하지 않습니다. 작업 성공값에는 기기가 지원하는 단일 값과 그 선택·관측 상태, 글자 기호, 고정 폭 묶음 또는 단일 값 목록을 사용하세요. 연결에 보내는 정수는 폭을 지정하세요.");
}
/* Retain the existing rejection code for tools. Nested lists can be
   inferred locally, even in a program with no channel operations. */
static void vc_reject_type(Type t) {
    if(types[t].family==F_LIST && types[types[t].first].family==F_LIST)
        om_fail("E_VIRT_CHANNEL","이 가상 기기는 %s처럼 목록 안에 목록이 있는 자료형을 지원하지 않습니다. 이 구조를 유지하려면 일반 실행기에서 실행하세요.",type_name(t));
    if(types[t].family==F_OPTION||types[t].family==F_OBSERVATION||types[t].family==F_RESULT)
        om_fail("E_VIRT_CHANNEL","이 기기에서는 이 위치에 %s 전체를 쓸 수 없습니다. 상태별로 대조해 처리하세요.",type_name(t));
    vc_reject();
}
static int vc_error(Type t) {
    return t==TY_TEXT || types[t].family==F_CHANNEL_ERROR || types[t].family==F_FILE_ERROR;
}
static int vc_failure_leaf(Type t) {
    return vc_error(t)||types[t].family==F_START_ERROR||t==TY_INTEGER;
}
static int vc_failure_type(Type t) {
    for(int n=0;types[t].family==F_TASK_REASON;n++) {
        if(n>=31) om_fail("E_RV_DEPTH","가상 기기의 작업 사유는 31단계까지 전달할 수 있습니다.");
        t=types[t].first;
    }
    return vc_failure_leaf(t);
}
/* Local choices travel as a payload word and a distinct tag word.
   The type constructor bounds the nesting depth. Record fields and
   channel payloads have their own layouts. */
static Type vc_option_leaf(Type t) {
    while(types[t].family==F_OPTION) t=types[t].first;
    return t;
}
/* Only local functions have the frame map for records containing lists.
   Check every arm at actual transfer boundaries, even if inactive. */
static void vc_record_data(VirtIO *io,Type t) {
    Type leaf=vc_option_leaf(t);
    if(types[leaf].family==F_RESULT) {
        vc_record_data(io,types[leaf].first);
        vc_record_data(io,types[leaf].second);
        return;
    }
    if(types[leaf].family==F_RECORD && vr_plan(io,leaf,0)->refs)
        om_fail("E_VIRT_CHANNEL","목록을 담은 묶음은 같은 작업의 함수 안에서 사용하세요. 작업 간 전달이나 외부 출력에는 목록을 따로 꺼내세요.");
}
static int vc_observed_scalar(Type t) {
    while(types[t].family==F_OPTION||types[t].family==F_OBSERVATION)
        t=types[t].first;
    return t==TY_INTEGER||truth_type(t)||machine_scalar(t);
}
static int vc_report_state(Type t) {
    return (types[t].family==F_OPTION||types[t].family==F_OBSERVATION) && vc_observed_scalar(t);
}
/* The local tag and frame layout do not depend on the origin of an
   error. Validate the actual payload recursively in vc_type. This does
   not grant access to a device, a task ticket or a channel endpoint. */
static int vc_local_state(Type t) {
    if(vc_report_state(t)) return 1;
    if(types[t].family!=F_OPTION) return 0;
    Type leaf=vc_option_leaf(t);
    return types[leaf].family==F_RECORD || types[leaf].family==F_FILE_CHUNK ||
           types[leaf].family==F_ARRAY || vl_data(leaf);
}
/* The extra register transports a discriminant, never an access grant.
   Even an inactive arm must not hide a ticket, endpoint, file handle,
   list root or a record requiring its own transfer protocol. vc_type
   independently checks whether the target can implement each type. */
static int vc_argument_data(Type t) {
    switch(types[t].family) {
    case F_RESULT: return vc_argument_data(types[t].first)&&vc_argument_data(types[t].second);
    case F_OPTION: case F_OBSERVATION: return vc_argument_data(types[t].first);
    case F_TASK_REASON: return vc_failure_type(t);
    case F_START_ERROR: case F_STOP_REASON: return 1;
    default: return vc_error(t)||t==TY_INTEGER||truth_type(t)||machine_scalar(t);
    }
}
static int vc_returnable(Type t) { return vc_word(t)||vc_report_state(t); }
/* A child may return a checked capability to its waiter. Never expose
   its private word as a root result, scalar, or channel payload. */
static int vc_worker_value(Type t) {
    return vc_returnable(t)||vf_capability(t);
}
static int vc_wait_result(Type t) {
    return types[t].family==F_RESULT && vc_worker_value(types[t].first) &&
           types[types[t].second].family==F_TASK_REASON && vc_failure_type(types[t].second);
}
static void vc_type(VirtIO *io,Type t) {
    Family kind=types[t].family;
    if(!io->files&&vf_private(t))
        vc_reject();
    if(channel_end(kind)||kind==F_TASK)
        vc_record_data(io,types[t].first);
    if(io->files && (kind==F_FILE_SOURCE||vf_capability(t)||kind==F_FILE_CHUNK)) return;
    /* Local calls and channels retain the declared shape. A task's
       external result has no array encoding, so keep vc_word separate. */
    if(kind==F_ARRAY) { (void)vr_array_width(t); return; }
    if(kind==F_RECORD) (void)vr_plan(io,t,0);
    if(kind==F_TASK && io->tickets && types[types[t].first].family==F_RECORD) {
        int n=vr_extra(io,types[t].first);
        if(n>io->ticket_extra) io->ticket_extra=n;
    }
    if(vc_word(t)||vc_error(t)||kind==F_START_ERROR||kind==F_STOP_REASON) return;
    if(kind==F_ISSUE || vi_list(t) || vi_report(t)) return;
    if(kind==F_OBSERVATION && vc_observed_scalar(t)) return;
    if(kind==F_OPTION) {
        Type inner=types[t].first,leaf=vc_option_leaf(t);
        if(vl_list(inner)||vf_capability(inner)||leaf==TY_INTEGER||
           (types[leaf].family==F_OBSERVATION&&vc_observed_scalar(leaf))) return;
        if(vi_list(inner)||types[inner].family==F_ISSUE||
           (types[inner].family==F_TASK_REASON&&vc_failure_type(inner))) return;
        (void)vr_plan(io,t,0);
        return;
    }
    if(channel_end(kind) && channel_shape(types[t].first)) {
        Type item=types[t].first;
        if(types[channel_leaf(item)].family==F_FILE_CHUNK&&!io->files) vc_reject();
        if(types[item].family==F_OPTION) (void)vr_plan(io,item,0);
        if(types[item].family==F_ARRAY) (void)vr_array_width(item);
        return;
    }
    if(kind==F_TASK && vc_worker_value(types[t].first) && vc_failure_type(types[t].second)) return;
    if(kind==F_TASK_REASON && vc_failure_type(t)) return;
    if(vc_wait_result(t)) {
        /* Plan the success payload even when this function only forwards
           a failure and the producer has not been visited yet. */
        vc_type(io,types[t].first);
        return;
    }
    if(kind==F_RESULT && vc_failure_leaf(types[t].second)) {
        Type value=types[t].first;
        /* Keep the existing file service's private option payloads
           confined to its enabled profile. */
        int file_reply=io->files && types[types[t].second].family==F_FILE_ERROR &&
                       types[value].family==F_OPTION;
        if(vc_local_state(value) || file_reply) {
            vc_type(io,value);
            return;
        }
    }
    if(kind==F_RESULT && types[types[t].first].family==F_RESULT) {
        for(int n=0;types[types[t].first].family==F_RESULT;n++) {
            if(n>=16) om_fail("E_RV_DEPTH","가상 기기의 겹친 결과가 16단계를 넘었습니다.");
            if(!vc_error(types[t].second)&&types[types[t].second].family!=F_START_ERROR) vc_reject();
            t=types[t].first;
        }
        vc_type(io,t);
        return;
    }
    if(kind==F_RESULT && !rv_checked(types[t].first) && !rv_checked(types[t].second)) {
        vc_type(io,types[t].first); vc_type(io,types[t].second);
        return;
    }
    vc_reject_type(t);
}
/* Preserve every outer result bit on the way back to a root. A child
   returns a value or an error, possibly relayed through other waits. */
enum { VC_PLAIN, VC_CHECKED, VC_START_RESULT, VC_WAIT_RESULT, VC_NESTED, VC_REPORT };
/* Low pair first. Each successful result unwraps a symbol-error (1) or
   start-error (2) layer. A task reason has its own encoding after them.
   The monitor only needs this description for nested root returns. */
static unsigned vc_layers(Type t) {
    unsigned mask=0;
    for(int n=0;types[t].family==F_RESULT && !vc_wait_result(t);n++) {
        Type error=types[t].second;
        if(n>=16) om_fail("E_RV_DEPTH","가상 기기의 시작 함수는 결과 포장을 16단계까지 돌려줄 수 있습니다.");
        if(!vc_error(error)&&types[error].family!=F_START_ERROR) vc_reject();
        mask|=(vc_error(error)?1u:2u)<<(2*n);
        t=types[t].first;
    }
    if(!vc_wait_result(t)&&!vc_returnable(t)) vc_reject_type(t);
    return mask;
}
static int vc_shape(Type t) {
    if(vi_report(t)) return VC_REPORT;
    if(vc_returnable(t)) return VC_PLAIN;
    if(vc_wait_result(t)) return VC_WAIT_RESULT;
    if(types[t].family==F_RESULT) {
        Type first=types[t].first,second=types[t].second;
        if(types[first].family==F_RESULT) {
            (void)vc_layers(t);
            return VC_NESTED;
        }
        if(vc_worker_value(first) && (vc_error(second)||second==TY_INTEGER)) return VC_CHECKED;
        if(vc_worker_value(first)&&types[second].family==F_START_ERROR) return VC_START_RESULT;
    }
    vc_reject_type(t);
    return 0;
}
/* Largest valid reason bit. Every wait adds exactly one level of
   execution_failed(...) around the producer's original failure. */
static unsigned vc_levels(Type t) {
    int shape=vc_shape(t);
    if(shape!=VC_WAIT_RESULT && shape!=VC_NESTED) return 0;
    while(types[types[t].first].family==F_RESULT) t=types[t].first;
    if(!vc_wait_result(t)) return 0;
    Type reason=types[t].second;
    unsigned levels=0;
    while(types[reason].family==F_TASK_REASON) {
        ++levels;
        reason=types[reason].first;
    }
    core_require(levels>0 && levels<32);
    return 1u<<levels;
}
/* VT_TYPE retains its low byte for the serial report. Two private bytes
   delimit the choice bits after all success wrappers. In particular,
   ok(err(...)) and ok(none) cannot be distinguished by the bit alone. */
enum { VC_STATE_TAG=18, VC_READER_TAG=19 };
static int vc_state_layout(Type t) {
    int prefix=0;
    while(types[t].family==F_RESULT) { prefix++; t=types[t].first; }
    if(!vc_report_state(t)) return 0;
    int end=prefix;
    while(types[t].family==F_OPTION||types[t].family==F_OBSERVATION) {
        end++;
        t=types[t].first;
    }
    if(end>=64) om_fail("E_RV_DEPTH","작업 결과의 상태 표시가 한 단어에 들어가지 않습니다.");
    return VC_STATE_TAG|(prefix<<8)|(end<<16);
}
static void vc_load_tag(RvEmit *e,int tag) {
    if(tag>255) rv_li(e,T0,(unsigned)tag);
    else rv_addi(e,T0,0,tag);
}
static int vc_tag(Type t) {
    int shape=vc_shape(t);
    if(shape==VC_REPORT) return 15;
    int state=vc_state_layout(t);
    if(state) return state;
    if(vl_result(t)) return VL_TAG;
    if(vr_result(t)) return VR_TAG;
    if(shape==VC_PLAIN) return rv_type(t);
    Type inner=types[t].first;
    while(types[inner].family==F_RESULT) inner=types[inner].first;
    if(vf_capability(inner)) return VC_READER_TAG;
    if(inner==TY_TEXT) return ST_TEXT;
    if(inner==TY_BOOLEAN||inner==TY_LOGIC) return rv_type(inner);
    if(bit_width(inner)) return 127+bit_width(inner);
    return fixed_unsigned(inner)?RV_URESULT:RV_RESULT;
}

/* At the root a task may forward a start failure or an integer error
   through one or more task_reason layers. Neither is a text symbol. */
enum { VS_SYMBOL,VS_START_ERROR,VS_NUMBER };
static int vs_leaf(Type t) {
    if(types[t].family!=F_RESULT) return VS_SYMBOL;
    while(types[types[t].first].family==F_RESULT) t=types[t].first;
    t=types[t].second;
    if(types[t].family==F_START_ERROR) return VS_SYMBOL;
    while(types[t].family==F_TASK_REASON) t=types[t].first;
    return types[t].family==F_START_ERROR?VS_START_ERROR:t==TY_INTEGER?VS_NUMBER:VS_SYMBOL;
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
/* A suspended function keeps endpoints, tickets, issue lists and items.
   The verified stack types include previously evaluated arguments. An
   ordinary call saves its prefix to memory, an ECALL leaves x28..x31 live. */
static int vc_reference(Type t) {
    if(types[t].family==F_RESULT)
        return vc_reference(types[t].first)||vc_reference(types[t].second);
    if(types[t].family==F_OPTION) return vc_reference(types[t].first);
    return channel_end(types[t].family)||types[t].family==F_TASK||
           types[t].family==F_ISSUE||vi_list(t)||vl_list(t);
}
static int vc_arguments(CoreInst *i) {
    if(vl_site(i)) return vl_arguments(i);
    if(vf_site(i)) return i->op==IR_BINARY?2:file_input_count(i->op);
    if(vi_inspect(i)) return i->op==IR_BINARY?2:1;
    if(i->op==IR_WAIT||i->op==IR_CANCEL) return 1;
    if(i->op==IR_CALL) return i->b;
    if(vc_spawn_op(i->op)) return i->b+i->c;
    return i->c<=CH_DIRECT?0:i->c==CH_SEND?2:1;
}
/* High words always live in the frame, even when the low word is in a
   register. Use the same offsets as field extraction and function calls. */
static unsigned vc_refs(VirtIO *io,Type t) {
    return vr_payload(io,t).refs|(unsigned)vc_reference(t);
}
static void vc_keep(VirtIO *io,CoreFunction *f,unsigned refs,int pos,int reg,
                    uint32_t *regs,unsigned char *slots,int *count) {
    if(refs&1) {
        if(reg) *regs|=UINT32_C(1)<<reg;
        else {
            core_require(*count<254);
            slots[(*count)++]=(unsigned char)pos;
        }
    }
    refs>>=1;
    for(int n=1;refs;refs>>=1,n++) if(refs&1) {
        core_require(*count<254 && io->frames);
        slots[(*count)++]=(unsigned char)vr_slot(io->frames[f-core_functions],pos,n);
    }
}
/* One continuation map per call or service request. A record comparison
   can suspend at each list lane. Other instructions use lane -1. */
static void vc_plan_site(VirtIO *io,CoreFunction *f,RvLayout *l,int pc,int lane,
                         CoreStackType *s,const uint32_t *live,const unsigned char *seq) {
    CoreInst *i=f->code+pc;
    int call=i->op==IR_CALL,base=l->depth[pc]-(lane>=0?2:vc_arguments(i));
    core_require(base>=0 && l->frame>0 && l->frame<=2032);
    unsigned char slots[254];
    int count=0;
    uint32_t regs=0;
    for(int j=0;j<f->slots;j++) {
        if(live && !(live[j/32]&(UINT32_C(1)<<(j%32)))) continue;
        vc_keep(io,f,vc_refs(io,f->locals[j]),1+j,0,&regs,slots,&count);
    }
    if(seq) for(int j=0;j<f->iterators;j++) if(seq[j]) {
        int slot=f->slots+j;
        if(!live || (live[slot/32]&(UINT32_C(1)<<(slot%32))))
            slots[count++]=(unsigned char)(1+slot);
    }
    for(;s;s=s->prev) {
        int j=s->depth-1;
        if(j>=base && lane<0) continue;
        unsigned refs=vc_refs(io,s->type);
        /* Current lists travel in A0/A1. Keep only the unexamined
           lanes of both records live across a suspended comparison. */
        if(j>=base) refs&=~((1u<<(lane+1))-1u);
        vc_keep(io,f,refs,l->entry[0]+j,!call&&j<4?VREG+j:0,&regs,slots,&count);
    }
    /* While a spawn can still collect, keep additional grants alive in
       their original operands. Drop those roots once the child owns them. */
    int kept=count;
    uint32_t before=regs;
    if(vc_spawn_op(i->op)) {
        CoreFunction *child=core_functions+i->a;
        for(int j=0;j<i->b;j++) {
            int slot=i->arg_slots[j];
            if(!vc_reference(child->locals[slot])) continue;
            if(slot<RV_REG_ARGS) before|=UINT32_C(1)<<(A0+slot);
            else if(base+j<4) before|=UINT32_C(1)<<(VREG+base+j);
            else {
                core_require(count<254);
                slots[count++]=(unsigned char)(l->entry[0]+base+j);
            }
        }
    }
    VcRoots *r=om_alloc(sizeof(*r)+(size_t)count);
    r->op=i; r->frame=l->frame; r->count=count; r->after_count=kept;
    memcpy(r->slots,slots,(size_t)count);
    r->before=before; r->after=regs;
    if(vc_spawn_op(i->op)) {
        if(io->tickets && i->op!=IR_CLEANUP) r->after|=UINT32_C(1)<<A0;
    } else if(lane>=0) {
        r->before|=(UINT32_C(1)<<A0)|(UINT32_C(1)<<A1);
    } else if(vl_site(i)) {
        if(i->op!=IR_MAKE_LIST) r->before|=UINT32_C(1)<<A0;
        if(i->op==IR_BINARY && vl_operand(i->b)) r->before|=UINT32_C(1)<<A1;
        if(i->op==IR_PUT || (i->op!=IR_ITER_NEXT && vc_reference(i->type)))
            r->after|=UINT32_C(1)<<A0;
    } else if(!call) {
        if(vc_arguments(i) && !vf_site(i)) r->before|=UINT32_C(1)<<A0;
        if(vc_reference(i->type)) r->after|=UINT32_C(1)<<A0;
    }
    if(io->tail) io->tail->next=r; else io->roots=r;
    io->tail=r;
    io->entries+=call?1:2;
    if(call) return;
    VcSite *site=om_alloc(sizeof(*site));
    site->op=i;
    if(lane>=0) site->list_field=io->words[i->a].lists[lane];
    if(i->op==IR_MAKE_LIST) site->data=l->entry[0]+l->depth[pc]-i->a;
    if(io->last) io->last->next=site; else io->first=site;
    io->last=site;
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
       edges. On budget exhaustion retain all reference-capable locals. */
    CoreFunction copy=*f;
    copy.needed_slots=NULL;
    int words=(f->slots+f->iterators+31)/32;
    size_t cost=(size_t)f->count*(40+sizeof(uint32_t)*words)+1024;
    if(words && cost<=8388608 && cost+8388608<=available_bytes() &&
       !prepare_slot_liveness(&copy,&io->budget,NULL)) copy.needed_slots=NULL;
    unsigned char *seq=NULL;
    if(io->lists && f->iterators) for(int j=0;j<f->count;j++) {
        CoreInst *i=f->code+j;
        if(l->depth[j]>=0 && i->op==IR_ITER_INIT && vl_list(i->type)) {
            if(!seq) seq=om_alloc((size_t)f->iterators);
            seq[i->a]=1;
        }
    }
    Allocation *end=allocations;
    size_t end_bytes=allocated;
    for(int j=0;j<f->count;j++) if(l->depth[j]>=0 && f->code[j].type) {
        CoreInst *i=f->code+j;
        instruction_location(i);
        if(i->op==IR_FILE_MOVE) io->moves=1;
        if(io->files && i->op==IR_CLEANUP) io->ordered_readers=1;
        vc_type(io,i->type);
        if(i->op==IR_CHANNEL && i->c<=CH_DIRECT) {
            int *max=i->c==CH_DIRECT?&io->direct_extra:&io->channel_extra;
            int n=vr_extra(io,i->a);
            if(n>*max) *max=n;
        }
    }
    location(f->source);
    vr_frame(io,f,l,entries);
    if(seq) vl_frame(f,l);
    for(int j=0;j<f->count;j++) {
        if(l->depth[j]<0) continue;
        CoreInst *i=f->code+j;
        instruction_location(i);
        /* IR_MAKE_LIST is also the fixed array constructor. vc_type
           checked its width above. It needs no list service or roots. */
        int array=i->op==IR_MAKE_LIST && types[i->type].family==F_ARRAY;
        if(((i->op==IR_LIST||i->op==IR_MAKE_LIST||i->op==IR_LIST_REPLACE) && !array && !vl_type(i)) ||
           (i->op==IR_BINARY && vi_list(i->a) && i->c!=EX_AT)) vc_reject();
        if(i->op==IR_ITER_INIT && types[i->type].family==F_FILE_CHUNK)
            om_fail("E_VIRT_FILE","이 기기에서는 바이트조각의 길이와 위치 조회를 사용하세요. 조각의 각각 반복은 지원하지 않습니다.");
        if(text_read_instruction(i))
            om_fail("E_VIRT_CHANNEL","이 기기의 글자 기호는 전달하거나 같은지 비교할 수 있습니다. 길이와 위치 조회는 지원하지 않습니다.");
        if(vf_site(i)) {
            if(!io->files) om_fail("E_VIRT_FILE","파일 입력에는 --file-in 시작함수가 필요합니다.");
            if(i->op==IR_FILE_OPEN||i->op==IR_FILE_RECEIVE)
                (void)vc_symbol(io,file_error_code(FILE_NO_SCOPE),1);
            if(i->op==IR_FILE_MOVE) {
                (void)vc_symbol(io,file_error_code(FILE_EXPIRED),1);
                (void)vc_symbol(io,file_error_code(FILE_NOT_OWNER),1);
                (void)vc_symbol(io,file_error_code(FILE_NO_RECEIVER),1);
                (void)vc_symbol(io,file_error_code(FILE_NO_ROOM),1);
            }
            if(i->op==IR_FILE_BYTE||i->op==IR_FILE_CHUNK||i->op==IR_FILE_CHUNK_MAX) {
                if(i->op==IR_FILE_CHUNK_MAX) (void)vc_symbol(io,file_error_code(FILE_BAD_LENGTH),1);
                (void)vc_symbol(io,file_error_code(FILE_EXPIRED),1);
                (void)vc_symbol(io,file_error_code(FILE_BAD_OFFSET),1);
            }
        }
        if(i->op==IR_BINARY && i->c!=EX_AT && vf_private(i->a))
            om_fail("E_VIRT_FILE","기기에서는 읽기표나 인수권 자체를 비교할 수 없습니다.");
        if(i->op==IR_CONST&&i->type==TY_TEXT) (void)vc_symbol(io,i->literal->text,1);
        VrWord *record=vr_list_comparison(io,i);
        if(vc_spawn_op(i->op)) {
            CoreFunction *child=core_functions+i->a;
            core_require(child->source && child->params==i->b);
            vc_record_data(io,child->result);
            int shape=vc_shape(child->result);
            if(vc_state_layout(child->result)) io->state_workers=1;
            if(shape!=VC_CHECKED && shape!=VC_WAIT_RESULT && shape!=VC_START_RESULT) vc_reject();
            for(int n=0;n<i->b;n++) {
                Type t=child->locals[n];
                Family kind=types[t].family;
                vc_record_data(io,t);
                if(io->files && (kind==F_FILE_SOURCE||vf_capability(t)||kind==F_FILE_CHUNK)) continue;
                if(rv_checked(t)&&vc_argument_data(t)) continue;
                if(!vc_word(t)&&kind!=F_ARRAY&&kind!=F_TASK&&!channel_end(kind))
                    om_fail("E_VIRT_CHANNEL","가상 기기의 자식 작업에 %s 형식을 그대로 전달할 수 없습니다. 상태 안의 자원이나 묶음은 먼저 대조해 꺼내세요.",type_name(t));
            }
        } else if(!record && !vl_site(i) && !vf_site(i) && !vi_inspect(i) && i->op!=IR_CALL && i->op!=IR_WAIT && i->op!=IR_CANCEL &&
                  (i->op!=IR_CHANNEL || i->c==CH_SENDER || i->c==CH_CODE)) continue;
        const uint32_t *live=copy.needed_slots?copy.needed_slots+(size_t)j*words:NULL;
        if(!record) vc_plan_site(io,f,l,j,-1,entries[j],live,seq);
        else if(io->lists) for(int lane=0;lane<VR_WORDS;lane++)
            if(record->refs&(1u<<lane)) vc_plan_site(io,f,l,j,lane,entries[j],live,seq);
    }
    discard_between(start,bytes,end,end_bytes);
}
/* All record widths are known only after collecting every function.
   Check the whole transfer at the call site, before emitting the monitor. */
static void vc_plan_inputs(RvEmit *e) {
    VirtIO *io=e->boot->tasks->io;
    for(VcRoots *r=io->roots;r;r=r->next) {
        CoreInst *i=r->op;
        int spawn=vc_spawn_op(i->op);
        if((!spawn && i->op!=IR_CALL) || i->b<=RV_REG_ARGS) continue;
        CoreFunction *f=core_functions+i->a;
        RvLayout *target=e->functions+i->a;
        if(target->spawn) continue; /* checked even with extra task words */
        int words=vr_arguments(io,f,NULL);
        if(spawn) {
            target->spawn=om_alloc((size_t)(f->params-RV_REG_ARGS));
            for(int j=RV_REG_ARGS;j<f->params;j++) {
                if(words<VR_ARG_WORDS) target->spawn[j-RV_REG_ARGS]=(unsigned char)words;
                words+=1+rv_checked(f->locals[j]);
            }
        }
        if(words>VR_ARG_WORDS) {
            instruction_location(i);
            om_fail("E_VIRT_RECORD_FRAME","%s 함수의 입력 전달에 %d바이트가 필요합니다. 가상 기기의 한도는 %d바이트입니다.",
                    f->source->name,8*words,8*(int)VR_ARG_WORDS);
        }
        if(words>io->scratch) io->scratch=words;
    }
}
#include "targets/virt/list_code.inc"
static int vc_instruction(RvEmit *e,CoreInst *i,int h) {
    VirtIO *io=e->boot->tasks->io;
    int flags=e->layout->shadow+e->operands;
    rv_addi(e,VC_FUEL,VC_FUEL,-1);
    rv_guard(e,RV_AT_LEAST,VC_FUEL,0,RV_LIMIT);
    VrWord *record=vr_list_comparison(io,i);
    if(record) {
        vl_record_compare(e,i,record,h-2);
        return 1;
    }
    if(io->lists && vl_instruction(e,i,h)) return 1;
    if(vr_instruction(e,i,h)) return 1;
    /* Inspecting an error needs no file access. Guest errors already
       carry a text symbol and have no host OS code. */
    if(i->op==IR_FILE_CODE) return 1;
    if(i->op==IR_FILE_OS_CODE) {
        state_flag(e,flags+h-1,variants[V_NONE].side);
        rv_set(e,h-1,0);
        return 1;
    }
    if(io->files && i->op==IR_CHUNK_LENGTH) {
        rv_get(e,T0,h-1);
        vr_slice(e,T0,0,VF_LENGTH,0);
        rv_set(e,h-1,T0);
        return 1;
    }
    if(i->op==IR_CONST && i->type==TY_TEXT) {
        rv_li(e,T0,(unsigned)vc_symbol(io,i->literal->text,0));
        rv_set(e,h,T0);
        return 1;
    }
    if(i->op==IR_PROPAGATE) {
        rv_ld(e,12,flags+h-1);
        int nested=rv_checked(types[i->type].first)||rv_checked(types[i->type].second);
        if(nested) rv_i(e,19,T0,7,12,1);
        RV_OVER(RV_SAME,nested?T0:12,0,
            vr_propagate(e,types[i->type].second,e->operands+h-1);
            rv_get(e,A0,h-1); rv_epilogue(e));
        if(rv_checked(types[i->type].first)) {
            rv_i(e,19,T0,5,12,1);
            rv_sd(e,T0,flags+h-1);
        }
        return 1;
    }
    if(i->op==IR_CANCELLED||i->op==IR_CHILD_FAILED) {
        rv_get(e,T0,h-1);
        rv_addi(e,T0,T0,i->op==IR_CANCELLED?-STOP_CANCELLED:-STOP_CHILD);
        rv_i(e,19,T0,3,T0,1);
        rv_set(e,h-1,T0);
        return 1;
    }
    if(i->op==IR_CALL) {
        vr_arguments_out(e,i,h-i->b);
        rv_call_rule(e,i,h);
        vr_exchange(e,i->type,e->operands+h-i->b,0,0);
        vc_record(e,i,e->resume);
        return 1;
    }
    int base;
    if(vc_spawn_op(i->op)) {
        base=h-vc_arguments(i);
        vr_arguments_out(e,i,base);
        for(int j=0;j<i->b;j++) {
            int slot=i->arg_slots[j];
            if(slot<RV_REG_ARGS)
                rv_emit_argument(e,base+j,rv_arg_registers(e->functions+i->a,slot));
            else vr_spawn_input(e,core_functions+i->a,slot,base+j);
        }
        if(i->c) rv_get(e,VC_OFFER,h-1);
    } else if(i->op==IR_WAIT||i->op==IR_CANCEL) {
        base=h-1;
        rv_get(e,A0,base);
    } else if(i->op==IR_CHANNEL||vi_inspect(i)||vf_site(i)) {
        /* Receiver and sender carry the same index. Access rights live in
           the monitor. Error codes already use their text symbol numbers. */
        if(i->op==IR_CHANNEL && (i->c==CH_SENDER||i->c==CH_CODE)) return 1;
        int argc=vc_arguments(i);
        base=h-argc;
        if(i->op==IR_CHANNEL && i->c==CH_SEND) {
            Type item=types[i->a].first;
            vr_exchange(e,item,e->operands+base+1,0,1);
            /* Register 12 survives a parked send. Reserve bit zero for
               the receiver's outer result. Never read a plain value's
               uninitialized shadow in a mixed program. */
            if(io->channel_choices) {
                if(types[item].family==F_OPTION) {
                    rv_ld(e,12,flags+base+1);
                    rv_i(e,19,12,1,12,1);
                } else rv_addi(e,12,0,0);
            }
        }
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
    vr_exchange(e,i->type,e->operands+base,0,0);
    return 1;
}
static void vc_range(RvEmit *e,CoreInst *i,int h) {
    if(!state_legacy(i->type) || (i->op!=IR_BINARY && i->op!=IR_UNARY)) return;
    int k=h-(i->op==IR_BINARY?2:1);
    rv_ld(e,T0,e->layout->shadow+e->operands+k);
    RV_OVER(RV_SAME,T0,0,rv_set(e,k,0));
}
