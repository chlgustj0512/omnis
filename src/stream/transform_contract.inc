/* Used before opening data in both the stream driver and check-driver. */
static int stream_output(Type t) {
    if(t==TY_TEXT||types[t].family==F_FILE_CHUNK) return 1;
    if(!sequence_type(t)) return 0;
    Type item=types[t].first;
    return fixed(item)&&fixed_bits[item]==8;
}
/* The same command form and output rule serve the host and check-driver.
   A returned error is never data, even when both alternatives are text. */
static int stream_result_form(DriverKind kind,const wchar_t *marker) {
    return stream_driver(kind)&&!wcscmp(marker,L"--result");
}
static char stream_separator(DriverKind kind,const wchar_t *marker) {
#ifdef OMNIS_ROW_REVIEW
    if(stream_driver(kind)) {
        if(!wcscmp(marker,L"--csv")) return ',';
        if(!wcscmp(marker,L"--tsv")) return '\t';
    }
#else
    (void)kind; (void)marker;
#endif
    return 0;
}
/* Two slots always belong to carried state and the final flag. */
enum { STREAM_INPUTS=MAX_PARAMS-2 };
static Type stream_signature(const int *entries,int count,int sources,int rows,int *selective) {
    /* Both parsers reserve zero for --result. A missing --read-file or
       an explicit --stream-inputs 0 is rejected before signature checking. */
    Function *start=&functions[entries[0]];
    if(!sources) {
        *selective=0;
        Type t=start->result;
        if(types[t].family==F_RESULT) t=types[t].first;
        if(start->params!=count)
            om_fail("E_STREAM_TYPE","결과 함수의 입력 수가 다릅니다. 필요 %d개, 지정 %d개.",start->params,count);
        if(!stream_output(t))
            om_fail("E_STREAM_TYPE","글자 또는 무부호정수<8>의 목록·배열을 직접 반환하거나 성공 값으로 돌려주세요.");
        return t;
    }
    if(sources<1||sources>STREAM_INPUTS)
        om_fail("E_ARGUMENT","변환 원본 수를 확인하세요 (1~%d).",STREAM_INPUTS);
    Function *step=&functions[entries[1]],*end=&functions[entries[2]];
    if(!rows&&step->params!=sources+2)
        om_fail("E_STREAM_TYPE","원본 %d개에는 상태, 원본별 조각, 끝 여부까지 입력 %d개가 필요합니다. 변환 함수의 입력은 %d개입니다.",
                sources,sources+2,step->params);
    if(start->params!=count+rows||types[start->result].family!=F_RESULT||types[start->result].second!=TY_TEXT||
       types[step->result].family!=F_RESULT||types[step->result].second!=TY_TEXT||
       end->params!=1||types[end->result].family!=F_RESULT||(!rows&&types[end->result].first!=TY_TEXT)||
       types[end->result].second!=TY_TEXT)
        om_fail("E_STREAM_TYPE",rows?
                "표 시작과 처리는 오류가 글자인 결과, 완료는 상태 하나를 받아 오류가 글자인 결과를 돌려주세요.":
                "시작과 변환은 오류가 글자인 결과, 완료는 결과<글자,글자>여야 합니다.");
    Type state=types[start->result].first,pair=types[step->result].first;
    if(rows) {
        /* The header can emit even when the table contains no data. The
           first field is the only value carried across record boundaries. */
        Type list=start->inputs[0]->declared;
        *selective=0;
        if(sources!=1||types[list].family!=F_LIST||types[list].first!=TY_TEXT||
           step->params!=2||step->inputs[1]->declared!=list||step->result!=start->result||
           types[pair].family!=F_RECORD||core_records[pair].count!=2||
           core_records[pair].fields[0]!=step->inputs[0]->declared||
           end->inputs[0]->declared!=step->inputs[0]->declared||!stream_output(core_records[pair].fields[1]))
            om_fail("E_STREAM_TYPE","시작(열들,...)과 처리(상태,행)는 같은 결과<묶음,글자>를 돌려주세요. 묶음은 상태와 출력 두 칸, 열들과 행은 목록<글자>여야 합니다.");
        /* A row handler sees no synthetic last row. An optional final
           emission uses the same output type and a text summary. */
        Type output=core_records[pair].fields[1],finish=types[end->result].first;
        if(finish!=TY_TEXT&&(types[finish].family!=F_RECORD||core_records[finish].count!=2||
           core_records[finish].fields[0]!=TY_TEXT||core_records[finish].fields[1]!=output))
            om_fail("E_STREAM_TYPE","표 완료의 성공 값은 요약 글자 또는 요약 글자와 처리 때와 같은 자료형의 출력 두 칸을 가진 묶음이어야 합니다.");
        return output;
    }
    /* Every input slot opts in together. Ordinary chunk callbacks keep
       equal lengths, a common final flag and their original receipts. */
    *selective=sources>1&&types[step->inputs[1]->declared].family==F_OPTION;
    for(int i=1;i<=sources;i++) {
        Type t=step->inputs[i]->declared;
        if(*selective) {
            if(types[t].family!=F_OPTION||types[types[t].first].family!=F_FILE_CHUNK)
                om_fail("E_STREAM_TYPE","원본 %d도 선택<파일.바이트조각>으로 지정하세요.",i);
        } else if(types[t].family!=F_FILE_CHUNK)
            om_fail("E_STREAM_TYPE","원본 %d에 해당하는 변환 함수의 %d번째 입력은 파일.바이트조각이어야 합니다.",i,i+1);
    }
    if(step->inputs[0]->declared!=state||step->inputs[sources+1]->declared!=TY_BOOLEAN||end->inputs[0]->declared!=state||
       types[pair].family!=F_RECORD||core_records[pair].count!=(*selective?3:2)||
       (*selective&&core_records[pair].fields[2]!=TY_INTEGER)||
       core_records[pair].fields[0]!=state||!stream_output(core_records[pair].fields[1]))
        om_fail("E_STREAM_TYPE",*selective?
                "선택 읽기는 상태, 출력, 다음에 읽을 원본 번호(정수) 세 칸이 필요합니다. 상태와 끝 여부도 확인하세요.":
                "변환 결과에 상태와 출력 두 칸이 필요합니다. 출력은 글자, 파일.바이트조각 또는 무부호정수<8>의 목록·배열을 사용하세요.");
    return core_records[pair].fields[1];
}
