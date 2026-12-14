/* The OBC writer never receives pointers into the source compiler.
   Only the isolated checker VM constructs its table of record values. */
static int wire_entry=-1,header_entry=-1;
static void prepare_writer(void) {
    if(legacy_module_missing("실행기록")) return;
    int entry=find_callable("실행기록::직렬화");
    int header=find_callable("실행기록::머리");
    Type bytes=compound_type(F_LIST,TY_INTEGER,0);
    Type reply=compound_type(F_RESULT,bytes,TY_TEXT);
    contract_require(functions[entry].params==1);
    Type cells=functions[entry].inputs[0]->declared;
    contract_require(types[cells].family==F_LIST);
    source_record(types[cells].first,4,(const char*[]){"form","value","width","same"},
                  (Type[]){TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_BOOLEAN});
    signature(entry,1,&cells,reply);
    signature(header,7,(Type[]){TY_INTEGER,TY_INTEGER,TY_BOOLEAN,TY_INTEGER,
                                TY_BOOLEAN,TY_BOOLEAN,TY_INTEGER},reply);
    fold_require_pure((int[]){entry,header},2);
    wire_entry=entry;
    header_entry=header;
}
int om_wire_ready(void) { return wire_entry>=0; }
static int wire_reply(Value reply,unsigned char *bytes,int capacity) {
    if(reply.tag!=V_OK) om_fail("E_WRITER","실행 기록기가 요청을 거절했습니다.");
    Value list=unwrap(reply);
    if(!list.length||list.length>(unsigned)capacity) om_fail("E_WRITER","기록 길이를 확인하세요.");
    for(unsigned i=0;i<list.length;i++) {
        unsigned n;
        Value v=list.storage->items[i];
        if(v.type!=TY_INTEGER||!num_bounded_unsigned(v.number,255,&n))
            om_fail("E_WRITER","바이트 값의 범위가 올바르지 않습니다.");
        bytes[i]=(unsigned char)n;
    }
    return (int)list.length;
}
int om_wire_header(int version,int machine,int tasks,int scope,int replaceable,int arrays,int text,
                   unsigned char *bytes,int capacity) {
    contract_require(header_entry>=0);
    Value args[]={natural(version),natural(machine),truth(tasks),natural(scope),
                  truth(replaceable),truth(arrays),natural(text)};
    const int slots[]={0,1,2,3,4,5,6};
    steps=0; obc_dispatches=0;
    int size=wire_reply(run_core_args(header_entry,args,slots),bytes,capacity);
    release_since(gc_base,gc_base_bytes);
    return size;
}
int om_wire_write(const OmWireCell *cells,int count,unsigned char *bytes,int capacity) {
    contract_require(wire_entry>=0&&count>0&&count<=OM_WIRE_BATCH);
    Type list=functions[wire_entry].inputs[0]->declared;
    Value arg={.type=list,.storage=list_storage(count,count)};
    GcRoot keep;
    gc_push(&keep,&arg,1);
    for(int i=0;i<count;i++) {
        const OmWireCell *c=cells+i;
        Value row={.type=types[list].first,.length=4,.storage=list_storage(4,4)};
        Value *p=row.storage->items;
        p[0]=natural(c->form);
        p[1]=(Value){.type=TY_INTEGER,.number=bit_number(c->value)};
        p[2]=natural(c->width);
        p[3]=truth(c->same);
        row.storage->used=4;
        arg.storage->items[i]=row;
        arg.storage->used=++arg.length;
    }
    int size=wire_reply(fold_call(wire_entry,&arg),bytes,capacity);
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return size;
}
