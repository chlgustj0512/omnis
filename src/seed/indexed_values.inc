/* Source and bytecode use the same addressing and absence rules. The
   host supplies indexed_item (storage and row observation), text_bytes
   and some_item (variant layout). Never retain a pointer into a list. */
static unsigned list_position(Value list,Value index) {
    unsigned position=0;
    return num_bounded_unsigned(index.number,list.length,&position)?position:0;
}
static Value list_at(Type option,Value list,unsigned position) {
    if(!position) return (Value){.type=option,.tag=V_NONE};
    return some_item(option,indexed_item(list,position-1,'I'));
}
/* List positions start at one. Arrays and UTF-8 bytes start at zero,
   so the first invalid offset is the length, even for an empty value. */
static unsigned zero_offset(unsigned length,Value index) {
    unsigned offset;
    return length&&num_bounded_unsigned(index.number,length-1,&offset)?offset:length;
}
static Value byte_item(Value input,unsigned offset) {
    unsigned byte=(unsigned char)input.text[offset];
    return (Value){.type=TY_INTEGER,.number={.word=1,.sign=byte!=0,.n=byte,.d=1}};
}
static Value bytes_at(Type option,Value input,unsigned size,Value index) {
    unsigned offset=zero_offset(size,index);
    if(offset==size) return (Value){.type=option,.tag=V_NONE};
    return some_item(option,byte_item(input,offset));
}
static Value text_byte_at(Type option,Value text,Value index) {
    return bytes_at(option,text,text_bytes(text),index);
}
static unsigned iteration_count(Value header) {
    if(header.type!=TY_INTEGER) return header.length;
    if(header.number.sign<0) om_fail("E_DOMAIN","반복 횟수는 0 이상이어야 합니다.");
    unsigned count;
    return num_bounded_unsigned(header.number,UINT_MAX,&count)?count:UINT_MAX;
}
static Value each_item(Value collection,unsigned index) {
    if(run_types()[collection.type].family==F_FILE_CHUNK) return byte_item(collection,index);
    return indexed_item(collection,index,'E');
}
/* Array cells can be shared. Chunk bytes have a different layout and
   lifetime. Root even a temporary input while reserving the exact result.
   Charge each block of up to 64 bytes, as for scanning text. */
static Value chunk_list(Type t,Value chunk) {
    Value list={.type=t,.length=chunk.length};
    if(!chunk.length) return list;
#ifdef OMNIS_PACKED_LISTS
    gc_room_for_result(sizeof(ListStorage)+chunk.length*sizeof(int32_t),&chunk,1);
    list.storage=dense_storage(chunk.length,chunk.length,sizeof(int32_t));
#else
    gc_room_for_result(sizeof(ListStorage)+chunk.length*sizeof(Value),&chunk,1);
    list.storage=list_storage(chunk.length,chunk.length);
#endif
    for(unsigned j=0;j<chunk.length;++j) {
        if(!(j%64)) om_tick();
#ifdef OMNIS_PACKED_LISTS
        dense_put(list.storage,j,(unsigned char)chunk.text[j]);
#else
        list.storage->items[j]=byte_item(chunk,j);
#endif
    }
    list.storage->used=chunk.length;
    return list;
}
static Value array_value(ArrayOp op,Type t,Value a,unsigned offset) {
    const TypeInfo *info=run_types();
    if(op==ARR_LENGTH) return (Value){.type=t,.number={.word=1,.sign=a.length!=0,.n=a.length,.d=1}};
    if(op==ARR_GET||(op==ARR_AT&&offset<a.length)) {
        Value item=indexed_item(a,offset,'A');
        return op==ARR_GET?item:some_item(t,item);
    }
    if(op==ARR_TO) {
        if(info[a.type].family==F_FILE_CHUNK) return chunk_list(t,a);
        a.type=t; return a;
    }
    if(op==ARR_FROM&&a.length==info[info[t].first].array_length) {
        a.type=info[t].first; return some_item(t,a);
    }
    return (Value){.type=t,.tag=V_NONE};
}
