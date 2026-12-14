/* An OBC program checks another program while its source is being checked.
   A private runtime instance keeps the two type tables, heaps, diagnostics
   and instruction budgets separate. No source Node or Value crosses the ABI. */
#define OMNIS_LOCAL_VM_EXPORT
#include "local_vm.h"
#define wmain local_unused_driver
#include "../../seed/main.c"
#undef wmain

static int search_entry,layout_entry,compat_entry;
static int candidate_entry,access_entry,slot_entry;
static int evidence_entry,source_entry,join_entry;
static int width_entry,operator_entry;
static int literal_entry,conversion_entry,bit_entry;
static void contract_require(int ok) {
    if(!ok) om_fail("E_BIND_PROFILE","지역 계약 생성기의 함수 규격이나 응답이 올바르지 않습니다.");
}
static Value truth(int b) { return (Value){.type=TY_BOOLEAN,.boolean=!!b}; }
static Value string_arg(const char *s) { return (Value){.type=TY_TEXT,.text=s}; }
static Value natural(unsigned v) {
    return (Value){.type=TY_INTEGER,.number={.sign=v!=0,.word=1,.n=v,.d=1}};
}
static int bounded(Value v,unsigned limit) {
    unsigned out=0;
    contract_require(v.type==TY_INTEGER && num_bounded_unsigned(v.number,limit,&out));
    return (int)out;
}
static void signature(int fn,int count,const Type *inputs,Type result) {
    Function *f=&functions[fn];
    contract_require(f->params==count && f->result==result);
    for(int p=0;p<count;++p) contract_require(f->inputs[p]->declared==inputs[p]);
}
#include "source_vm.inc"
#ifdef OMNIS_PORTABLE
#include "writer_vm.inc"
#include "layout_vm.inc"
#include "instruction_vm.inc"
#include "operand_vm.inc"
#include "profile_vm.inc"
#endif
static void open_contracts(const char *image,int level) {
    size_t length;
    const char *bytes;
#ifdef OMNIS_PORTABLE
    if(!image) {
        tool_document_location("<omnis>/contracts.obc");
        bytes=om_builtin_contracts(&length);
    } else
#endif
    {
        tool_document_location(image);
        bytes=read_file_bytes(image,ONS_LIMIT,&length);
    }
    load_obc(bytes,length);
    search_entry=find_callable("지역계약::찾기");
    layout_entry=find_callable("지역계약::배치");
    compat_entry=find_callable("지역계약::호환");
    Type texts=compound_type(F_LIST,TY_TEXT,0),bools=compound_type(F_LIST,TY_BOOLEAN,0);
    Type ints=compound_type(F_LIST,TY_INTEGER,0),opt=compound_type(F_OPTION,TY_INTEGER,0);
    signature(search_entry,4,(Type[]){texts,bools,TY_TEXT,TY_BOOLEAN},compound_type(F_RESULT,opt,TY_TEXT));
    signature(layout_entry,5,(Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER},
              compound_type(F_RESULT,ints,TY_TEXT));
    signature(compat_entry,3,(Type[]){TY_BOOLEAN,TY_TEXT,TY_TEXT},TY_BOOLEAN);
    if(level>=2) {
        candidate_entry=find_callable("호출계약::후보");
        access_entry=find_callable("호출계약::접근");
        slot_entry=find_callable("호출계약::자리");
        signature(candidate_entry,6,(Type[]){TY_BOOLEAN,TY_INTEGER,TY_INTEGER,TY_TEXT,TY_TEXT,TY_TEXT},TY_BOOLEAN);
        signature(access_entry,6,(Type[]){TY_INTEGER,TY_INTEGER,TY_TEXT,TY_TEXT,TY_TEXT,TY_TEXT},TY_TEXT);
        signature(slot_entry,2,(Type[]){texts,TY_TEXT},opt);
    }
    if(level>=3) {
        evidence_entry=find_callable("문맥계약::탐색");
        source_entry=find_callable("문맥계약::근거");
        join_entry=find_callable("문맥계약::공통원소");
        signature(evidence_entry,3,(Type[]){TY_TEXT,TY_TEXT,TY_BOOLEAN},TY_TEXT);
        signature(source_entry,6,(Type[]){TY_TEXT,TY_TEXT,TY_BOOLEAN,TY_TEXT,TY_TEXT,TY_TEXT},TY_TEXT);
        signature(join_entry,4,(Type[]){TY_BOOLEAN,TY_BOOLEAN,TY_TEXT,TY_TEXT},TY_TEXT);
    }
    if(level>=4) {
        width_entry=find_callable("연산계약::폭전달");
        operator_entry=find_callable("연산계약::결과선택");
        signature(width_entry,2,(Type[]){TY_TEXT,TY_TEXT},TY_BOOLEAN);
        signature(operator_entry,6,(Type[]){TY_TEXT,TY_TEXT,TY_TEXT,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN},TY_TEXT);
    }
    if(level>=5) {
        literal_entry=find_callable("형식추론::상수허용");
        conversion_entry=find_callable("형식추론::정수변환");
        bit_entry=find_callable("형식추론::비트판정");
        signature(literal_entry,4,(Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER,TY_BOOLEAN},TY_BOOLEAN);
        signature(conversion_entry,2,(Type[]){TY_TEXT,TY_TEXT},TY_TEXT);
        signature(bit_entry,7,(Type[]){TY_TEXT,TY_TEXT,TY_INTEGER,TY_TEXT,TY_INTEGER,TY_TEXT,TY_INTEGER},
                  compound_type(F_RESULT,ints,TY_TEXT));
    }
    int entries[]={search_entry,layout_entry,compat_entry,candidate_entry,access_entry,slot_entry,
                   evidence_entry,source_entry,join_entry,width_entry,operator_entry,literal_entry,conversion_entry,bit_entry};
    const int counts[]={0,3,6,9,11,14};
    fold_require_pure(entries,counts[level]);
    if(level==5 && request_source) prepare_source_reader();
#ifdef OMNIS_PORTABLE
    if(level==5 && request_source) { prepare_writer(); prepare_layout(); prepare_instructions(); prepare_operands(); prepare_profile(); }
#endif
    gc_begin();
    atexit(cleanup);
}
void om_local_open(const char *image) { open_contracts(image,1); }
void om_call_open(const char *image) { open_contracts(image,2); }
void om_context_open(const char *image) { open_contracts(image,3); }
void om_operator_open(const char *image) { open_contracts(image,4); }
void om_width_open(const char *image) { open_contracts(image,5); }
int om_source_open(const char *image,int allow_legacy) {
    request_source=allow_legacy?2:1;
    open_contracts(image,5);
    return source_ready;
}
static Value invoke(int fn,Value *args) {
    static const int positions[]={0,1,2,3,4,5,6};
    steps=0; obc_dispatches=0;
    return run_core_args(fn,args,positions);
}
static void finish(void) { release_since(gc_base,gc_base_bytes); }
static int decision(int entry,Value *args,const char *const *choices,int count) {
    const char *answer=invoke(entry,args).text;
    int k=0;
    while(k<count && !equal(answer,choices[k])) ++k;
    contract_require(k<count);
    finish(); return k;
}
enum OmConversion om_fixed_conversion(const char *op,const char *family) {
    static const char *const choices[]={"invalid","literal","checked","target"};
    Value args[]={string_arg(op),string_arg(family)};
    return decision(conversion_entry,args,choices,4);
}
int om_literal_fits(const char *family,int width,int sign,uint64_t magnitude,int beyond_word) {
    Value number={.type=TY_INTEGER,.number=bit_number(magnitude)};
    number.number.sign=magnitude?sign:0;
    Value args[]={string_arg(family),natural(width),number,truth(beyond_word)};
    int ok=invoke(literal_entry,args).boolean;
    finish(); return ok;
}
enum OmBitCheck om_bit_check(const char *op,const char *a,int aw,const char *b,int bw,
                             const char *dst,int dw,int *width,int *checked) {
    Value args[]={string_arg(op),string_arg(a),natural(aw),string_arg(b),natural(bw),string_arg(dst),natural(dw)};
    Value result=invoke(bit_entry,args),payload=unwrap(result);
    enum OmBitCheck state=OM_BIT_OK;
    if(result.tag==V_ERR) {
        if(equal(payload.text,"missing-width")) state=OM_BIT_MISSING_WIDTH;
        else if(equal(payload.text,"concat-width")) state=OM_BIT_CONCAT_WIDTH;
        else { contract_require(equal(payload.text,"invalid-bits")); state=OM_BIT_INVALID; }
    } else {
        contract_require(result.tag==V_OK && payload.length==2);
        *width=bounded(payload.storage->items[0],64);
        *checked=bounded(payload.storage->items[1],1);
        contract_require(*width>0 && (!dw || dw==*width));
    }
    finish(); return state;
}
enum OmContextSearch om_context_search(const char *form,const char *tag,int annotated) {
    static const char *const choices[]={"known","needs","left","elements","pair"};
    Value args[]={string_arg(form),string_arg(tag),truth(annotated)};
    return decision(evidence_entry,args,choices,5);
}
int om_operator_width(const char *source,const char *target) {
    Value args[]={string_arg(source),string_arg(target)};
    int result=invoke(width_entry,args).boolean;
    finish(); return result;
}
enum OmOperatorType om_operator_type(const char *op,const char *left,const char *right,
                                     int same,int unknown,int natural_literal) {
    static const char *const choices[]={"left","checked-left","integer","rational","boolean","logic",
        "bad-sign","fixed-mismatch","fixed-operation","observation-pair","comparison","arithmetic",
        "left-logic","right-logic","left-integer","right-integer"};
    Value args[]={string_arg(op),string_arg(left),string_arg(right),truth(same),truth(unknown),truth(natural_literal)};
    return decision(operator_entry,args,choices,sizeof(choices)/sizeof(choices[0]));
}
enum OmContextSource om_context_source(const char *form,const char *tag,int annotated,
                                       const char *expected,const char *inner,const char *family) {
    static const char *const choices[]={"annotation","expected","siblings","payload","missing",
                                        "option-element","option-list","item-or-collection","collection"};
    Value args[]={string_arg(form),string_arg(tag),truth(annotated),string_arg(expected),string_arg(inner),string_arg(family)};
    return decision(source_entry,args,choices,9);
}
enum OmContextJoin om_context_join(int empty,int same,const char *prior,const char *next) {
    static const char *const choices[]={"next","prior","conflict"};
    Value args[]={truth(empty),truth(same),string_arg(prior),string_arg(next)};
    return decision(join_entry,args,choices,3);
}
int om_local_find(const char *const *keys,const int *writable,int count,const char *key,int writing) {
    Value args[]={{.type=functions[search_entry].inputs[0]->declared},
                  {.type=functions[search_entry].inputs[1]->declared},string_arg(key),truth(writing)};
    for(int k=0;k<count;++k) {
        args[0]=append_list(args[0],string_arg(keys[k]));
        args[1]=append_list(args[1],truth(writable[k]));
    }
    Value result=invoke(search_entry,args),payload=unwrap(result);
    int index=OM_LOCAL_MISSING;
    if(result.tag==V_ERR) {
        contract_require(writing && equal(payload.text,"E_IMMUTABLE"));
        index=OM_LOCAL_IMMUTABLE;
    } else if(payload.tag==V_SOME) {
        int one=bounded(unwrap(payload),(unsigned)count);
        contract_require(one>0); index=one-1;
    } else contract_require(payload.tag==V_NONE);
    finish(); return index;
}
int om_local_layout(int active,int next_slot,int next_flow,int width,int limit,OmLocalLayout *out) {
    Value args[]={natural(active),natural(next_slot),natural(next_flow),natural(width),natural(limit)};
    Value result=invoke(layout_entry,args),v=unwrap(result);
    int state=OM_LAYOUT_OK;
    if(result.tag==V_ERR) {
        if(equal(v.text,"locals")) state=OM_LAYOUT_LOCALS;
        else { contract_require(equal(v.text,"flow")); state=OM_LAYOUT_FLOW; }
    } else {
        contract_require(v.length==4);
        Value *items=v.storage->items;
        *out=(OmLocalLayout){bounded(items[0],(unsigned)limit-1),bounded(items[1],(unsigned)limit),
                             bounded(items[2],(unsigned)limit),bounded(items[3],(unsigned)limit)};
        contract_require(out->slot>=next_slot && out->next_slot>out->slot &&
                         out->flow>=next_flow && out->next_flow>=out->flow &&
                         out->next_flow-out->flow>=width);
    }
    finish(); return state;
}
int om_local_compatible(int same,const char *expected,const char *actual) {
    Value args[]={truth(same),string_arg(expected),string_arg(actual)};
    int result=invoke(compat_entry,args).boolean;
    finish(); return result;
}
/* Identifiers are NFC and nonempty. Empty text denotes an absent module,
   absent declaration ID or an unnamed argument only in this private ABI. */
static Value label(const char *s) { return string_arg(s?s:""); }
int om_members_available(void) { return member_entry>=0; }
int om_fills_available(void) { return required_entry>=0; }
int om_paths_available(void) { return statement_entry>=0; }
int om_path_arms(int three,const char *const *names,int count) {
    contract_require(count>=0 && count<=4);
    Value args[]={truth(three),{.type=functions[arms_entry].inputs[1]->declared}};
    GcRoot keep;
    gc_push(&keep,args,2);
    for(int i=0;i<count;++i) args[1]=append_list(args[1],string_arg(names[i]));
    int answer=bounded(invoke(arms_entry,args),6);
    gc_pop(&keep);
    finish(); return answer;
}
int om_path_loop(const char *mode,const char *evidence,int stops,int leaves,int skips) {
    Value args[]={string_arg(mode),string_arg(evidence),truth(stops),truth(leaves),truth(skips)};
    int answer=bounded(invoke(loop_entry,args),2);
    finish(); return answer;
}
int om_path_statement(int ended,const char *action,int open) {
    static const char *const choices[]={"next","stop","unreachable","invalid"};
    Value args[]={truth(ended),string_arg(action),natural(open)};
    return decision(statement_entry,args,choices,4);
}
/* One-based input places, with immutable constants above the local range.
   Only a verified list of scalar indices leaves the isolated image. */
int om_repeat_links(const int *links,int width,int rounds,int limit,int *out) {
    if(repeat_entry<0) return 0; /* explicit older checker override */
    contract_require(width>0&&width<=32&&rounds>0&&rounds<=128&&limit>=width);
    Value args[]={{.type=functions[repeat_entry].inputs[0]->declared},natural(rounds)};
    GcRoot keep;
    gc_push(&keep,args,2);
    for(int j=0;j<width;++j) {
        contract_require(links[j]>0&&links[j]<=limit);
        args[0]=append_list(args[0],natural(links[j]));
    }
    Value reply=invoke(repeat_entry,args);
    contract_require(reply.tag==V_OK);
    Value result=unwrap(reply);
    contract_require(result.type==args[0].type&&result.length==(unsigned)width&&result.storage);
    for(int j=0;j<width;++j) {
        out[j]=bounded(result.storage->items[j],(unsigned)limit);
        contract_require(out[j]>0);
    }
    gc_pop(&keep);
    finish();
    return 1;
}
int om_repeat_shifts(const int *links,const int64_t *shifts,int width,int rounds,int64_t *out) {
    if(shift_entry<0) return 0; /* explicit legacy override */
    contract_require(width>0&&width<=32&&rounds>0&&rounds<=128);
    Type values=functions[shift_entry].inputs[0]->declared;
    Value args[]={{.type=values},{.type=values},natural(rounds)};
    GcRoot keep;
    gc_push(&keep,args,3);
    for(int j=0;j<width;++j) {
        int64_t shift=shifts[j];
        contract_require(links[j]>0&&shift!=INT64_MIN);
        Value delta={.type=TY_INTEGER,.number={.sign=(shift>0)-(shift<0),.word=1,
                     .n=(uint64_t)(shift<0?-shift:shift),.d=1}};
        args[0]=append_list(args[0],natural(links[j]));
        args[1]=append_list(args[1],delta);
    }
    Value reply=invoke(shift_entry,args);
    contract_require(reply.tag==V_OK);
    Value result=unwrap(reply);
    contract_require(result.type==values&&result.length==(unsigned)width&&result.storage);
    for(int j=0;j<width;++j) {
        Value v=result.storage->items[j];
        uint64_t magnitude=0;
        contract_require(v.type==TY_INTEGER&&num_nonnegative_i64(v.number.sign<0?num_neg(v.number):v.number,&magnitude));
        out[j]=v.number.sign<0?-(int64_t)magnitude:(int64_t)magnitude;
    }
    gc_pop(&keep);
    finish();
    return 1;
}
int om_truth_row(int left,int right,unsigned char out[5]) {
    if(condition_entry<0) return 0; /* explicit legacy checker */
    contract_require(left>=LOGIC_FALSE&&left<=LOGIC_UNKNOWN&&right>=LOGIC_FALSE&&right<=LOGIC_UNKNOWN);
    Value args[]={{.type=TY_LOGIC,.boolean=left},{.type=TY_LOGIC,.boolean=right}};
    Value row=invoke(condition_entry,args);
    contract_require(row.type==functions[condition_entry].result&&row.length==5&&row.storage);
    for(int j=0;j<5;++j) {
        Value value=row.storage->items[j];
        contract_require(value.type==TY_LOGIC&&(unsigned)value.boolean<=LOGIC_UNKNOWN);
        out[j]=(unsigned char)value.boolean;
    }
    finish();
    return 1;
}
int om_truth_read(unsigned mask) {
    if(read_again_entry<0) return -1; /* explicit legacy checker */
    static const char *const words[]={"empty","last","known","split","merged"};
    Value args[]={truth(mask&8),truth(mask&16),truth(mask&1),truth(mask&2),truth(mask&4)};
    return decision(read_again_entry,args,words,5);
}
int om_ticket_class(unsigned mask) {
    static const char *const labels[]={"wait","drop","returned","handoff","mixed","review","refused"};
    if(ticket_class_entry<0) om_fail("E_BIND_PROFILE","표흐름 검사 규칙이 없습니다.");
    Value args[]={truth(mask&1),truth(mask&2),truth(mask&4),truth(mask&8),truth(mask&16),truth(mask&32)};
    return decision(ticket_class_entry,args,labels,7);
}
int om_exit_cause(const char *outcome,const char *origin) {
    static const char *const labels[]={"done","failed","resource","childFailed","explicitCancel","scopeCancel","rootCancel","invalid"};
    Value args[]={string_arg(outcome),string_arg(origin)};
    return decision(exit_cause_entry,args,labels,8);
}
int om_wait_action(int ready,int seen,int owes,int member) {
    static const char *const labels[]={"park","first","again","first-settle","again-settle"};
    Value args[]={truth(ready),truth(seen),truth(owes),truth(member)};
    return decision(wait_action_entry,args,labels,5);
}
int om_effect_context(const char *outer,const char *action) {
    static const char *const labels[]={"current","child","scope","cleanup"};
    Value args[]={string_arg(outer),string_arg(action)};
    return decision(effect_context_entry,args,labels,4);
}
int om_stages_available(void) { return stage_entry>=0; }
int om_stage_decision(const char *mode,int waiting,int pending,int stored) {
    static const char *const labels[]={"empty","earlier","current","reject"};
    Value args[]={string_arg(mode),truth(waiting),truth(pending),truth(stored)};
    return decision(stage_entry,args,labels,4);
}
int om_field_link(const char *outer,const char *link,int selected) {
    static const char *const labels[]={"carry","read","replaced","other"};
    Value args[]={string_arg(outer),string_arg(link),truth(selected)};
    return decision(field_link_entry,args,labels,4);
}
int om_results_available(void) { return leave_entry>=0; }
int om_collections_available(void) { return kept_entry>=0; }
int om_collection_extent(const char *operation,unsigned size,int fixed,unsigned number) {
    Value args[]={string_arg(operation),natural(size),truth(fixed),natural(number)};
    int answer=bounded(invoke(extent_entry,args),2);
    finish(); return answer;
}
int om_replace_plan(unsigned size,int fixed,unsigned position) {
    contract_require(size<INT_MAX);
    Value args[]={natural(size),truth(fixed),natural(position)};
    int answer=bounded(invoke(replace_entry,args),size+1);
    finish(); return answer;
}
int om_kept_result(int extent,int pending,int stored) {
    contract_require(extent>=0 && extent<=2);
    Value args[]={natural((unsigned)extent),truth(pending),truth(stored)};
    int answer=bounded(invoke(kept_entry,args),2);
    finish(); return answer;
}
static Value obligation_word(uint64_t value) {
    return (Value){.type=functions[change_entry].result,.number=bit_number(value)};
}
int om_split_available(void) { return split_entry>=0; }
void om_split_results(const char *mode,uint64_t pending,unsigned start,unsigned width,uint64_t out[3]) {
    contract_require(start<=64 && width<=64-start);
    Value args[]={string_arg(mode),obligation_word(pending),natural(start),natural(width)};
    Value reply=invoke(split_entry,args);
    contract_require(reply.tag==V_OK);
    Value split=unwrap(reply);
    contract_require(split.type==types[functions[split_entry].result].first && split.storage!=NULL);
    for(int j=0;j<3;++j) {
        Value item=split.storage->items[j];
        contract_require(item.type==functions[change_entry].result);
        out[j]=item.number.n;
    }
    finish();
}
uint64_t om_result_change(uint64_t pending,uint64_t slots,int retain) {
    Value args[]={obligation_word(pending),obligation_word(slots),truth(retain)};
    Value changed=invoke(change_entry,args);
    contract_require(changed.type==functions[change_entry].result);
    uint64_t value=changed.number.n;
    finish(); return value;
}
int om_result_leave(const char *action,int tails,int outer,int own,int staged,uint64_t pending,uint64_t leaving) {
    contract_require(tails>=0 && outer>=0);
    Value args[]={string_arg(action),natural(tails),natural(outer),truth(own),truth(staged),
                  obligation_word(pending),obligation_word(leaving)};
    int value=bounded(invoke(leave_entry,args),67);
    finish(); return value;
}
int om_cases_available(void) { return gap_entry>=0; }
int om_case_step(const char *family,const char *arm,int covered,int divided) {
    static const char *const choices[]={"first","second","earlier","wrong-type","bind","overlap"};
    Value args[]={string_arg(family),string_arg(arm),truth(covered),truth(divided)};
    return decision(case_entry,args,choices,6);
}
int om_case_gap(const unsigned char *cells,int count,unsigned char *gap) {
    contract_require(count>0 && count<=MAX_NODES*32+1);
    Value shape={.type=functions[gap_entry].inputs[0]->declared};
    GcRoot keep;
    gc_push(&keep,&shape,1);
    shape.storage=list_storage(count,count);
    for(int i=0;i<count;++i) shape.storage->items[i]=natural(cells[i]);
    shape.storage->used=shape.length=count;
    Value result=invoke(gap_entry,&shape);
    contract_require(result.tag==V_OK);
    Value path=unwrap(result);
    contract_require(path.length<=32);
    int depth=(int)path.length;
    /* On unwind the checker appends outer arms last. Translate once here. */
    for(int i=0;i<depth;++i) {
        int side=bounded(path.storage->items[i],2);
        contract_require(side>0);
        gap[depth-1-i]=(unsigned char)(side-1);
    }
    gc_pop(&keep);
    finish(); return depth;
}
int om_arity_ok(int expected,int supplied) {
    Value args[]={natural(expected),natural(supplied)};
    int valid=invoke(arity_entry,args).boolean;
    contract_require(valid==(expected==supplied));
    finish(); return valid;
}
int om_fill_decision(int input,int named,int used) {
    static const char *const choices[]={"allow","label","duplicate"};
    Value args[]={truth(input),truth(named),truth(used)};
    int answer=decision(fill_entry,args,choices,3);
    contract_require(answer==(!input && !named?OM_FILL_LABEL:used?OM_FILL_DUPLICATE:OM_FILL_ALLOW));
    return answer;
}
/* One response per receiver type and operation, in declaration order. A
   missing slot, repeated index or reordering invalidates the checker. */
int om_required_fields(int copying,const unsigned char *optional,int count,int *slots) {
    contract_require(count>=0 && count<=MAX_NODES);
    Value args[]={truth(copying),{.type=functions[required_entry].inputs[1]->declared}};
    GcRoot keep;
    gc_push(&keep,args,2);
    if(count) {
        args[1].storage=list_storage(count,count);
        for(int i=0;i<count;++i) args[1].storage->items[i]=truth(optional[i]);
        args[1].storage->used=args[1].length=count;
    }
    Value answer=invoke(required_entry,args);
    contract_require(answer.length<=(unsigned)count);
    int n=0;
    for(int i=0;i<count;++i) if(!copying && !optional[i]) {
        contract_require((unsigned)n<answer.length);
        int slot=bounded(answer.storage->items[n],(unsigned)count)-1;
        contract_require(slot==i);
        slots[n++]=slot;
    }
    contract_require((unsigned)n==answer.length);
    gc_pop(&keep);
    finish(); return n;
}
int om_argument_position(int count,const char *side,int ordinal) {
    contract_require(edit_position_entry>=0 && count>=0 && ordinal>=0);
    Value args[]={natural(count),string_arg(side),natural(ordinal)};
    Value result=invoke(edit_position_entry,args);
    int index=-1;
    if(result.tag==V_SOME) {
        index=bounded(unwrap(result),(unsigned)count)-1;
        contract_require(index>=0);
    } else contract_require(result.tag==V_NONE);
    finish(); return index;
}
enum OmArgumentCheck om_argument_check(const char *kind,const char *expected,int matches,int same,int repeated) {
    contract_require(edit_check_entry>=0);
    static const char *const choices[]={"allow","duplicate","expression","type","stale","same"};
    Value args[]={string_arg(kind),string_arg(expected),truth(matches),truth(same),truth(repeated)};
    return decision(edit_check_entry,args,choices,6);
}
int om_pick_member(const char *const *words,const char *const *ids,int count,
                   const char *word,const char *id,int is_input) {
    contract_require(member_entry>=0 && count>=0 && count<=MAX_NODES);
    Type texts=functions[member_entry].inputs[0]->declared;
    Value args[]={{.type=texts},{.type=texts},label(word),label(id),truth(is_input)};
    GcRoot keep;
    gc_push(&keep,args,5);
    for(int k=0;k<2 && count;++k) {
        Value *v=args+k;
        v->storage=list_storage(count,count);
        for(int i=0;i<count;++i) v->storage->items[i]=label(k?ids[i]:words[i]);
        v->storage->used=v->length=count;
    }
    Value result=invoke(member_entry,args);
    int slot=-1;
    if(result.tag==V_SOME) {
        slot=bounded(unwrap(result),(unsigned)count)-1;
        contract_require(slot>=0);
    } else contract_require(result.tag==V_NONE);
    gc_pop(&keep);
    finish(); return slot;
}
int om_call_candidate(int pinned,int from,int to,const char *scope,const char *module,const char *alias) {
    Value args[]={truth(pinned),natural(from),natural(to),label(scope),label(module),label(alias)};
    int matched=invoke(candidate_entry,args).boolean;
    finish(); return matched;
}
int om_call_access(int from,int to,const char *scope,const char *module,const char *alias,const char *visibility) {
    Value args[]={natural(from),natural(to),label(scope),label(module),label(alias),string_arg(visibility)};
    const char *answer=invoke(access_entry,args).text;
    int result=OM_ACCESS_OK;
    if(equal(answer,"import")) result=OM_ACCESS_IMPORT;
    else if(equal(answer,"module")) result=OM_ACCESS_MODULE;
    else contract_require(equal(answer,"allowed"));
    finish(); return result;
}
int om_call_slot(const char *const *keys,int count,const char *key) {
    Value args[]={{.type=functions[slot_entry].inputs[0]->declared},label(key)};
    for(int k=0;k<count;++k) args[0]=append_list(args[0],label(keys[k]));
    Value result=invoke(slot_entry,args);
    int slot=-1;
    if(result.tag==V_SOME) {
        int one=bounded(unwrap(result),(unsigned)count);
        contract_require(one>0);
        slot=one-1;
    } else contract_require(result.tag==V_NONE);
    finish(); return slot;
}
