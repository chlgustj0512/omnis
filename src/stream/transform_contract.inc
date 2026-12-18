/* Used before opening data in both the stream driver and check-driver. */
static void stream_signature(const int *entries,int count) {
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
       core_records[pair].fields[0]!=state||core_records[pair].fields[1]!=TY_TEXT)
        om_fail("E_STREAM_TYPE","변환(상태,파일.바이트조각,판정)은 상태와 글자 두 칸의 묶음을 돌려주세요.");
}
