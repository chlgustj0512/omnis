/* Each record is closed where its target actually starts. Independent handles
   support nested, overlapping, and cross-batch forward branches. */
enum RvTest { RV_ALWAYS, RV_SAME, RV_DIFFERENT, RV_AT_LEAST };
typedef struct { int pc,kind,a,b; } RvLocal;
typedef struct RvFixups {
    int count,total,pending,data[RV_BATCH*3],args[RV_BATCH][3];
} RvFixups;

static void rv_branch_check(int ok) {
    if(!ok) om_fail("E_RV_BRANCH","조건 이동의 종류, 시작 또는 끝이 일치하지 않습니다.");
}
static void rv_resolve(RvEmit *e) {
    RvFixups *r=e->fixups;
    if(!r->count) return;
    int result[2*RV_BATCH],end=e->pc;
    om_addresses(1,r->total,r->data,r->count,result);
    for(int i=0;i<r->count;i++) {
        int *row=r->data+3*i,*a=r->args[i];
        int test=row[0],fn=result[i],delta=result[r->count+i];
        rv_branch_check(row[1]+delta==row[2] && row[2]>=0 && row[2]<r->total);
        rv_branch_check((test==RV_ALWAYS && fn==0) || (test==RV_SAME && fn==0) ||
                        (test==RV_DIFFERENT && fn==1) || (test==RV_AT_LEAST && fn==5));
        rv_branch_check(test==RV_ALWAYS || (delta>4 && delta<4096));
        e->pc=row[1];
        rv_fields(e,test==RV_ALWAYS?FORM_J:FORM_B,0,a[0],fn,a[1],a[2],delta);
    }
    e->pc=end;
    r->count=0;
}

static void rv_queue(RvEmit *e,int pc,int kind,int rd,int a,int b,int target) {
    RvFixups *r=e->fixups;
    rv_branch_check(pc>=0 && pc<e->pc && r && r->count<RV_BATCH);
    int pos=r->count++;
    int *row=r->data+3*pos,*v=r->args[pos];
    row[0]=kind; row[1]=pc; row[2]=target;
    v[0]=rd; v[1]=a; v[2]=b;
    if(r->count==RV_BATCH) rv_resolve(e);
}

static void rv_j(RvEmit *e,int rd,int target) {
    if(e->omit) return;
    int pc=e->pc;
    rv_word(e,0);
    if(e->code) rv_queue(e,pc,RV_ALWAYS,rd,0,0,target);
}

static RvLocal rv_when(RvEmit *e,enum RvTest kind,int a,int b) {
    rv_branch_check(kind!=RV_ALWAYS);
    RvLocal marker={e->omit?-1:e->pc,kind,a,b};
    rv_word(e,0);
    if(e->code && !e->omit) ++e->fixups->pending;
    return marker;
}

static void rv_here(RvEmit *e,RvLocal *marker) {
    rv_branch_check(marker->kind!=RV_ALWAYS && ((marker->pc<0)==!!e->omit));
    if(!e->omit && e->code) {
        rv_branch_check(e->fixups->pending>0);
        --e->fixups->pending;
        rv_queue(e,marker->pc,marker->kind,0,marker->a,marker->b,e->pc);
    }
    marker->kind=RV_ALWAYS;
}

#define RV_OVER(test,a,b,...) do { RvLocal hop=rv_when(e,(test),(a),(b)); \
    __VA_ARGS__; rv_here(e,&hop); } while(0)
