/* Resolve every ordinal before changing the first expression. A replacement
   with an integer removes a read, but never shifts another original target. */
typedef struct {
    Expr *read;
    Node *site,*old;
    const char *mode,*value;
} ReadChange;
#include "find_reads.inc"

static Node *read_address(const wchar_t *arg,Node *prior,int batch) {
    if(batch && !wcscmp(arg,L"=")) {
        if(!prior) om_fail("E_ARGUMENT","첫 요청에는 고정 ID를 모두 적어 주세요.");
        return prior;
    }
    return impact_target(utf8(arg));
}
static int standalone_read_changes(int argc,wchar_t **argv,int write,int single,int members) {
    atexit(cleanup);
    int stats=!single && !write && !wcscmp(argv[argc-1],L"--stats");
    int fields=argc-5-stats;
    if(members && fields<7) om_fail("E_ARGUMENT","원본, 판본, 후보와 한 곳 이상의 입력 또는 칸 조건을 지정하세요.");
    if(!members && (fields<5 || fields%5)) om_fail("E_ARGUMENT","한 변경에 문장ID, 순번, 기존ID, 방식, 새 값이 필요합니다.");
    int count=fields/5;
    if(members) {
        count=1;
        for(int i=5;i<argc-stats;++i) if(!wcscmp(argv[i],L"--and")) ++count;
    }
    const char *file=utf8(argv[2]),*candidate=utf8(argv[4]);
    ReadChange *edits=om_alloc((size_t)count*sizeof(*edits));
    if(!members) for(int i=0;i<count;++i) {
        const char *mode=utf8(argv[8+i*5]);
        if(!equal(mode,"ref") && !equal(mode,"int"))
            om_fail("E_ARGUMENT","연결은 ref, 정수 고정은 int로 지정하세요.");
        edits[i].mode=mode;
        edits[i].value=utf8(argv[9+i*5]);
    }
    tool_document_location(file);
    open_standalone_checker(NULL,NULL);
    WordEntry *shared[MAX_NODES]={0};
    edit_words=shared;
    (void)edit_base(file,utf8(argv[3]));
    unsigned original_reads=word_reads,original_reuses=word_reuses;
    int start=5;
    for(int i=0;i<count;++i) {
        ReadChange *e=edits+i;
        if(members) {
            int end=start;
            while(end<argc-stats && wcscmp(argv[end],L"--and")) ++end;
            tool_document_location(file);
            find_supplied(NULL,end-start,argv+start,0,e,i+1);
            start=end+1;
        } else {
            wchar_t **args=argv+5+5*i;
            e->site=read_address(args[0],i?edits[i-1].site:NULL,!single);
            e->old=read_address(args[2],i?edits[i-1].old:NULL,!single);
            location(e->site);
            e->read=checked_value_read(e->site,utf8(args[1]),e->old);
        }
        for(int j=0;j<i;++j) if(edits[j].read==e->read)
            om_fail("E_PATCH","같은 읽기 위치에 두 변경을 지정할 수 없습니다.");
    }
    for(int i=0;i<count;++i) {
        ReadChange *e=edits+i;
        location(e->site);
        if(equal(e->mode,"ref")) put_reference(e->read,e->old,impact_target(e->value));
        else put_read_integer(e->read,e->value);
    }
    tool_document_location(file);
    if(write) {
        int rc=commit_edit(candidate);
        edit_words=NULL;
        return rc;
    }
    const char *expected=verified_edit(file);
    edit_words=NULL;
    tool_document_location(candidate);
    size_t size=0;
    const char *actual=read_file_bytes(candidate,ONS_LIMIT,&size);
    if(size!=strlen(expected) || memcmp(actual,expected,size))
        om_fail("E_EDIT_MISMATCH","후보가 요청한 변경 전체와 일치하지 않습니다.");
    Buffer out={0};
    if(single) { append(&out,"{\"verified\":"); json_string(&out,edits[0].mode); }
    else {
        append(&out,"{\"verified\":true");
        write_flow_index(&out,"count",count);
    }
    if(stats) {
        write_flow_index(&out,"baseWordReads",(int)original_reads);
        write_flow_index(&out,"candidateWordReads",(int)(word_reads-original_reads));
        write_flow_index(&out,"candidateWordReuses",(int)(word_reuses-original_reuses));
    }
    append(&out,",\"revision\":"); json_string(&out,loaded_revision); append(&out,"}");
    if(puts(out.data)==EOF || fflush(stdout)) om_fail("E_IO","검사 결과를 출력할 수 없습니다.");
    return 0;
}
