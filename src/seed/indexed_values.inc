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
static Value text_byte_at(Type option,Value text,Value index) {
    unsigned size=text_bytes(text),offset=zero_offset(size,index);
    if(offset==size) return (Value){.type=option,.tag=V_NONE};
    unsigned byte=(unsigned char)text.text[offset];
    return some_item(option,(Value){.type=TY_INTEGER,.number={.word=1,.sign=byte!=0,.n=byte,.d=1}});
}
static Value array_value(ArrayOp op,Type t,Value a,unsigned offset) {
    if(op==ARR_LENGTH) return (Value){.type=t,.number={.word=1,.sign=a.length!=0,.n=a.length,.d=1}};
    if(op==ARR_GET||(op==ARR_AT&&offset<a.length)) {
        Value item=indexed_item(a,offset,'A');
        return op==ARR_GET?item:some_item(t,item);
    }
    if(op==ARR_TO) { a.type=t; return a; }
    if(op==ARR_FROM&&a.length==types[types[t].first].array_length) {
        a.type=types[t].first; return some_item(t,a);
    }
    return (Value){.type=t,.tag=V_NONE};
}
