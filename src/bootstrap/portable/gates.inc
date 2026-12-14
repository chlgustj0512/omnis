/* Numeric control words compiled by Omnis. No gate identities are decided
   by the hash table. It only looks up the canonical triple on request. */
#include "gate_words.h"
enum { G_SPLIT=8, G_ADD, G_SUB, G_LT, G_SIGN, G_ROWS };
_Static_assert(sizeof gate_words/sizeof gate_words[0]==G_ROWS,"gate plan version");
enum { G_CONSTANT, G_DIRECT, G_INVERSE, G_SHARE, G_BUILD, G_EXPAND, G_ACTIONS };
typedef struct {
    int count,a,b,s,pin;
    CoreInst *at;
} GateExample;
static GateExample gate_examples[4][G_ACTIONS];
static int gate_explaining;

static void gate_invalid(void) {
    om_fail("E_GATE_PLAN","옴니스가 만든 회로 연산표를 확인하세요.");
}

static int gate_observe(Net *n,int op,int action,int a,int b,int s,int pin) {
    if(gate_explaining) {
        GateExample *ex=&gate_examples[op][action];
        if(!ex->count) *ex=(GateExample){.a=a,.b=b,.s=s,.pin=pin,.at=n->at};
        ex->count++;
    }
    return pin;
}

static int gate(Net *n,char op,int a,int b) {
    if(a>b) { int t=a; a=b; b=t; }
    int kind=op=='&'?0:op=='|'?1:op=='^'?2:-1;
    if(kind<0 || a<0 || b>=n->count) gate_invalid();
    NetGate *right=n->gates+b;
    /* 00, 01, 0b, 11, 1b, aa, ab, 1 XOR (1 XOR b). */
    int shape=a==0?(b<2?b:2):a==1?(b==1?3:
        (op=='^'&&right->op=='^'&&right->a==1?7:4)):(a==b?5:6);
    int action=gate_words[n->four_state*4+kind][shape];
    if(action<2) return gate_observe(n,kind,G_CONSTANT,a,b,-1,action);
    if(action<4) return gate_observe(n,kind,G_DIRECT,a,b,-1,action==2?a:b);
    if(action==4 && shape==7) return gate_observe(n,kind,G_INVERSE,a,b,-1,right->b);
    if(action!=5) gate_invalid();

    unsigned h=((unsigned)a*251u+(unsigned)b*65599u+(unsigned)op)%NET_LIMIT;
    for(int k=n->heads[h];k;k=n->gates[k].chain) {
        NetGate *g=&n->gates[k];
        if(g->op==op&&g->a==a&&g->b==b) return gate_observe(n,kind,G_SHARE,a,b,-1,k);
    }
    int k=net_new(n,op,a,b),x=n->gates[a].depth,y=n->gates[b].depth;
    n->gates[k].depth=1+(x>y?x:y);
    n->gates[k].chain=n->heads[h]; n->heads[h]=k;
    return gate_observe(n,kind,G_BUILD,a,b,-1,k);
}
static int net_not(Net *n,int a) { return gate(n,'^',1,a); }
static int net_mux(Net *,int,int,int);

/* Each four-byte instruction writes one fresh slot. Only comparisons
   may invoke a selector, so the plan that expands a selector cannot recur. */
static int gate_recipe(Net *n,int which,int a,int b,int c,int *extra) {
    int slots[12]={0,1,a,b,c};
    const unsigned char *words=gate_words[which];
    for(int j=0;j<gate_widths[which];j+=4) {
        int op=words[j],x=words[j+1],y=words[j+2],z=words[j+3],next=5+j/4;
        if(next>=12||x>=next||y>=next||z>=next) gate_invalid();
        if(op==4) {
            if(extra) *extra=slots[y];
            return slots[x];
        }
        if(op<3) slots[next]=gate(n,"&|^"[op],slots[x],slots[y]);
        else if(op==3 && which>=G_LT) slots[next]=net_mux(n,slots[x],slots[y],slots[z]);
        else gate_invalid();
    }
    gate_invalid(); return 0;
}

static int net_mux(Net *n,int s,int yes,int no) {
    if(s<0||s>=n->count||yes<0||yes>=n->count||no<0||no>=n->count) gate_invalid();
    int shape=2*(s<2?s:2)+(yes==no);
    int action=gate_words[n->four_state*4+3][shape];
    if(action<2) return gate_observe(n,3,G_DIRECT,yes,no,s,action?no:yes);
    if(action==2) {
        int k=gate_recipe(n,G_SPLIT,s,yes,no,NULL);
        return gate_observe(n,3,G_EXPAND,yes,no,s,k);
    }
    if(action!=3) gate_invalid();
    int pin=net_new(n,'?',yes,no);
    n->gates[pin].select=s;
    int depth=n->gates[yes].depth;
    if(n->gates[no].depth>depth) depth=n->gates[no].depth;
    if(n->gates[s].depth>depth) depth=n->gates[s].depth;
    n->gates[pin].depth=depth+1;
    return gate_observe(n,3,G_BUILD,yes,no,s,pin);
}
static int net_less(Net *n,const NetWord *a,const NetWord *b,int width,int sign) {
    int lt=0;
    for(int k=0;k<width;k++)
        lt=gate_recipe(n,sign&&k==width-1?G_SIGN:G_LT,a->pin[k],b->pin[k],lt,NULL);
    return lt;
}
