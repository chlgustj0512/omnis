/* Aggregation for one verified image, kept outside the guest stack.
   No per-dispatch allocation, I/O, value inspection or address in output. */
#define OM_VISIT_CAP 65536
typedef struct {
    int sample, count, loads, next;
} OmVisit;
typedef struct {
    const Node *origin;
    int fn, first, last;
} OmVisitedStatement;
typedef struct {
    OmVisitedStatement *statements;
    int origins;
    OmVisit visits[OM_VISIT_CAP+1]; /* zero means no link */
    int sample, started, finished, count;
} OmVisits;

static OmVisits *om_visits;
/* Optional observers bracket the same verified call, outside the dispatch loop.
   They never inspect values and need no per-instruction tracing table. */
#define OM_PROBE_OBSERVERS 1
static void (*om_before_probe)(int);
static void (*om_after_probe)(void);
static void om_visit_begin(int k) {
    if(om_before_probe) om_before_probe(k);
    if(!om_visits) return;
    if(om_visits->sample || k!=om_visits->finished || k!=om_visits->started)
        om_fail("E_INTERNAL","입력 예시의 기록 순서가 맞지 않습니다.");
    om_visits->sample=++om_visits->started;
}
static void om_visit_end(void) {
    if(om_after_probe) om_after_probe();
    if(!om_visits) return;
    if(!om_visits->sample || om_visits->sample!=om_visits->finished+1)
        om_fail("E_INTERNAL","실행 경로를 닫을 수 없습니다.");
    om_visits->sample=0;
    ++om_visits->finished;
}
static void om_visit_record(int fn,const CoreInst *i) {
    OmVisits *t=om_visits;
    const Node *n=i->source;
    if(!n||n->unit||n->document_index<0||n->document_index>=t->origins||!n->id||
       fn<0||fn>=function_count||!functions[fn].node||!functions[fn].node->id)
        om_fail("E_INTERNAL","실행 명령의 문장 또는 함수 고정 번호가 없습니다.");
    OmVisitedStatement *item=&t->statements[n->document_index];
    if(!item->origin) { item->origin=n; item->fn=fn; }
    else if(item->origin!=n||item->fn!=fn)
        om_fail("E_INTERNAL","명령의 문장과 함수가 서로 맞지 않습니다.");
    OmVisit *v=&t->visits[item->last];
    if(v->sample!=t->sample) {
        if(t->count>=OM_VISIT_CAP)
            om_fail("E_RESOURCE","문장과 입력 예시의 조합이 65536개를 넘었습니다.");
        int next=++t->count;
        if(item->last) v->next=next;
        else item->first=next;
        item->last=next;
        v=&t->visits[next];
        v->sample=t->sample;
    }
    /* Dispatches are bounded by the VM's existing 16M-instruction budget. */
    ++v->count;
    v->loads+=(i->op==IR_CONST);
}
