/* The declaration order in the Omnis program assigns the wire opcode.
   The only strings accepted at this boundary are the compiler's own
   instruction names and field names. The caller never receives a VM pointer. */
static int operations_fn=-1,follow_fn=-1;
static void instruction_expect(int ok) {
    if(!ok) om_fail("E_INSTRUCTION","명령 목록, 입력 순서 또는 호출 후보가 올바르지 않습니다.");
}
static void prepare_instructions(void) {
    if(legacy_module_missing("명령배치")) return;
    contract_require(om_layout_ready());
    /* Earlier approved compilers call 기록순서 for the original 47 rows. */
    int a=find_callable("명령배치::전체기록순서");
    int b=find_callable("명령배치::다음호출");
    Type ops=functions[a].result;
    contract_require(types[ops].family==F_LIST);
    source_record(types[ops].first,2,(const char*[]){"operation","operands"},
                  (Type[]){TY_TEXT,compound_type(F_LIST,TY_TEXT,0)});
    signature(a,0,NULL,ops);
    Type edges=layout_row_type(b,1,2);
    source_record(edges,2,(const char*[]){"target","queued"},(Type[]){TY_INTEGER,TY_BOOLEAN});
    Type ints=compound_type(F_LIST,TY_INTEGER,0);
    signature(b,2,(Type[]){TY_INTEGER,compound_type(F_LIST,edges,0)},compound_type(F_RESULT,ints,TY_TEXT));
    fold_require_pure((int[]){a,b},2);
    operations_fn=a;follow_fn=b;
}
int om_instructions_ready(void) { return operations_fn>=0; }
/* Check every recipe before following roots, including operations this
   program never emits. The byte reader still validates the actual payload. */
static const OmOperation instruction_fields[OBC_STORED_COUNT]={
#define NO_FIELDS {0}
#define FIELDS(...) { .count=sizeof((enum OmOperand[]){__VA_ARGS__})/sizeof(enum OmOperand), .operands={__VA_ARGS__} }
#define OM_CODE(op, id, name, feature, fields) [id]=fields,
#define OM_LOCAL(op, name)
#include "../../ir/instructions.inc"
#undef OM_LOCAL
#undef OM_CODE
#undef FIELDS
#undef NO_FIELDS
};
void om_instructions(const char *const *names,int count,OmOperation *out) {
    static const char *const words[]={"a","b","c","function","args","literal","primitive","iterator","offset"};
    _Static_assert(sizeof(words)/sizeof(*words)==OM_OFFSET+1,"operand names");
    instruction_expect(om_instructions_ready() && count==OBC_STORED_COUNT);
    Value operations=fold_call(operations_fn,NULL);
    if(operations.length!=(unsigned)count)
        om_fail("E_INSTRUCTION","명령표에 %d개가 필요합니다. 받은 수는 %u개입니다.",count,(unsigned)operations.length);
    for(int j=0;j<count;j++) {
        Value *fields=operations.storage->items[j].storage->items;
        Value operands=fields[1];
        if(!equal(fields[0].text,names[j]) || !equal(core_names[obc_ops[j]],names[j]))
            om_fail("E_INSTRUCTION","명령표 %d번은 %s여야 합니다.",j,names[j]);
        const OmOperation *expected=&instruction_fields[j];
        if(operands.length!=(unsigned)expected->count)
            om_fail("E_INSTRUCTION","명령표 %d번 %s의 기록 항목은 %d개여야 합니다. 받은 수는 %u개입니다.",
                    j,names[j],expected->count,(unsigned)operands.length);
        OmOperation row={.opcode=j,.count=expected->count};
        for(int k=0;k<row.count;k++) {
            enum OmOperand tag=expected->operands[k];
            instruction_expect((unsigned)tag<=OM_OFFSET);
            if(!equal(operands.storage->items[k].text,words[tag]))
                om_fail("E_INSTRUCTION","명령표 %d번 %s의 %d번째 기록 항목은 %s여야 합니다.",
                        j,names[j],k+1,words[tag]);
            row.operands[k]=tag;
        }
        out[j]=row;
    }
    release_since(gc_base,gc_base_bytes);
}
int om_next_calls(int size,const OmEdge *edges,int count,int *selected) {
    instruction_expect(om_instructions_ready() && size>0 && size<=OM_ORIGIN_LIMIT && count>0 && count<=OM_EDGE_BATCH);
    Value args[]={natural(size),layout_list(functions[follow_fn].inputs[1]->declared,count)};
    GcRoot keep;gc_push(&keep,args,2);
    for(int i=0;i<count;i++) {
        Value *row=layout_row(&args[1],i,2);
        row[0]=natural(edges[i].target);
        row[1]=truth(edges[i].queued);
    }
    Value reply=fold_call(follow_fn,args);
    instruction_expect(reply.tag==V_OK);
    int n=layout_read(unwrap(reply),count,selected);
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return n;
}
