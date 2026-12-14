/* Exact, read-only comparison of alternative literal edits.
   Compute the smallest common subexpression in the resolved, unoptimized
   syntax. It must be total for these constants. No calls, variables, user
   callbacks, division, partial states or sampled inputs are evaluated. */
typedef struct {
    Expr *atom[32],*root;
    unsigned count;
    size_t visits;
} LiteralComparison;

static void comparison_step(LiteralComparison *s) {
    if(++s->visits>262144u)
        om_fail("E_RESOURCE","정수 후보 비교 한도를 넘었습니다.");
}
static unsigned comparison_root(LiteralComparison *s,Expr *e) {
    if(!e)return 0;
    comparison_step(s);
    for(unsigned k=0;k<s->count;++k)if(s->atom[k]==e)return 1;
    unsigned n=comparison_root(s,e->left);
    n+=comparison_root(s,e->right);
    for(int k=0;k<e->argc;k++)n+=comparison_root(s,e->arguments[k].value);
    for(Expr *v=e->elements;v;v=v->next_element)n+=comparison_root(s,v);
    if(!s->root&&n==s->count)s->root=e;
    return n;
}
static int comparison_total(LiteralComparison *s,Expr *e) {
    if(!e||e->type!=TY_INTEGER)return 0;
    comparison_step(s);
    if(integer_atom(e))return 1;
    if(e->kind==EX_UNARY)
        return (equal(e->name,"-")||equal(e->name,"+"))&&comparison_total(s,e->left);
    return e->kind==EX_BINARY&&(equal(e->name,"+")||equal(e->name,"-")||equal(e->name,"*"))
        &&comparison_total(s,e->left)&&comparison_total(s,e->right);
}
static Number comparison_value(LiteralComparison *s,Expr *e,Expr *replace,Number after) {
    comparison_step(s);
    if(e==replace)return after;
    if(integer_atom(e))return item_literal(e);
    Number left=comparison_value(s,e->left,replace,after);
    if(e->kind==EX_UNARY)return equal(e->name,"-")?num_neg(left):left;
    Number right=comparison_value(s,e->right,replace,after);
    return num_binary(e->name,left,right);
}
/* All sites and positions are scoped to one verified snapshot. --set
   flags denote alternatives, NOT one simultaneous multi-edit. */
static int portable_comparison(int argc,wchar_t **argv) {
    ProjectRequest *q=project_args(argc,argv,PROJECT_PLAN);
    if(q->probes||q->relative||q->count<2||q->count>32)
        om_fail("E_COMPARE_ARGUMENT","같은 문장에 --set과 --at로 대안 2~32개를 지정하세요.");
    Project p={.literals=1};
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    project_open(&p,q);
    ProjectEdit *first=q->changes;
    ProjectSite site=project_site(&p,first->site);
    location(site.node);
    if(!num_compare(first->before,first->after))om_fail("E_COMPARE_INERT","기존과 새 정수가 같습니다.");
    LiteralComparison s={.count=(unsigned)q->count};
    LiteralTable *t=site.table;
    for(unsigned k=0;k<s.count;++k) {
        ProjectEdit *v=q->changes+k;
        if(v->site!=first->site||num_compare(first->before,v->before)||num_compare(first->after,v->after))
            om_fail("E_COMPARE_SCOPE","같은 문장과 같은 정수 변경만 비교할 수 있습니다.");
        if(!v->want||v->want>t->count)om_fail("E_INDEX","각 대안의 정수 순번을 확인하세요.");
        Expr *e=t->entry[v->want-1].atom;
        if(num_compare(item_literal(e),v->before))om_fail("E_COMPARE_STALE","지정한 위치의 기존 값이 다릅니다.");
        for(unsigned j=0;j<k;++j)if(s.atom[j]==e)
            om_fail("E_COMPARE_DUPLICATE","같은 위치가 두 번 지정됐습니다.");
        s.atom[k]=e;
    }
    if(comparison_root(&s,site.node->expr)!=s.count||!s.root)
        om_fail("E_COMPARE_SCOPE","공통 계산을 찾을 수 없습니다.");
    int total=comparison_total(&s,s.root);
    int same=total,changed=0;
    Number base={0},first_value={0};
    Buffer b={0};
    append(&b,"{\"format\":\"omnis-alternatives/1\",\"session\":");json_string(&b,p.session);
    append(&b,",\"packageId\":");json_string(&b,p.base->libs[site.node->unit].id);
    append(&b,",\"site\":");project_row(&b,&p,first->site);append(&b,"}");
    append(&b,",\"old\":");json_string(&b,num_text(first->before));
    append(&b,",\"new\":");json_string(&b,num_text(first->after));
    if(total) {
        base=comparison_value(&s,s.root,NULL,first->after);
        append(&b,",\"before\":");json_string(&b,num_text(base));
    }
    append(&b,",\"alternatives\":[");
    for(unsigned k=0;k<s.count;k++) {
        unsigned pos=q->changes[k].want;
        if(k)append(&b,",");
        append(&b,"{\"position\":");integer_text(&b,(int)pos);
        append(&b,",\"path\":");json_string(&b,t->entry[pos-1].path);
        if(total) {
            Allocation *mark=allocations;
            size_t used=allocated;
            Number v=comparison_value(&s,s.root,s.atom[k],first->after);
            if(k==0) {
                first_value=v;
                changed=num_compare(base,v)!=0;
            } else if(num_compare(first_value,v))same=0;
            Allocation *end=allocations;size_t bytes=allocated;
            append(&b,",\"after\":");json_string(&b,num_text(v));
            if(k)discard_between(mark,used,end,bytes);
        }
        append(&b,"}");
    }
    append(&b,"],\"status\":");
    json_string(&b,!total?"unproven":!same?"distinct-values":!changed?"inert":"same-value");
    append(&b,"}");
    if(puts(b.data)==EOF||fflush(stdout))om_fail("E_IO","정수 대안 비교 결과를 출력할 수 없습니다.");
    return 0;
}
