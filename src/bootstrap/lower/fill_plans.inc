/* Only pure decisions are memoized. The declaration slots and every
   pointer in a plan are valid solely during one check_document traversal. */
typedef struct { int ready,count; Node **fields; } FillPlan;
static FillPlan fill_plans[MAX_NODES][2];
static unsigned char arities[MAX_PARAMS+1][MAX_PARAMS+1],fills[2][2][2];
static unsigned arity_checks,fill_checks,fill_builds,fill_reuses,fill_required;
static int planned_fills;
static void begin_fill_check(void) {
    planned_fills=om_fills_available();
    if(!planned_fills) return;
    memset(arities,0,sizeof(arities));
    memset(fills,0,sizeof(fills));
    memset(fill_plans,0,sizeof(fill_plans));
}
static int check_arity(int expected,int supplied) {
    ++arity_checks;
    if(supplied>MAX_PARAMS) return om_arity_ok(expected,supplied);
    unsigned char *memo=&arities[expected][supplied];
    if(!*memo) *memo=(unsigned char)(1+om_arity_ok(expected,supplied));
    return *memo-1;
}
static int check_fill(int input,int named,int used) {
    ++fill_checks;
    unsigned char *memo=&fills[input][named][used];
    if(!*memo) *memo=(unsigned char)(1+om_fill_decision(input,named,used));
    return *memo-1;
}
static Node *first_missing(Node *record,int copying,const unsigned char *seen) {
    FillPlan *plan=&fill_plans[record->record_type][copying];
    if(!plan->ready) {
        static unsigned char optional[MAX_NODES];
        static Node *fields[MAX_NODES];
        static int slots[MAX_NODES];
        int count=0;
        for(Node *f=record->child;f;f=f->next) {
            optional[count]=types[f->declared].family==F_OPTION;
            fields[count++]=f;
        }
        plan->count=om_required_fields(copying,optional,count,slots);
        if(plan->count) plan->fields=om_alloc((size_t)plan->count*sizeof(Node *));
        for(int i=0;i<plan->count;++i) plan->fields[i]=fields[slots[i]];
        plan->ready=1;
        ++fill_builds;
    } else ++fill_reuses;
    for(int i=0;i<plan->count;++i) {
        ++fill_required;
        Node *field=plan->fields[i];
        if(!seen[field->slot]) return field;
    }
    return NULL;
}
