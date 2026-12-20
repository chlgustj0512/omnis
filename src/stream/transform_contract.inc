/* Used before opening data in both the stream driver and check-driver. */
static int stream_output(Type t) {
    if(t==TY_TEXT||types[t].family==F_FILE_CHUNK) return 1;
    if(!sequence_type(t)) return 0;
    Type item=types[t].first;
    return fixed(item)&&fixed_bits[item]==8;
}
static Type stream_signature(const int *entries,int count) {
    Function *start=&functions[entries[0]],*step=&functions[entries[1]],*end=&functions[entries[2]];
    if(start->params!=count||types[start->result].family!=F_RESULT||types[start->result].second!=TY_TEXT||
       step->params!=3||types[step->result].family!=F_RESULT||types[step->result].second!=TY_TEXT||
       end->params!=1||types[end->result].family!=F_RESULT||types[end->result].first!=TY_TEXT||
       types[end->result].second!=TY_TEXT)
        om_fail("E_STREAM_TYPE","시작과 변환은 오류가 글자인 결과, 완료는 결과<글자,글자>여야 합니다.");
    Type state=types[start->result].first,pair=types[step->result].first;
    if(step->inputs[0]->declared!=state||types[step->inputs[1]->declared].family!=F_FILE_CHUNK||
       step->inputs[2]->declared!=TY_BOOLEAN||end->inputs[0]->declared!=state||
       types[pair].family!=F_RECORD||core_records[pair].count!=2||
       core_records[pair].fields[0]!=state||!stream_output(core_records[pair].fields[1]))
        om_fail("E_STREAM_TYPE","변환 결과에 상태와 출력 두 칸이 필요합니다. 출력은 글자, 파일.바이트조각 또는 무부호정수<8>의 목록·배열을 사용하세요.");
    return core_records[pair].fields[1];
}
