/* A bank of registers driven by one explicit clock. The ordinary Omnis
   transition takes the previous record and returns a new record of the
   same nominal type. External port names are generated from slot numbers. */
typedef enum { RESET_NONE, RESET_SYNC, RESET_ASYNC } ClockReset;
typedef struct {
    const char *step,*reset_fn;
    int falling;
    ClockReset reset;
} ClockProfile;
typedef struct {
    ClockProfile profile; Net *net; CoreFunction *step;
    Type state; int registers; NetWord initial;
} ClockDesign;

static int clock_token(const char *word,const char *en,const char *ko) {
    return equal(word,en)||equal(word,ko);
}
typedef struct { char *next; int line; } ClockLines;
/* Each line is one declaration or sample. Quoted function names use the
   package string reader, retaining spaces and escapes. */
static int clock_words(ClockLines *lines,const char **words,int capacity) {
    while(*lines->next) {
        char *line=lines->next,*end=strchr(line,'\n');
        if(end) { *end=0; lines->next=end+1; } else lines->next=line+strlen(line);
        task_run->site.line=++lines->line;
        int count=0;
        for(char *s=line;*s;) {
            if(*s==' '||*s=='\t'||*s=='\r') { ++s; continue; }
            if(*s=='#') break;
            if(count==capacity) om_fail("E_CLOCK_FORMAT","한 줄의 입력 수가 너무 많습니다.");
            if(*s=='"') {
                const char *cursor=s;
                words[count++]=json_read_string(&cursor);
                s=(char *)cursor;
                if(*s&&*s!=' '&&*s!='\t'&&*s!='\r')
                    om_fail("E_CLOCK_FORMAT","따옴표로 감싼 이름 뒤에 공백이 필요합니다.");
            } else {
                words[count++]=s;
                while(*s&&*s!=' '&&*s!='\t'&&*s!='\r') ++s;
                if(*s) *s++=0;
            }
        }
        if(count) return count;
    }
    return 0;
}
static ClockProfile clock_profile(const char *path) {
    tool_document_location(path);
    ClockLines lines={.next=read_limited(path,64*1024)};
    ClockProfile p={0}; const char *word[3]; int seen=0;
    if(clock_words(&lines,word,3)!=2||!clock_token(word[0],"omnis-clock","옴니스클록")||!equal(word[1],"1"))
        om_fail("E_CLOCK_FORMAT","옴니스클록 1 머리말이 필요합니다.");
    for(int count;(count=clock_words(&lines,word,3));) {
        int flag=0;
        if(count==2&&clock_token(word[0],"step","전이")) {
            flag=1; p.step=word[1];
        } else if(count==2&&clock_token(word[0],"edge","에지")) {
            flag=2;
            if(clock_token(word[1],"falling","하강")) p.falling=1;
            else if(!clock_token(word[1],"rising","상승")) om_fail("E_CLOCK_FORMAT","상승 또는 하강 에지를 고르세요.");
        } else if(count>=2&&clock_token(word[0],"reset","초기화")) {
            flag=4;
            if(count==2&&clock_token(word[1],"none","없음")) p.reset=RESET_NONE;
            else if(count==3&&clock_token(word[1],"sync","동기")) p.reset=RESET_SYNC;
            else if(count==3&&clock_token(word[1],"async","비동기")) p.reset=RESET_ASYNC;
            else om_fail("E_CLOCK_FORMAT","초기화 방식과 초기 상태 함수를 확인하세요.");
            if(count==3) p.reset_fn=word[2];
        } else om_fail("E_CLOCK_FORMAT","클록 선언의 낱말과 입력 수를 확인하세요.");
        if(seen&flag) om_fail("E_CLOCK_FORMAT","같은 클록 속성을 두 번 적었습니다.");
        seen|=flag;
    }
    if(seen!=7) om_fail("E_CLOCK_FORMAT","전이·에지·초기화 선언이 모두 필요합니다.");
    return p;
}
static NetWord clock_pins(Net *n,Type t,char op,int slot) {
    NetWord word={0};
    for(int bit=0;bit<net_width(t);bit++) word.pin[bit]=net_new(n,op,slot,bit);
    return word;
}
/* Unlike a value returned by a checked factory, external state pins
   can supply any bit pattern, including before the first reset. */
static Type clock_state_type(Function *decl) {
    location(decl->node);
    Type state=decl->result;
    if(types[state].family!=F_RECORD||!decl->params||decl->inputs[0]->declared!=state)
        om_fail("E_CLOCK_TYPE","전이 함수의 첫 입력과 출력에 같은 상태 묶음을 지정하세요.");
    require_construct(NULL,record_decls[state]);
    return state;
}
static ClockDesign clock_build(const char *source,const char *config) {
    int packed=0;
    (void)load_checked(source,&packed);
    ClockDesign d={.profile=clock_profile(config)};
    int index=find_callable(d.profile.step);
    Function *decl=&functions[index];
    d.state=clock_state_type(decl);
    for(Node *field=record_decls[d.state]->child;field;field=field->next) {
        location(field); (void)net_width(field->declared); ++d.registers;
    }
    if(!d.registers) om_fail("E_CLOCK_TYPE","상태 묶음에 한 칸 이상 필요합니다.");
    for(int j=1;j<decl->params;j++) {
        location(decl->inputs[j]); (void)net_width(decl->inputs[j]->declared);
    }
    portable_core=1;
    Net *n=d.net=om_alloc(sizeof(*n));
    n->count=2; n->gates[1].value=1; n->four_state=1;
    n->active=om_alloc((size_t)function_count*sizeof(int));
    if(d.profile.reset_fn) {
        int init=find_callable(d.profile.reset_fn);
        location(functions[init].node);
        if(functions[init].result!=d.state||functions[init].params)
            om_fail("E_CLOCK_TYPE","초기 상태 함수에는 입력이 없고 출력은 상태 묶음이어야 합니다.");
        compile_core(init);
        d.initial=net_call(n,init,NULL,NULL,0);
        for(Node *field=record_decls[d.state]->child;field;field=field->next)
            for(int k=0;k<net_width(field->declared);k++)
                if(d.initial.fields[field->slot].pin[k]>1) om_fail("E_CLOCK_INIT","초기 상태가 상수여야 합니다.");
    }
    compile_core(index);
    CoreFunction *f=d.step=&core_functions[index];
    n->inputs=om_alloc((size_t)f->params*sizeof(NetWord));
    n->inputs[0].fields=om_alloc((size_t)d.registers*sizeof(NetWord));
    for(Node *field=record_decls[d.state]->child;field;field=field->next)
        n->inputs[0].fields[field->slot]=clock_pins(n,field->declared,'q',field->slot);
    for(int j=1;j<f->params;j++) n->inputs[j]=clock_pins(n,f->locals[j],'i',j-1);
    n->output=net_call(n,index,n->inputs,NULL,0);
    for(Node *field=record_decls[d.state]->child;field;field=field->next)
        for(int k=0;k<net_width(field->declared);k++) n->gates[n->output.fields[field->slot].pin[k]].live=1;
    for(int id=n->count-1;id>=2;id--) {
        NetGate *g=&n->gates[id];
        if(!g->live||g->op=='q'||g->op=='i') continue;
        n->gates[g->a].live=n->gates[g->b].live=1;
        if(g->op=='?') n->gates[g->select].live=1;
        ++n->live;
    }
    return d;
}
static void clock_vector(Buffer *out,NetWord word,int width,int constant) {
    char buf[32];
    if(constant) {
        snprintf(buf,sizeof(buf),"%d'b",width); append(out,buf);
    } else append(out,"{");
    for(int k=width-1;k>=0;k--) {
        if(constant) append(out,word.pin[k]?"1":"0");
        else {
            snprintf(buf,sizeof(buf),"%sn%d",k==width-1?"":",",word.pin[k]); append(out,buf);
        }
    }
    if(!constant) append(out,"}");
}
static Buffer clock_hdl(ClockDesign *d) {
    Buffer h={0}; char line[160];
    append(&h,"module omnis(\n  input wire clk");
    if(d->profile.reset!=RESET_NONE) append(&h,",\n  input wire rst");
    for(int j=1;j<d->step->params;j++) {
        snprintf(line,sizeof(line),",\n  input wire [%d:0] in%d",net_width(d->step->locals[j])-1,j-1);
        append(&h,line);
    }
    Node *fields=record_decls[d->state]->child;
    for(Node *f=fields;f;f=f->next) {
        snprintf(line,sizeof(line),",\n  output reg [%d:0] q%d",net_width(f->declared)-1,f->slot); append(&h,line);
    }
    append(&h,"\n);\n");
    Net *n=d->net;
    for(int k=0;k<n->count;k++) {
        NetGate *g=&n->gates[k];
        if(!g->live) continue;
        if(k<2) snprintf(line,sizeof(line),"wire n%d = 1'b%d;\n",k,k);
        else if(g->op=='q'||g->op=='i') snprintf(line,sizeof(line),"wire n%d = %s%d[%d];\n",k,g->op=='q'?"q":"in",g->a,g->b);
        else if(g->op=='?') snprintf(line,sizeof(line),"wire n%d = n%d ? n%d : n%d;\n",k,g->select,g->a,g->b);
        else snprintf(line,sizeof(line),"wire n%d = n%d %c n%d;\n",k,g->a,g->op,g->b);
        append(&h,line);
    }
    append(&h,d->profile.falling?"always @(negedge clk":"always @(posedge clk");
    if(d->profile.reset==RESET_ASYNC) append(&h," or posedge rst");
    append(&h,") begin\n");
    if(d->profile.reset!=RESET_NONE) {
        append(&h,"  if (rst) begin\n");
        for(Node *f=fields;f;f=f->next) {
            snprintf(line,sizeof(line),"    q%d <= ",f->slot); append(&h,line);
            clock_vector(&h,d->initial.fields[f->slot],net_width(f->declared),1); append(&h,";\n");
        }
        append(&h,"  end else begin\n");
    }
    for(Node *f=fields;f;f=f->next) {
        snprintf(line,sizeof(line),"    q%d <= ",f->slot); append(&h,line);
        clock_vector(&h,n->output.fields[f->slot],net_width(f->declared),0); append(&h,";\n");
    }
    if(d->profile.reset!=RESET_NONE) append(&h,"  end\n");
    append(&h,"end\nendmodule\n"); return h;
}
enum { CLOCK_X=2, CLOCK_Z=3 };
typedef struct { uint64_t lo,hi; } ClockBits;
static int clock_bit(ClockBits word,int bit) {
    return (int)((word.lo>>bit)&1)+2*(int)((word.hi>>bit)&1);
}
static ClockBits clock_data(const char *s,int width) {
    ClockBits value={0}; int digits=0;
    if(strncmp(s,"0b",2)) om_fail("E_CLOCK_INPUT","자료 입력은 0b로 시작합니다.");
    for(s+=2;*s;s++) {
        if(*s=='_'&&digits&&s[1]&&s[1]!='_') continue;
        char c=(char)tolower((unsigned char)*s);
        if(c!='0'&&c!='1'&&c!='x'&&c!='z') om_fail("E_CLOCK_INPUT","자료 입력에 0, 1, X, Z를 쓸 수 있습니다.");
        if(++digits>width) om_fail("E_CLOCK_INPUT","자료 입력이 선언보다 깁니다.");
        value.lo=(value.lo<<1)|(unsigned)(c=='1'||c=='z');
        value.hi=(value.hi<<1)|(unsigned)(c=='x'||c=='z');
    }
    if(digits!=width) om_fail("E_CLOCK_INPUT","자료의 비트 수를 선언에 맞추세요.");
    return value;
}
typedef struct { int time,delta,clk,rst,line; ClockBits data[MAX_PARAMS]; } ClockEvent;
static int clock_uint(const char *s) {
    int n=0;
    if(!*s) om_fail("E_CLOCK_TIME","시간과 델타 단계에는 0 이상의 정수가 필요합니다.");
    for(;*s;s++) {
        if(!digit(*s)||n>(INT_MAX-(*s-'0'))/10) om_fail("E_CLOCK_TIME","시간 또는 델타 단계가 범위를 벗어났습니다.");
        n=n*10+(*s-'0');
    }
    return n;
}
static int clock_control(const char *s) {
    if(equal(s,"0")) return 0;
    if(equal(s,"1")) return 1;
    om_fail("E_CLOCK_CONTROL","클록과 초기화 신호는 0 또는 1이어야 합니다.");
}
static int clock_order(const void *left,const void *right) {
    const ClockEvent *a=left,*b=right;
    if(a->time!=b->time) return a->time<b->time?-1:1;
    return a->delta==b->delta?0:(a->delta<b->delta?-1:1);
}
static int clock_gate_value(NetGate *g,NetGate *all) {
    int a=all[g->a].value,b=all[g->b].value;
    switch(g->op) {
        case '&': return !a||!b?0:a==1&&b==1?1:CLOCK_X;
        case '|': return a==1||b==1?1:!a&&!b?0:CLOCK_X;
        case '^': return a<2&&b<2?a^b:CLOCK_X;
        default: {
            int sel=all[g->select].value;
            if(sel<2) return sel?a:b;
            return a==b?a:CLOCK_X;
        }
    }
}
static void clock_sample(ClockDesign *d,ClockEvent *event,ClockBits *state,ClockBits *next,int update,int reset) {
    Net *n=d->net;
    for(int k=2;k<n->count;k++) {
        NetGate *g=&n->gates[k];
        if(!g->live) continue;
        if(g->op=='q') g->value=clock_bit(state[g->a],g->b);
        else if(g->op=='i') g->value=clock_bit(event->data[g->a],g->b);
        else g->value=clock_gate_value(g,n->gates);
    }
    for(Node *f=record_decls[d->state]->child;f;f=f->next) {
        int slot=f->slot;
        if(!update) { next[slot]=state[slot]; continue; }
        ClockBits result={0};
        for(int bit=0;bit<net_width(f->declared);bit++) {
            int value=reset?d->initial.fields[slot].pin[bit]:n->gates[n->output.fields[slot].pin[bit]].value;
            result.lo|=(uint64_t)(value&1)<<bit;
            result.hi|=(uint64_t)(value>>1)<<bit;
        }
        next[slot]=result;
    }
}
static void clock_print_state(ClockDesign *d,ClockBits *state) {
    putchar('[');
    for(Node *f=record_decls[d->state]->child;f;f=f->next) {
        fputs(f->slot?",\"0b":"\"0b",stdout);
        for(int k=net_width(f->declared)-1;k>=0;k--) putchar("01XZ"[clock_bit(state[f->slot],k)]);
        putchar('"');
    }
    putchar(']');
}
static void clock_sim(ClockDesign *d,const char *path) {
    tool_document_location(path);
    ClockLines lines={.next=read_limited(path,1024*1024)};
    const char *words[MAX_PARAMS+5]; int argc;
    ClockEvent *events=NULL; int used=0,capacity=0;
    while((argc=clock_words(&lines,words,MAX_PARAMS+5))) {
        int controls=d->profile.reset==RESET_NONE?3:4;
        if(argc!=controls+d->step->params-1) om_fail("E_CLOCK_INPUT","시간·델타·클록·초기화(있을 때)·자료 입력 순서를 확인하세요.");
        if(used==capacity) {
            if(capacity>=32768) om_fail("E_CLOCK_LIMIT","파형 표본은 최대 32768줄입니다.");
            capacity=capacity?capacity*2:32;
            ClockEvent *more=om_alloc((size_t)capacity*sizeof(*more));
            if(used) memcpy(more,events,(size_t)used*sizeof(*more));
            events=more;
        }
        ClockEvent *e=&events[used++];
        e->time=clock_uint(words[0]); e->delta=clock_uint(words[1]); e->clk=clock_control(words[2]);
        e->line=task_run->site.line;
        if(controls==4) e->rst=clock_control(words[3]);
        for(int j=1;j<d->step->params;j++) e->data[j-1]=clock_data(words[controls+j-1],net_width(d->step->locals[j]));
    }
    if(!used) om_fail("E_CLOCK_INPUT","파형 표본이 필요합니다.");
    qsort(events,(size_t)used,sizeof(*events),clock_order);
    task_run->site.line=events[0].line;
    if(events[0].time||events[0].delta||events[0].clk||events[0].rst)
        om_fail("E_CLOCK_TIME","첫 표본은 시간 0, 델타 0, 클록 0, 초기화 0이어야 합니다.");
    for(int k=1;k<used;k++) {
        if(clock_order(&events[k-1],&events[k])==0) { task_run->site.line=events[k].line; om_fail("E_CLOCK_TIME","같은 시간·델타에는 모든 입력을 한 줄에 적으세요."); }
    }
    if((uint64_t)used*(unsigned)d->net->count>UINT64_C(50000000))
        om_fail("E_CLOCK_LIMIT","표본 수와 회로 크기의 곱이 시뮬레이션 한도를 넘었습니다.");
    ClockBits *state=om_alloc((size_t)d->registers*sizeof(*state)),*next=om_alloc((size_t)d->registers*sizeof(*next));
    for(int j=0;j<d->registers;j++) state[j].hi=UINT64_MAX;
    int clk=0,rst=0;
    for(int k=0;k<used;k++) {
        ClockEvent *e=&events[k];
        int edge=clk!=e->clk&&e->clk!=d->profile.falling;
        int asynchronous=d->profile.reset==RESET_ASYNC&&e->rst&&!rst;
        clock_sample(d,e,state,next,edge||asynchronous,e->rst);
        printf("{\"time\":%d,\"delta\":%d,\"edge\":%s,\"reset\":%s,\"before\":",e->time,e->delta,edge?"true":"false",((edge||asynchronous)&&e->rst)?"true":"false");
        clock_print_state(d,state); fputs(",\"after\":",stdout); clock_print_state(d,next); puts("}");
        ClockBits *tmp=state; state=next; next=tmp; clk=e->clk; rst=e->rst;
    }
}
static void clock_map(ClockDesign *d,Buffer h) {
    printf("{\"format\":\"clock1\",\"sha256\":\"%s\",\"edge\":\"%s\",\"reset\":\"%s\",\"step\":",
           revision_hash(h.data,h.length),d->profile.falling?"falling":"rising",
           d->profile.reset==RESET_NONE?"none":d->profile.reset==RESET_ASYNC?"async":"sync");
    print_core_string(d->profile.step);
    fputs(",\"inputs\":[",stdout);
    for(int j=1;j<d->step->params;j++) {
        Node *in=d->step->source->child;
        while(in&&(in->kind!=K_INPUT||in->slot!=j)) in=in->next;
        if(!in) om_fail("E_INTERNAL","외부 입력의 원문 위치가 없습니다.");
        printf("%s{\"port\":\"in%d\",\"name\":",j>1?",":"",j-1);
        print_core_string(in->name); putchar(','); print_origin(in,in->line);
        printf(",\"width\":%d}",net_width(in->declared));
    }
    fputs("],\"registers\":[",stdout);
    for(Node *f=record_decls[d->state]->child;f;f=f->next) {
        printf("%s{\"port\":\"q%d\",\"name\":",f->slot?",":"",f->slot); print_core_string(f->name);
        putchar(','); print_origin(f,f->line); printf(",\"width\":%d}",net_width(f->declared));
    }
    puts("]}");
}
static int clock_cli(char **argv) {
    ClockDesign design=clock_build(argv[2],argv[3]);
    if(equal(argv[1],"sim-clock")) clock_sim(&design,argv[4]);
    else {
        Buffer h=clock_hdl(&design);
        if(equal(argv[1],"map-clock")) clock_map(&design,h);
        else if(equal(argv[1],"build-clock")) publish_bytes(argv[4],h.data,h.length,0,0);
        else {
            size_t size; tool_document_location(argv[4]);
            const char *bytes=read_file_bytes(argv[4],ONS_LIMIT,&size);
            if(size!=h.length||memcmp(bytes,h.data,size)) om_fail("E_CLOCK_VERIFY","회로 파일과 재생성 결과가 다릅니다.");
            puts("OK");
        }
    }
    return 0;
}
