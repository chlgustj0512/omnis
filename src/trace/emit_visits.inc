/* This report indexes the result rows of the *same* run-examples response.
   The input manifest has no expected results, target selection or code. */
static void om_visit_emit(Buffer *out,int samples) {
    const OmVisits *t=om_visits;
    if(!t||t->sample||t->finished!=samples||t->started!=samples)
        om_fail("E_INTERNAL","완료되지 않은 입력 예시가 있습니다.");
    append(out,",\"trace\":{\"format\":\"omnis-visited-statements/1\",\"columns\":[\"case\",\"instructions\",\"literalLoads\"],\"statements\":[");
    int seen=0,nodes_seen=0;
    unsigned char covered[OM_ITEM_LIMIT]={0};
    for(int k=0;k<t->origins;++k) {
        const OmVisitedStatement *item=&t->statements[k];
        if(!item->origin) continue;
        const Node *n=item->origin,*owner=functions[item->fn].node;
        if(nodes_seen++) append(out,",");
        append(out,"{\"id\":"); json_string(out,n->id);
        append(out,",\"path\":"); json_string(out,n->path_text);
        append(out,",\"functionId\":"); json_string(out,owner->id);
        append(out,",\"function\":"); json_string(out,functions[item->fn].name);
        if(owner->module) { append(out,",\"module\":"); json_string(out,owner->module); }
        append(out,",\"visits\":[");
        int prev=0;
        for(int r=item->first;r;r=t->visits[r].next) {
            if(r<1||r>t->count||++seen>t->count)
                om_fail("E_INTERNAL","실행 경로의 연결이 유효하지 않습니다.");
            const OmVisit *v=&t->visits[r];
            if(v->sample<=prev||v->sample>samples||v->count<=0||v->loads<0||v->loads>v->count)
                om_fail("E_INTERNAL","실행 경로의 집계가 맞지 않습니다.");
            if(prev) append(out,",");
            char triple[64];
            snprintf(triple,sizeof(triple),"[%d,%d,%d]",v->sample,v->count,v->loads);
            append(out,triple);
            covered[v->sample-1]=1;
            prev=v->sample;
        }
        append(out,"]}");
    }
    if(seen!=t->count) om_fail("E_INTERNAL","실행 경로가 누락됐습니다.");
    for(int k=0;k<samples;++k)
        if(!covered[k]) om_fail("E_INTERNAL","입력 예시의 경로가 없습니다.");
    append(out,"]");
    write_flow_index(out,"pairs",seen);
    append(out,"}");
}
