/* Feed immutable gate facts and output roots to the embedded checker.
   No graph in the compiler borrows a Value from the checker. */
#include "wiring_api.h"

static void wiring_root(Net *net,int *wanted,int pin) {
    if(pin<0||pin>=net->count) om_fail("E_NET_ROUTE","출력에 대응하는 선이 없습니다.");
    wanted[pin]=1;
}

static const char *wiring_kind(char op) {
    switch(op) {
        case 0: return "constant";
        case 'i': return "input";
        case 'q': return "state";
        case '?': return "mux";
        case '&': return "and";
        case '|': return "or";
        case '^': return "xor";
        default: return "unknown";
    }
}

static void wiring_select(Net *n,CoreFunction *f,ClockDesign *d) {
    int skip=d!=NULL,registers=d?d->registers:0,inputs[MAX_PARAMS]={0};
    int *widths=om_alloc(((size_t)registers+1)*sizeof(int));
    int *wanted=om_alloc((size_t)n->count*sizeof(int));
    for(int j=skip;j<f->params;j++) inputs[j-skip]=net_width(f->locals[j]);
    if(d) {
        for(Node *p=record_decls[d->state]->child;p;p=p->next) {
            widths[p->slot]=net_width(p->declared);
            for(int k=0;k<widths[p->slot];k++)
                wiring_root(n,wanted,n->output.fields[p->slot].pin[k]);
        }
    } else {
        wiring_root(n,wanted,n->output.fail);
        for(int k=0;k<net_width(net_payload(f->result));k++)
            wiring_root(n,wanted,n->output.pin[k]);
    }
    om_wiring_open(n->count-1);
    for(int base=(n->count-1)/ROUTE_BATCH*ROUTE_BATCH;base>=0;base-=ROUTE_BATCH) {
        int roots[ROUTE_BATCH],selected[ROUTE_RESULTS],count=0,size=n->count-base;
        LogicCell rows[ROUTE_BATCH];
        if(size>ROUTE_BATCH) size=ROUTE_BATCH;
        for(int j=0;j<size;j++) {
            NetGate *g=n->gates+base+j;
            rows[j]=(LogicCell){.form=wiring_kind(g->op),.idx=base+j,.x=g->a,.y=g->b,.sel=g->select};
            if(wanted[base+j]) roots[count++]=base+j;
        }
        int used=om_wiring_block(base,rows,size,roots,count,inputs,f->params-skip,widths,registers,selected);
        for(int j=0;j<used;j++) {
            int pin=selected[j];
            if(pin<base) { wanted[pin]=1; continue; }
            NetGate *g=n->gates+pin;
            if(g->live) om_fail("E_NET_ROUTE","같은 선이 두 번 선택됐습니다.");
            g->live=1;
            if(pin<2||g->op=='q'||g->op=='i') continue;
            n->live++;
            if(!d && g->depth>n->depth) n->depth=g->depth;
        }
        for(int j=0;j<count;j++)
            if(!n->gates[roots[j]].live) om_fail("E_NET_ROUTE","필요한 선이 누락됐습니다.");
    }
}

static Net *wiring_compile_net(int entry) {
    portable_core=1;
    compile_core(entry);
    Net *n=om_alloc(sizeof(*n));
    n->count=2; n->gates[1].value=1;
    n->active=om_alloc((size_t)function_count*sizeof(int));
    CoreFunction *f=&core_functions[entry];
    n->inputs=om_alloc(((size_t)f->params+1)*sizeof(NetWord));
    for(int j=0;j<f->params;j++) {
        location(functions[entry].inputs[j]);
        for(int k=0;k<net_width(f->locals[j]);k++)
            n->inputs[j].pin[k]=net_new(n,'i',j,k);
    }
    n->output=net_call(n,entry,n->inputs,NULL,0);
    for(int k=0;k<net_width(net_payload(f->result));k++)
        n->output.pin[k]=net_mux(n,n->output.fail,0,n->output.pin[k]);
    wiring_select(n,f,NULL);
    return n;
}
