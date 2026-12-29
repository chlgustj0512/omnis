/* Streaming delimited text. The adapter has only a read grant; programs see
   a header and one immutable list of strings at a time. No output is rendered
   until the callback result and the input close have both been checked. */
enum { ROW_MAX_BYTES=1024*1024, ROW_MAX_COLUMNS=4096 };
typedef struct {
    HANDLE file;
    uint64_t size,fetched,consumed,rows,reads;
    DWORD next,used;
    unsigned char bytes[FILE_CHUNK_LIMIT];
    unsigned limit;
    char separator,*scratch;
#ifdef OMNIS_ROW_REVIEW
    Value field;
    unsigned width;
    BCRYPT_HASH_HANDLE input_hash;
#endif
} RowInput;

/* Instrument only the public image runtime. The legacy seed has no
   review context or usage clock. */
#ifdef OMNIS_ROW_REVIEW
/* One reusable field buffer, rooted with the callback inputs. Grow from
   actual field data, never from the size of the unread file. At these safe
   points the partially decoded row is already in the rooted args array. */
static void row_reserve(RowInput *in,unsigned used,unsigned need) {
    if(need<=in->field.length) return;
    unsigned size=in->field.length?2*in->field.length:64;
    if(size>in->limit) size=in->limit;
    core_require(size>=need);
    if(sizeof(Allocation)+size>available_bytes()) gc_room(sizeof(Allocation)+size);
    char *next=om_alloc(size);
    if(used) memcpy(next,in->scratch,used);
    in->scratch=next;
    in->field=(Value){.type=TY_TEXT,.text=next,.length=size};
}
static void row_after(const RowInput *in,FoldPhase event,const char *phase,Value result) {
    fold_observe(event,in->rows-1);
    if(row_observing) row_review_state(phase,in->rows,in->consumed,result);
}
static void row_location(uint64_t record) {
    tool_document_location("<표 기록>");
    task_run->site.line=record<=INT_MAX?(int)record:0;
}
/* Both table drivers run the header and each decoded record here. Keep
   the record through frame preparation and nested calls, never through
   result handling, publication, or the separate finish call. */
static Value row_call(const RowInput *in,int entry,const Value *args,const int *slots) {
    executing_record=in->rows;
    fold_entry_room(entry,0);
    if(in->rows>1) fold_observe(FOLD_READ,in->rows-1);
    Value result=fold_call_slots(entry,args,slots);
    executing_record=0;
    return result;
}
#else
#define row_reserve(in,used,need) ((void)0)
#define row_after(in,event,phase,result) ((void)0)
#endif

static volatile LONG row_interrupted;
static BOOL WINAPI row_interrupt(DWORD signal) {
    if(signal!=CTRL_C_EVENT&&signal!=CTRL_BREAK_EVENT) return FALSE;
    InterlockedExchange(&row_interrupted,1);
    return TRUE;
}
static void row_continue(void) {
    if(InterlockedCompareExchange(&row_interrupted,0,0))
        om_fail("E_ROWS_CANCELLED","표 처리를 취소했습니다.");
}
static _Noreturn void row_error(RowInput *in,unsigned column,const char *code,const char *why) {
    om_fail(code,"표의 %llu번째 기록, %u번째 열, 읽은 위치 %llu바이트. %s",
            (unsigned long long)(in->rows+1),column,(unsigned long long)in->consumed,why);
}
static int row_byte(RowInput *in) {
    if(in->next==in->used) {
        row_continue();
        uint64_t left=in->size-in->fetched;
        if(!left) return -1;
        DWORD want=left<sizeof(in->bytes)?(DWORD)left:(DWORD)sizeof(in->bytes);
#ifdef OMNIS_ROW_REVIEW
        /* Commit fully consumed buffers before overwriting them. The
           stream driver finishes the last buffer at its logical cursor. */
        if(in->input_hash&&in->used) row_add(in->input_hash,in->bytes,in->used);
#endif
        if(!ReadFile(in->file,in->bytes,want,&in->used,NULL))
            om_fail("E_FILE_READ","표를 읽지 못했습니다 (Win32 %lu).",GetLastError());
        if(!in->used||in->used>want) om_fail("E_FILE_READ","예상한 파일 크기보다 일찍 끝났습니다.");
        in->fetched+=in->used;
        ++in->reads;
        in->next=0;
        row_continue();
    }
    ++in->consumed;
    return in->bytes[in->next++];
}
static void row_finish_cell(RowInput *in,Value *row,unsigned n) {
    if(row->length>=ROW_MAX_COLUMNS)
        row_error(in,row->length+1,"E_ROWS_COLUMNS","열 개수 한도를 넘었습니다.");
    if(n&&!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,in->scratch,(int)n,NULL,0))
        row_error(in,row->length+1,"E_ROWS_UTF8","올바른 UTF-8이 아닙니다.");
#ifdef OMNIS_ROW_REVIEW
    /* A row under construction has a single owner. Its capacity must not
       depend on spare heap space: a larger budget could buy an extra slot
       and leave too little for the next text or callback. Grow the header
       geometrically and allocate subsequent rows to the known width. */
    size_t bytes=n?sizeof(Allocation)+n+1:0;
    unsigned capacity=0;
    if(!row->storage || row->length==row->storage->capacity) {
        capacity=row->length?row->length*2:(in->width?in->width:1);
        if(capacity>ROW_MAX_COLUMNS) capacity=ROW_MAX_COLUMNS;
        bytes+=list_storage_bytes(capacity);
    }
    if(bytes>available_bytes()) gc_room(bytes);
    if(capacity) row->storage=list_clone(*row,capacity,capacity,0);
#endif
    Value text={.type=TY_TEXT,.length=n,.text=n?om_copy(in->scratch,n):""};
#ifdef OMNIS_ROW_REVIEW
    if(row_review.enabled) text.cell=(RowCell){.column=row->length+1,.record=in->rows+1};
    *row=flat_append(*row,text);
#else
    *row=append_list(*row,text);
#endif
}
/* A delimiter or newline inside quotes belongs to the field. The byte limit
   counts separators, both copies of an escaped quote and embedded newlines,
   excluding only an initial BOM and the terminator of the record. */
static int row_next(RowInput *in,Value *row,Type list) {
    enum { INITIAL,PLAIN,QUOTED,AFTER_QUOTE } mode=INITIAL;
    unsigned raw=0,n=0;
#ifdef OMNIS_ROW_REVIEW
    /* Logical records may contain several physical lines. Never blame the
       preceding callback for a failure while decoding the next record. */
    row_location(in->rows+1);
#endif
    row_continue();
    *row=(Value){.type=list};
    int c=row_byte(in);
    if(!in->rows&&c==0xef) {
        /* EF can start another valid character. Replay the prefix if needed. */
        int b=row_byte(in),d=row_byte(in);
        if(b==0xbb&&d==0xbf) c=row_byte(in);
        else {
            if(b<0x80||b>0xbf||d<0x80||d>0xbf)
                row_error(in,1,"E_ROWS_UTF8","첫 글자의 인코딩이 잘못되었습니다.");
            if(in->limit<3) row_error(in,1,"E_ROWS_SIZE","기록의 바이트 한도를 넘었습니다.");
            row_reserve(in,0,3);
            in->scratch[0]=(char)c;in->scratch[1]=(char)b;in->scratch[2]=(char)d;
            raw=n=3;mode=PLAIN;c=row_byte(in);
        }
    }
    if(c<0&&!raw) return 0;
    for(;;c=row_byte(in)) {
        unsigned column=row->length+1;
        if(c<0||((c=='\r'||c=='\n')&&mode!=QUOTED)) {
            if(mode==QUOTED) row_error(in,column,"E_ROWS_QUOTE","닫는 따옴표가 없습니다.");
            if(c=='\r'&&row_byte(in)!='\n')
                row_error(in,column,"E_ROWS_NEWLINE","줄 끝에 LF 또는 CRLF가 필요합니다.");
            row_finish_cell(in,row,n);
            ++in->rows;
#ifdef OMNIS_ROW_REVIEW
            if(in->width&&row->length!=in->width)
                om_fail("E_ROWS_WIDTH","표의 %llu번째 기록에 열 %u개가 필요하지만 %u개입니다.",
                        (unsigned long long)in->rows,in->width,row->length);
            in->width=row->length;
#endif
            return 1;
        }
        if(!c) row_error(in,column,"E_ROWS_NUL","글자에 0바이트가 들어 있습니다.");
        if(++raw>in->limit) row_error(in,column,"E_ROWS_SIZE","기록의 바이트 한도를 넘었습니다.");
        if(mode==QUOTED) {
            if(c=='"') mode=AFTER_QUOTE;
            else { row_reserve(in,n,n+1); in->scratch[n++]=(char)c; }
        } else if(c==in->separator) {
            row_finish_cell(in,row,n);
            mode=INITIAL;n=0;
        } else if(c=='"') {
            if(mode==PLAIN) row_error(in,column,"E_ROWS_QUOTE","열의 중간에 따옴표가 있습니다.");
            if(mode==AFTER_QUOTE) { row_reserve(in,n,n+1); in->scratch[n++]='"'; }
            mode=QUOTED;
        } else {
            if(mode==AFTER_QUOTE) row_error(in,column,"E_ROWS_QUOTE","닫는 따옴표 다음에 구분자가 필요합니다.");
            row_reserve(in,n,n+1);
            in->scratch[n++]=(char)c;
            mode=PLAIN;
        }
    }
}

static unsigned row_limit(const char *s) {
    unsigned value=0;
    for(;*s;++s) {
        if(!digit(*s)||value>ROW_MAX_BYTES/10) om_fail("E_ARGUMENT","기록 크기 한도를 확인하세요.");
        value=value*10+(unsigned)(*s-'0');
    }
    if(!value||value>ROW_MAX_BYTES) om_fail("E_ARGUMENT","기록 크기는 1~1048576바이트로 지정하세요.");
    return value;
}
static Type fold_rows_signature(const int *entries,int count) {
    Function *start=&functions[entries[0]],*step=&functions[entries[1]],*end=&functions[entries[2]];
    Type state=types[start->result].first;
    if(start->params!=count) om_fail("E_FOLD_TYPE","시작 함수는 첫 줄과 지정한 인자를 순서대로 받습니다.");
    Type list=start->inputs[0]->declared;
    if(types[list].family!=F_LIST||types[list].first!=TY_TEXT||types[start->result].family!=F_RESULT||
       step->params!=2||step->inputs[0]->declared!=state||step->inputs[1]->declared!=list||
       step->result!=start->result||end->params!=1||end->inputs[0]->declared!=state||
       types[end->result].family!=F_RESULT||types[end->result].second!=types[start->result].second)
        om_fail("E_FOLD_TYPE","시작(열들,...)과 누적(상태,행)은 같은 결과<상태,오류>, 완료(상태)는 결과<값,오류>가 필요합니다.");
    return list;
}

static int fold_rows(int argc,char **argv,wchar_t **wide_args) {
    if(argc<8||!equal(argv[6],"--read-file"))
        om_fail("E_ARGUMENT","fold-rows 프로그램 시작 누적 완료 --read-file 표파일 [--arg 값 ...]");
    RowInput in={.separator=','};
    int require_ok=0,count=1,positions[MAX_PARAMS]={0},slots[MAX_PARAMS]={0};
    for(int at=8;at<argc;++at) {
        if(equal(argv[at],"--require-ok")&&!require_ok) require_ok=1;
#ifdef OMNIS_ROW_REVIEW
        else if(equal(argv[at],"--review-rows")&&!row_review.enabled&&!fold_usage.enabled) row_review.enabled=1;
        else if(equal(argv[at],"--usage")&&!fold_usage.enabled&&!row_review.enabled) fold_measure();
#endif
        else if(equal(argv[at],"--tsv")&&in.separator==',') in.separator='\t';
        else if(equal(argv[at],"--row-bytes")&&!in.limit&&at+1<argc) in.limit=row_limit(argv[++at]);
        else if(equal(argv[at],"--arg")&&at+1<argc&&count<MAX_PARAMS) positions[count++]=++at;
        else om_fail("E_ARGUMENT","표 누적 옵션, 값의 수 또는 중복 여부를 확인하세요.");
    }
    if(!in.limit) in.limit=ROW_MAX_BYTES;
    tool_document_location(argv[2]);
    size_t bytes; int package=0;
    char *program=read_file_bytes(argv[2],ONS_LIMIT,&bytes);
    if(obc_input(argv[2],program,bytes)) load_obc(program,bytes);
    else { check_text_document(source_text(program,bytes),&package);compile_core(-1); }
    int entries[]={find_callable(argv[3]),find_callable(argv[4]),find_callable(argv[5])};
    Function *start=&functions[entries[0]],*end=&functions[entries[2]];
    Type list=fold_rows_signature(entries,count);
    fold_require_pure(entries,3);
    Expr *literals[MAX_PARAMS]={0};
    for(int j=1;j<count;++j) {
        slots[j]=j;
        literals[j]=entry_data(argv[positions[j]],start->inputs[j]->declared);
    }
    if(atexit(file_exit_grants)) om_fail("E_FILE_GRANT","파일 종료 처리를 준비할 수 없습니다.");
    in.file=file_open_grant(0,wide_args[7],FILE_SHARE_READ);
    LARGE_INTEGER length;
    if(!GetFileSizeEx(in.file,&length)||length.QuadPart<0)
        om_fail("E_FILE_GRANT","표 입력에는 크기가 있는 일반 파일을 지정하세요.");
    in.size=(uint64_t)length.QuadPart;
#ifndef OMNIS_ROW_REVIEW
    in.scratch=om_alloc(in.size<in.limit?(size_t)in.size:in.limit);
#endif
    int handles_cancel=SetConsoleCtrlHandler(row_interrupt,TRUE);
    Value args[MAX_PARAMS]={0};
    prepare_entry(entries[0],1,args,literals);
    GcRoot keep;gc_push(&keep,args,MAX_PARAMS);
#ifdef OMNIS_ROW_REVIEW
    GcRoot field;gc_push(&field,&in.field,1);
#endif
    fold_observe(FOLD_BEGIN,0);
    if(!row_next(&in,args,list)) om_fail("E_ROWS_HEADER","표의 첫 줄이 필요합니다.");
    unsigned width=args[0].length;
    const char *phase="start";
#ifdef OMNIS_ROW_REVIEW
    if(row_review.enabled) row_review_start(argv,positions,args,count);
    Value result=row_call(&in,entries[0],args,slots);
#else
    Value result=fold_call_slots(entries[0],args,slots);
#endif
    row_after(&in,FOLD_START,phase,result);
    memset(args+1,0,(MAX_PARAMS-1)*sizeof(Value));
    while(result.tag==V_OK) {
        args[0]=unwrap(result);
        args[1]=(Value){0};
        fold_observe(FOLD_BEGIN,in.rows-1);
        gc_safe();
        if(!row_next(&in,args+1,list)) {
            phase="finish";
#ifdef OMNIS_ROW_REVIEW
            fold_entry_room(entries[2],0);
#endif
            result=fold_call(entries[2],args);
            row_after(&in,FOLD_FINISH,phase,result);
            break;
        }
#ifdef OMNIS_ROW_REVIEW
        phase="step";
        result=row_call(&in,entries[1],args,(int[]){0,1});
#else
        if(args[1].length!=width)
            om_fail("E_ROWS_WIDTH","표의 %llu번째 기록에 열 %u개가 필요하지만 %u개입니다.",
                    (unsigned long long)in.rows,width,args[1].length);
        phase="step";
        fold_observe(FOLD_READ,in.rows-1);
        result=fold_call(entries[1],args);
#endif
        row_after(&in,FOLD_STEP,phase,result);
    }
#ifdef OMNIS_ROW_REVIEW
    if(row_observing) row_review_end();
    gc_pop(&field);
#endif
    core_require(result.tag==V_OK||result.tag==V_ERR);
    if(result.tag==V_ERR) result.type=end->result;
    gc_pop(&keep);
    fold_collect_result(result);
    DWORD error=file_release_grants();
    if(error) om_fail("E_FILE_GRANT_CLOSE","표 입력을 닫지 못했습니다 (Win32 %lu).",error);
    row_continue();
    Buffer tree={0},scalar={0};
    result_tree_node(&tree,&scalar,result,package,0);
    if(handles_cancel) SetConsoleCtrlHandler(row_interrupt,FALSE);
    row_continue();
#define ROW_REPORT "{\"format\":\"omnis-fold-rows/1\",\"phase\":\"%s\",\"bytesConsumed\":%llu,\"reads\":%llu,\"rows\":%llu,\"columns\":%u,\"root\":%s"
#ifdef OMNIS_ROW_REVIEW
    if(row_review.enabled||fold_usage.enabled) {
        printf(ROW_REPORT,phase,(unsigned long long)in.consumed,(unsigned long long)in.reads,
               (unsigned long long)(in.rows-1),width,tree.data);
        if(row_review.enabled) row_review_emit(in.separator,in.limit,count);
        else fold_usage_emit(equal(phase,"finish"));
        if(puts("}")==EOF||fflush(stdout)||ferror(stdout)) om_fail("E_WRITE","표 처리 결과를 쓰지 못했습니다.");
    } else
#endif
    printf(ROW_REPORT "}\n",phase,(unsigned long long)in.consumed,(unsigned long long)in.reads,
           (unsigned long long)(in.rows-1),width,tree.data);
#undef ROW_REPORT
    return require_ok&&result.tag==V_ERR;
}
