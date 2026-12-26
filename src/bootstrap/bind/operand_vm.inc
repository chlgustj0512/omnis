/* Validate the ABI before either program is allowed to run. A checker
   explicitly selected from before this module may use the original codec. */
static int symbols_fn=-1,values_fn=-1;
static void operand_expect(int ok) {
    if(!ok) om_fail("E_OPERAND","연산자 또는 상수 기록 규칙이 잘못되었습니다.");
}
static void prepare_operands(void) {
    if(legacy_module_missing("피연산자")) return;
    contract_require(om_instructions_ready());
    /* Previous compilers call 연산순서 while rebuilding this source.
       The current reader requires the entire table, including new entries. */
    int a=find_callable("피연산자::전체연산순서"),b=find_callable("피연산자::값기록");
    Type ops=functions[a].result,values=functions[b].result;
    contract_require(types[ops].family==F_LIST && types[values].family==F_LIST);
    source_record(types[ops].first,3,(const char*[]){"symbol","unary","binary"},
                  (Type[]){TY_TEXT,TY_BOOLEAN,TY_BOOLEAN});
    source_record(types[values].first,2,(const char*[]){"form","limit"},(Type[]){TY_TEXT,TY_INTEGER});
    signature(a,0,NULL,ops);
    signature(b,0,NULL,values);
    fold_require_pure((int[]){a,b},2);
    symbols_fn=a;values_fn=b;
}
int om_operands_ready(void) { return symbols_fn>=0; }
void om_operand_plans(const char *const *names,int count,OmPrimitive *ops,OmValuePlan *values) {
    static const char *const tags[]={"integer","rational","boolean","text","logic","bits"};
    _Static_assert(sizeof(tags)/sizeof(*tags)==OM_BITS+1,"literal forms");
    operand_expect(om_operands_ready() && count>0);
    Value table=fold_call(symbols_fn,NULL);
    operand_expect(table.length==(unsigned)count);
    for(int p=0;p<count;++p) {
        Value *v=table.storage->items[p].storage->items;
        operand_expect(equal(v[0].text,names[p]));
        int mask=v[1].boolean+2*v[2].boolean;
        operand_expect(mask>0 && mask<=3);
        ops[p]=(OmPrimitive){p,mask};
    }
    release_since(gc_base,gc_base_bytes);
    table=fold_call(values_fn,NULL);
    operand_expect(table.length==OM_VALUE_PLANS);
    for(int p=0;p<OM_VALUE_PLANS;++p) {
        Value *v=table.storage->items[p].storage->items;
        int tag=0;
        while(tag<=OM_BITS && !equal(tags[tag],v[0].text)) ++tag;
        unsigned limit=0;
        operand_expect(tag<=OM_BITS && num_bounded_unsigned(v[1].number,1048576,&limit) && limit>0);
        values[p]=(OmValuePlan){(enum OmValueForm)tag,(int)limit};
    }
    release_since(gc_base,gc_base_bytes);
}
