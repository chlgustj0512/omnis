/* The portable frontend must finish its Omnis expression and statement plans
   before the hardware backend can use compile_core. Keep the checked module
   graph alive through both reset and transition, including source locations. */
typedef enum { BOARD_MAP, BOARD_SIM, BOARD_WRITE, BOARD_COMPARE } BoardAction;
typedef struct {
    const wchar_t *name;
    BoardAction action;
    int clocked;
} BoardCommand;
static const BoardCommand board_commands[]={
    {L"netlist",BOARD_MAP,0}, {L"sim-circuit",BOARD_SIM,0},
    {L"build-circuit",BOARD_WRITE,0}, {L"verify-circuit",BOARD_COMPARE,0},
    {L"map-clock",BOARD_MAP,1}, {L"sim-clock",BOARD_SIM,1},
    {L"build-clock",BOARD_WRITE,1}, {L"verify-clock",BOARD_COMPARE,1}
};

static void board_source(int argc,wchar_t **argv,int first) {
    char **libraries=om_alloc((size_t)argc*sizeof(*libraries));
    const char *lock=NULL;
    int count=0,packed=0,sites=0;
    for(int i=first;i<argc;i+=2) {
        if(i+1==argc || !*argv[i+1] || !wcsncmp(argv[i+1],L"--",2))
            om_fail("E_ARGUMENT","잠금 파일과 의존 꾸러미 옵션에는 파일 이름이 필요합니다.");
        if(!wcscmp(argv[i],L"--lock")&&!lock) lock=utf8(argv[i+1]);
        else if(!wcscmp(argv[i],L"--library")) libraries[count++]=utf8(argv[i+1]);
        else om_fail("E_ARGUMENT","회로에는 --lock 한 개와 --library 옵션만 지정할 수 있습니다.");
    }
    if((count!=0)!=(lock!=NULL))
        om_fail("E_ARGUMENT","잠금 파일과 연결할 꾸러미를 함께 지정하세요.");
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    const char *path=utf8(argv[2]);
    char *source=standalone_source(path,&packed,lock,count,libraries);
    (void)generate_program(source,&sites);
    tool_document_location(path);
}

/* ClockDesign consumes the same verified function table for both entry points.
   Unlike a single-entry net, the two roots can share helpers across packages. */
static ClockDesign board_clock(const char *config) {
    ClockDesign d={.profile=clock_profile(config)};
    int step=find_callable(d.profile.step);
    Function *decl=&functions[step];
    location(decl->node);
    d.state=decl->result;
    if(types[d.state].family!=F_RECORD||!decl->params||decl->inputs[0]->declared!=d.state)
        om_fail("E_CLOCK_TYPE","전이 함수의 첫 입력과 출력에 같은 상태 묶음을 지정하세요.");
    Node *fields=record_decls[d.state]->child;
    if(!fields) om_fail("E_CLOCK_TYPE","상태 묶음에 한 칸 이상 필요합니다.");
    for(Node *field=fields;field;field=field->next) {
        location(field); (void)net_width(field->declared); ++d.registers;
    }
    for(int j=1;j<decl->params;j++) {
        location(decl->inputs[j]); (void)net_width(decl->inputs[j]->declared);
    }
    int init=d.profile.reset_fn?find_callable(d.profile.reset_fn):-1;
    if(init>=0) {
        location(functions[init].node);
        if(functions[init].params||functions[init].result!=d.state)
            om_fail("E_CLOCK_TYPE","초기 상태 함수에는 입력이 없고 출력은 상태 묶음이어야 합니다.");
    }
    portable_core=1;
    compile_core(init<0?step:-1);
    if(!core_functions[step].source||(init>=0&&!core_functions[init].source))
        om_fail("E_INTERNAL","상태 회로의 시작 함수를 조립하지 못했습니다.");
    Net *n=d.net=om_alloc(sizeof(*n));
    n->count=2; n->gates[1].value=1; n->four_state=1;
    n->active=om_alloc((size_t)function_count*sizeof(int));
    if(init>=0) {
        d.initial=net_call(n,init,NULL,NULL,0);
        for(Node *field=fields;field;field=field->next)
            for(int k=0;k<net_width(field->declared);k++)
                if(d.initial.fields[field->slot].pin[k]>1)
                    om_fail("E_CLOCK_INIT","초기 상태가 상수여야 합니다.");
    }
    CoreFunction *f=d.step=&core_functions[step];
    n->inputs=om_alloc((size_t)f->params*sizeof(NetWord));
    n->inputs[0].fields=om_alloc((size_t)d.registers*sizeof(NetWord));
    for(Node *field=fields;field;field=field->next)
        n->inputs[0].fields[field->slot]=clock_pins(n,field->declared,'q',field->slot);
    for(int j=1;j<f->params;j++) n->inputs[j]=clock_pins(n,f->locals[j],'i',j-1);
    n->output=net_call(n,step,n->inputs,NULL,0);
#ifdef OMNIS_WIRING_BOARD
    wiring_select(n,f,&d);
#else
    for(Node *field=fields;field;field=field->next)
        for(int k=0;k<net_width(field->declared);k++)
            n->gates[n->output.fields[field->slot].pin[k]].live=1;
    for(int id=n->count-1;id>=2;id--) {
        NetGate *g=n->gates+id;
        if(!g->live||g->op=='q'||g->op=='i') continue;
        if(g->a>=id||g->b>=id||(g->op=='?'&&g->select>=id))
            om_fail("E_INTERNAL","상태 회로에 순환 연결이 있습니다.");
        n->gates[g->a].live=n->gates[g->b].live=1;
        if(g->op=='?') n->gates[g->select].live=1;
        ++n->live;
    }
#endif
    return d;
}

static void board_file(const BoardCommand *cmd,const char *file,Buffer h) {
    if(cmd->action==BOARD_WRITE) {
        publish_bytes(file,h.data,h.length,0,0);
        return;
    }
    size_t size;
    tool_document_location(file);
    const char *bytes=read_file_bytes(file,ONS_LIMIT,&size);
    if(size!=h.length || memcmp(bytes,h.data,size))
        om_fail(cmd->clocked?"E_CLOCK_VERIFY":"E_NET_VERIFY","회로 파일이 원본에서 재생성한 내용과 다릅니다.");
    puts("OK");
}

static int board_cli(const BoardCommand *cmd,int argc,wchar_t **argv) {
    int pins=!cmd->clocked&&cmd->action==BOARD_SIM;
    int end=(cmd->action==BOARD_MAP||pins)?4:5;
    if(argc<end || !*argv[2] || !*argv[3] || !wcsncmp(argv[3],L"--",2) ||
       (end==5&&(!*argv[4]||!wcsncmp(argv[4],L"--",2))))
        om_fail("E_ARGUMENT","회로 원본, 함수 또는 클록 설정, 필요한 파일 이름을 확인하세요.");
    if(pins) while(end<argc&&wcsncmp(argv[end],L"--",2)) ++end;
    board_source(argc,argv,end);
    if(cmd->clocked) {
        ClockDesign d=board_clock(utf8(argv[3]));
        switch(cmd->action) {
            case BOARD_SIM: clock_sim(&d,utf8(argv[4]));break;
            case BOARD_MAP: clock_map(&d,clock_hdl(&d));break;
            default: board_file(cmd,utf8(argv[4]),clock_hdl(&d));break;
        }
    } else {
        int entry=find_callable(utf8(argv[3]));
        Net *net=compile_net(entry);
        CoreFunction *fn=&core_functions[entry];
        if(pins) {
            char **values=om_alloc((size_t)end*sizeof(*values));
            for(int j=4;j<end;j++) values[j-4]=utf8(argv[j]);
            net_sim(net,fn,end-4,values);
        } else {
            Buffer h=net_hdl(net,fn);
            if(cmd->action==BOARD_MAP) net_map(net,entry,h);
            else board_file(cmd,utf8(argv[4]),h);
        }
    }
    if(ferror(stdout)||fflush(stdout)) om_fail("E_IO","회로 검사 결과를 출력하지 못했습니다.");
    return 0;
}
