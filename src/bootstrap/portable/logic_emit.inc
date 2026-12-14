/* No HDL tokens here. Give the embedded Omnis program typed facts, in
   topological order. Keep optional source pointers local to this compiler. */
#include "logic_api.h"

typedef struct {
    const char *form;
    Node *owner;
    int line;
    size_t begin;
} LogicOrigin;
typedef struct {
    Buffer output;
    LogicCell pending[LOGIC_BATCH];
    LogicOrigin *map;
    int count,capacity,lines,batches;
} LogicWriter;

static void logic_accept(void *opaque,int i,const char *text) {
    LogicWriter *w=opaque;
    if(w->map) w->map[w->lines-w->count+i].begin=w->output.length;
    append(&w->output,text);
    append(&w->output,"\n");
}
static void logic_flush(LogicWriter *w) {
    if(!w->count) return;
    om_logic_lines(w->pending,w->count,logic_accept,w);
    ++w->batches; w->count=0;
}
static void logic_push(LogicWriter *w,LogicCell c,Node *owner,int line) {
    if(w->lines>=w->capacity) om_fail("E_INTERNAL","회로 출력 행 수의 상한을 넘었습니다.");
    if(c.pins) logic_flush(w);
    if(w->map) w->map[w->lines]=(LogicOrigin){c.form,owner,line?line:owner?owner->line:0,0};
    ++w->lines;
    w->pending[w->count++]=c;
    if(c.pins||w->count==LOGIC_BATCH) logic_flush(w);
}
static void logic_item(LogicWriter *w,const char *form,int idx,int x,int y,Node *owner) {
    logic_push(w,(LogicCell){.form=form,.idx=idx,.x=x,.y=y},owner,0);
}
static void logic_scaffold(LogicWriter *w,const char *form) {
    logic_item(w,form,0,0,0,NULL);
}
static void logic_gates(LogicWriter *w,Net *n,Function *entry,Node **fields,int registers) {
    int skip=fields!=NULL;
    for(int k=0;k<n->count;k++) {
        NetGate *g=n->gates+k;
        if(!g->live) continue;
        if(k<2) {logic_item(w,"constant",k,0,0,NULL);continue;}
        LogicCell c={.idx=k,.x=g->a,.y=g->b,.sel=g->select};
        CoreInst *at=g->at;
        Node *owner=at?at->source:NULL;
        switch(g->op) {
            case 'q':
                if(g->a<0||g->a>=registers) om_fail("E_INTERNAL","상태 칸을 찾지 못했습니다.");
                c.form="state"; owner=fields[g->a]; at=NULL; break;
            case 'i':
                if(g->a<0||g->a>=entry->params-skip) om_fail("E_INTERNAL","입력 단자를 찾지 못했습니다.");
                c.form="input"; owner=entry->inputs[g->a+skip]; at=NULL; break;
            case '?': c.form="mux";break;
            case '&': c.form="and";break;
            case '|': c.form="or";break;
            case '^': c.form="xor";break;
            default: om_fail("E_INTERNAL","정의되지 않은 논리 연결입니다.");
        }
        if(!owner) om_fail("E_INTERNAL","연결의 원문 위치가 없습니다.");
        logic_push(w,c,owner,at?at->line:0);
    }
}
static void logic_vectors(LogicWriter *w,Node **fields,int count,NetWord *values,int reset) {
    for(int j=0;j<count;j++) {
        Node *field=fields[j];
        logic_push(w,(LogicCell){.form=reset?"reset":"next",.idx=j,.x=net_width(field->declared),
                                 .pins=values[j].pin},field,0);
    }
}
static void logic_trace(LogicWriter *w,int clocked) {
    size_t size;
    const char *code=om_logic_code(&size);
    printf("{\"format\":\"omnis-hdl-trace/1\",\"kind\":\"%s\",\"sha256\":\"%s\",",
           clocked?"clock":"circuit",revision_hash(w->output.data,w->output.length));
    printf("\"writerSha256\":\"%s\",\"batches\":%d,\"lines\":[",revision_hash(code,size),w->batches);
    for(int i=0;i<w->lines;i++) {
        LogicOrigin *m=w->map+i;
        size_t end=i+1<w->lines?w->map[i+1].begin:w->output.length;
        char *lf=w->output.data+end-1;
        *lf=0;
        printf("%s{\"line\":%d,\"form\":\"%s\",\"text\":",i?",":"",i+1,m->form);
        print_core_string(w->output.data+m->begin);
        *lf='\n';
        fputs(",\"origin\":",stdout);
        if(m->owner) {
            printf("{\"unit\":%d,\"file\":",m->owner->unit);
            print_core_string(m->owner->filename);
            putchar(','); print_origin(m->owner,m->line); putchar('}');
        } else fputs("null",stdout);
        putchar('}');
    }
    puts("]}");
}
static Buffer logic_generate(Net *n,CoreFunction *f,ClockDesign *d,int trace) {
    int skip=d!=NULL,registers=d?d->registers:0;
    LogicWriter w={.capacity=n->count+f->params+3*registers+96};
    if(trace) w.map=om_alloc((size_t)w.capacity*sizeof(*w.map));
    Function *entry=&functions[f-core_functions];
    Type payload=d?0:net_payload(f->result);
    Node *out=f->source->child;
    while(out&&out->kind!=K_OUTPUT) out=out->next;
    Node **fields=NULL;
    om_logic_start();
    logic_item(&w,"module",0,0,0,f->source);
    if(d) {
        logic_scaffold(&w,"clk");
        if(d->profile.reset!=RESET_NONE) logic_scaffold(&w,"rst");
    }
    for(int j=skip;j<f->params;j++)
        logic_item(&w,"port",j-skip,net_width(f->locals[j]),0,entry->inputs[j]);
    if(d) {
        fields=om_alloc((size_t)registers*sizeof(*fields));
        int slot=0;
        for(Node *p=record_decls[d->state]->child;p;p=p->next) {
            if(slot>=registers||slot!=p->slot) om_fail("E_INTERNAL","상태 칸 순서가 다릅니다.");
            fields[slot++]=p;
            logic_item(&w,"register",p->slot,net_width(p->declared),p->next!=NULL,p);
        }
        if(slot!=registers) om_fail("E_INTERNAL","상태 칸 수가 다릅니다.");
    } else {
        if(payload!=f->result) logic_item(&w,"failed",0,0,0,out);
        logic_item(&w,"result",0,net_width(payload),0,out);
    }
    logic_scaffold(&w,"ports");
    logic_gates(&w,n,entry,fields,registers);
    if(d) {
        logic_item(&w,"edge",0,d->profile.falling,d->profile.reset,NULL);
        if(d->profile.reset!=RESET_NONE) {
            logic_scaffold(&w,"ifReset");
            logic_vectors(&w,fields,registers,d->initial.fields,1);
            logic_scaffold(&w,"otherwise");
        }
        logic_vectors(&w,fields,registers,n->output.fields,0);
        if(d->profile.reset!=RESET_NONE) logic_scaffold(&w,"endIf");
        logic_scaffold(&w,"endEdge");
    } else {
        for(int bit=0;bit<net_width(payload);bit++)
            logic_item(&w,"drive",bit,n->output.pin[bit],0,out);
        if(payload!=f->result) logic_item(&w,"failure",0,n->output.fail,0,out);
    }
    logic_scaffold(&w,"end");
    logic_flush(&w);
    if(trace) logic_trace(&w,skip);
    return w.output;
}
static Buffer logic_net_hdl(Net *n,CoreFunction *f) { return logic_generate(n,f,NULL,0); }
static Buffer logic_clock_hdl(ClockDesign *d) { return logic_generate(d->net,d->step,d,0); }
