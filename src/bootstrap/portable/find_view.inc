/* A short index and a selection must describe precisely the same verified
   --operands document, including its target and any linked libraries. */
typedef struct {
    const char *stamp;
    OmFindRow q,*queries;
    int signatures,many;
    int slot,rows;
    unsigned char *used;
    int *sites;
} FindView;
static void find_check(int ok) {
    if(!ok) om_fail("E_QUERY","결과 자료형 번호와 입력 자료형 목록을 확인하세요. 예: 1 [1,1] +");
}
static int find_number(const char **p) {
    int n=0;
    find_check(**p>='1' && **p<='9');
    while(**p>='0' && **p<='9') {
        n=10*n+(**p-'0');
        find_check(n<MAX_NODES);
        ++*p;
    }
    return n;
}
static void find_parse(OmFindRow *q,wchar_t **args) {
    const char *result=utf8(args[0]),*inputs=utf8(args[1]);
    q->token=utf8(args[2]);
    q->result=find_number(&result);
    find_check(!*result && *inputs=='[');
    ++inputs;
    if(*inputs!=']') {
        q->first=find_number(&inputs);
        if(*inputs==',') { ++inputs;q->second=find_number(&inputs); }
    }
    find_check(*inputs==']' && !inputs[1]);
}
static int find_options(FindView *v,int available,wchar_t **args,int many) {
    if(available<(many?2:4)) om_fail("E_ARGUMENT","검색할 판본 지문과 조건을 지정하세요.");
    v->stamp=utf8(args[0]);
    if(!many) { find_parse(&v->q,args+1);return 4; }
    const char *p=utf8(args[1]);
    v->many=find_number(&p);
    find_check(!*p && v->many<=OM_FIND_LIMIT);
    if(available<2+3*v->many) om_fail("E_ARGUMENT","조건마다 결과번호, 입력목록, 값을 지정하세요.");
    v->queries=om_alloc((size_t)v->many*sizeof(*v->queries));
    for(int j=0;j<v->many;++j) find_parse(v->queries+j,args+2+3*j);
    return 2+3*v->many;
}
static void find_add_types(Buffer *b,const FindView *v,int index) {
    append(b,",\"types\":[");
    int n=0;
    for(Type k=1;k<type_count;++k) {
        if(index?!v->used[k]:(k!=v->q.result && k!=v->q.first && k!=v->q.second)) continue;
        if(n++) append(b,",");
        append(b,"[");integer_text(b,k);append(b,",");json_string(b,type_name(k));append(b,"]");
    }
    append(b,"]");
}
static void find_batch(const FindView *v,const OmFindRow *rows,int n,int *total,int *selected) {
    int pc=0,matched=om_find_rows(&v->q,rows,n,&pc),count=0,at=0;
    for(int i=0;i<n;++i) {
        const OmFindRow *r=rows+i;
        if(r->result==v->q.result && r->first==v->q.first && r->second==v->q.second &&
           equal(r->token,v->q.token)) { ++count;at=r->pc; }
    }
    operand_require(count==matched && pc==(count==1?at:0));
    if(matched==1) *selected=pc;
    *total+=matched;
}
/* Use the actual type identities. Two modules can give different types
   the same name. Preserve first occurrence order without quadratic scans. */
typedef struct FindShape { int result,a,b; struct FindShape *next; } FindShape;
static void find_signatures(Buffer *out,const FindView *v) {
    FindShape **seen=om_alloc(MAX_NODES*sizeof(*seen));
    const CoreFunction *f=v->slot?core_functions+v->slot-1:NULL;
    append(out,",\"signatures\":[");
    int count=0;
    for(int pc=0;f && pc<f->count;++pc) {
        CoreInst *i=f->code+pc;
        if(i->op!=IR_CONST && i->op!=IR_UNARY && i->op!=IR_BINARY) continue;
        int t=i->type,a=i->op==IR_CONST?0:i->a,b=i->op==IR_BINARY?i->b:0;
        unsigned bucket=((unsigned)t*65599u+(unsigned)a*31u+(unsigned)b)%MAX_NODES;
        FindShape *r=seen[bucket];
        while(r && !(r->result==t && r->a==a && r->b==b)) r=r->next;
        if(r) continue;
        r=om_alloc(sizeof(*r));*r=(FindShape){t,a,b,seen[bucket]};seen[bucket]=r;
        if(count++) append(out,",");
        append(out,"[");integer_text(out,t);
        if(a) { append(out,",");integer_text(out,a); }
        if(b) { append(out,",");integer_text(out,b); }
        append(out,"]");
    }
    append(out,"]");
}
static Buffer find_one(const FindView *v,const char *target,const char *artifact,const char *key) {
    Buffer b={0};
    const int ids[]={v->q.result,v->q.first,v->q.second};
    for(int j=0;j<3;++j) find_check(ids[j]<type_count && (ids[j]<FIRST_COMPOUND || v->used[ids[j]]));
    CoreFunction *f=v->slot?core_functions+v->slot-1:NULL;
    OmFindRow rows[OM_FIND_LIMIT];char bits[OM_FIND_LIMIT][67];
    int n=0,total=0,pc=0;
    for(int k=0;f && k<f->count;++k) {
        CoreInst *i=f->code+k;
        if(i->op!=IR_CONST && i->op!=IR_UNARY && i->op!=IR_BINARY) continue;
        rows[n]=(OmFindRow){k+1,i->type,i->op==IR_CONST?0:i->a,i->op==IR_BINARY?i->b:0,
                           layout_operand_token(i,bits[n])};
        if(++n==OM_FIND_LIMIT) { find_batch(v,rows,n,&total,&pc);n=0; }
    }
    if(n) find_batch(v,rows,n,&total,&pc);
    if(total!=1) {
        append(&b,"{\"status\":\"unresolved\",\"reason\":");
        json_string(&b,!f?"E_OMITTED":total?"E_MULTIPLE":"E_MISSING");
    } else {
        operand_require(f && pc>0 && pc<=f->count);
        CoreInst *i=f->code+pc-1;
        append(&b,"{\"status\":\"selected\",\"session\":");json_string(&b,key);
        append(&b,",\"target\":");json_string(&b,target);
        append(&b,",\"artifact\":");json_string(&b,artifact);
        append(&b,",\"site\":{\"site\":");integer_text(&b,v->sites[i->source->document_index]);
        layout_show_node(&b,i->source);append(&b,"},\"pc\":");integer_text(&b,pc);
        append(&b,",\"instructionLine\":");integer_text(&b,i->line);
        append(&b,",\"type\":");integer_text(&b,i->type);
        append(&b,",\"value\":");json_string(&b,v->q.token);
        append(&b,",\"inputs\":[");
        if(v->q.first) integer_text(&b,v->q.first);
        if(v->q.second) { append(&b,",");integer_text(&b,v->q.second); }
        append(&b,"]");find_add_types(&b,v,0);
    }
    append(&b,"}");return b;
}
static void find_result(Buffer *doc,const FindView *v,const char *target,const char *artifact) {
    const char *key=revision_hash(doc->data,doc->length);
    Buffer b={0};
    if(!v->stamp) {
        append(&b,v->signatures?"{\"format\":\"omnis-signatures/1\",\"session\":":"{\"format\":\"omnis-operand-index/1\",\"session\":");json_string(&b,key);
        append(&b,",\"target\":");json_string(&b,target);
        append(&b,",\"kept\":");append(&b,v->slot?"true":"false");
        append(&b,",\"rows\":");integer_text(&b,v->rows);
        find_add_types(&b,v,1);
        if(v->signatures) find_signatures(&b,v);
        append(&b,"}");*doc=b;return;
    }
    if(!equal(key,v->stamp)) om_fail("E_SNAPSHOT","조회한 함수나 판본이 다릅니다. --index로 다시 확인하세요.");
    if(!v->many) { *doc=find_one(v,target,artifact,key);return; }
    /* One immutable verified image, one check of its full operand digest.
       Buffer the whole reply: a bad later request exposes no partial result. */
    append(&b,"{\"format\":\"omnis-find-many/1\",\"session\":");json_string(&b,key);
    append(&b,",\"target\":");json_string(&b,target);
    append(&b,",\"results\":[");
    FindView q=*v;
    for(int i=0;i<v->many;++i) {
        q.q=v->queries[i];
        Buffer answer=find_one(&q,target,artifact,key);
        if(i) append(&b,",");
        append_bytes(&b,answer.data,answer.length);
    }
    append(&b,"]}");*doc=b;
}
