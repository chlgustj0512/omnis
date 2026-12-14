/* Compare pure functions on identical inputs. Keys from the existing VM are
   compared in full. Only their within-row class labels enter the Omnis solver. */
extern const char *om_contrast_code(size_t *);
enum { CONTRAST_MAX=10 };
static _Noreturn void contrast_usage(void) {
    om_fail("E_ARGUMENT","omnis contrast 실행파일.obc [--expect 지문] --fn 함수 --fn 함수 ... --case [--arg 값 ...] ...");
}
static void contrast_select(Buffer *out,int width,int height,const int *labels) {
    Buffer table={0};
    append(&table,"[");
    for(int i=0;i<width*height;i++) {
        if(i) append(&table,",");
        integer_text(&table,labels[i]);
    }
    append(&table,"]");
    /* The first image may be a linked client. No type/function handles,
       locks or source permissions from that image enter the selector. */
    loaded_obc=portable_core=packed_constructors=core_function_count=0;
    steps=obc_proof_work=0;
    memset(programs,0,sizeof(programs));
    memset(flow_programs,0,sizeof(flow_programs));
    memset(plans,0,sizeof(plans));
    reset_document();active_lock=NULL;prepare_commands=NULL;
    size_t size;
    const char *code=om_contrast_code(&size);
    load_obc(code,size);
    append(out,",\"selectorSha256\":");json_string(out,revision_hash(code,size));
    int fn=find_callable("구별::고르기");
    if(functions[fn].params!=2) om_fail("E_INTERNAL","입력 선택기의 계약이 다릅니다.");
    Expr *literals[2]={NULL,entry_data(table.data,functions[fn].inputs[1]->declared)};
    int slots[]={0,1};
    Value args[]={span_int((unsigned)width),{0}};
    (void)prepare_entry(fn,1,args,literals);
    Value result=run_prepared_entry(fn,1,args,slots);
    if(result.tag!=V_OK) om_fail("E_INTERNAL","입력 선택기가 검산표를 거절했습니다.");
    Value selected=unwrap(result);
    int chosen[CONTRAST_MAX]={0},last=0;
    append(out,",\"selected\":[");
    for(unsigned i=0;i<selected.length;i++) {
        int n=(int)span_number(selected.storage->items[i]);
        if(n<=last||n>height) om_fail("E_INTERNAL","입력 선택 결과가 범위를 벗어났습니다.");
        chosen[n-1]=1;last=n;
        if(i) append(out,",");
        integer_text(out,n);
    }
    append(out,"],\"unresolved\":[");
    int count=0;
    for(int a=0;a<width;a++) for(int b=a+1;b<width;b++) {
        int any=0,kept=0;
        for(int row=0;row<height;row++) {
            if(labels[row*width+a]!=labels[row*width+b]) {
                any=1;
                if(chosen[row]) kept=1;
            }
        }
        if(any!=kept) om_fail("E_INTERNAL","선택된 예시가 관찰한 차이를 잃었습니다.");
        if(!any) {
            if(count++) append(out,",");
            append(out,"[");integer_text(out,a+1);append(out,",");integer_text(out,b+1);append(out,"]");
        }
    }
    append(out,"]");
}
static int portable_contrast(int argc,wchar_t **argv) {
    if(argc<8) contrast_usage();
    int at=3,width=0,height=0;
    const char *path=utf8(argv[2]),*expected=NULL,*names[CONTRAST_MAX];
    const wchar_t *first=NULL;
    if(!wcscmp(argv[at],L"--expect")) {expected=utf8(argv[at+1]);at+=2;}
    while(at<argc&&!wcscmp(argv[at],L"--fn")) {
        if(++at==argc||!*argv[at]||!wcsncmp(argv[at],L"--",2)) contrast_usage();
        if(width==CONTRAST_MAX) om_fail("E_COUNT","한 번에 함수 10개까지 비교할 수 있습니다.");
        if(!width) first=argv[at];
        names[width++]=utf8(argv[at++]);
    }
    if(width<2) contrast_usage();
    Probes *batch=om_alloc(sizeof(*batch));
    while(at<argc) {
        if(wcscmp(argv[at++],L"--case")) contrast_usage();
        if(height==CONTRAST_MAX) om_fail("E_COUNT","한 번에 입력 10개까지 비교할 수 있습니다.");
        Probe *row=batch->rows+batch->count;
        probe_parse(batch,first,argc,argv,&at);
        if(row->keep||row->want) contrast_usage();
        for(int col=1;col<width;col++) {
            row[col]=row[0];row[col].entry=names[col];batch->count++;
        }
        height++;
    }
    if(!height) contrast_usage();
    tool_document_location(path);
    size_t bytes;
    const char *image=read_file_bytes(path,ONS_LIMIT,&bytes);
    const char *digest=revision_hash(image,bytes);
    if(expected&&!equal(expected,digest)) om_fail("E_EXPECT","검산할 실행 파일의 지문이 다릅니다.");
    open_standalone_checker(NULL,NULL);
    load_obc(image,bytes);
    if(task_types_present()||scope_features_present())
        om_fail("E_BATCH_EFFECT","작업이나 외부 자원을 사용하는 실행 파일은 비교할 수 없습니다.");
    int ids[CONTRAST_MAX];
    for(int j=0;j<width;j++) {
        ids[j]=find_callable(names[j]);
        for(int k=0;k<j;k++) if(ids[j]==ids[k]) om_fail("E_DUPLICATE","같은 함수가 반복됐습니다.");
        Function *f=functions+ids[j],*base=functions+ids[0];
        if(f->params!=base->params||f->result!=base->result)
            om_fail("E_CONTRACT","함수의 입력 수와 결과 종류가 같아야 합니다.");
        for(int k=0;k<f->params;k++)
            if(f->inputs[k]->declared!=base->inputs[k]->declared)
                om_fail("E_CONTRACT","입력 순서별 자료형이 같아야 합니다.");
    }
    for(int i=0;i<height;i++) if(batch->rows[i*width].argc!=functions[ids[0]].params)
        om_fail("E_ENTRY","%d번째 입력의 인자 수가 맞지 않습니다.",i+1);
    probes_run(batch,0);
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-contrast/1\",\"imageSha256\":");json_string(&out,digest);
    append(&out,",\"entries\":");goal_fields(&out,width,names);
    append(&out,",\"type\":");json_string(&out,batch->rows[0].type);
    append(&out,",\"rows\":[");
    int labels[CONTRAST_MAX*CONTRAST_MAX];
    for(int i=0;i<height;i++) {
        Probe *row=batch->rows+i*width;
        if(i) append(&out,",");
        append(&out,"{\"args\":");goal_fields(&out,row->argc,row->args);
        append(&out,",\"results\":[");
        for(int j=0;j<width;j++) {
            int k=0;
            while(k<j&&!equal(row[k].state,row[j].state)) k++;
            labels[i*width+j]=k+1;
            if(j) append(&out,",");
            append(&out,"{\"value\":");json_string(&out,row[j].before);
            append(&out,",\"state\":");json_string(&out,project_hash(row[j].state));
            append(&out,",\"class\":");integer_text(&out,k+1);append(&out,"}");
        }
        append(&out,"]}");
    }
    append(&out,"]");
    contrast_select(&out,width,height,labels);
    append(&out,"}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","비교 결과를 쓸 수 없습니다.");
    return 0;
}
