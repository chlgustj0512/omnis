/* One decision per edge, then a terminal decision. No source addresses,
   payload types, branch bindings or diagnostics live in the decision table. */
#ifdef OMNIS_BOOTSTRAP_NATIVE
static int cases_enabled;
static unsigned case_steps,case_calls,case_reuses,case_matches,coverage_calls,coverage_reuses,coverage_cells;
static unsigned char case_memo[F_ARRAY+1][V_STOPPED+1][2][2];
static struct { int length; unsigned char bytes[32]; } complete_shapes[64];
static void begin_case_check(void) {
    cases_enabled=om_cases_available();
    memset(case_memo,0,sizeof(case_memo));
    memset(complete_shapes,0,sizeof(complete_shapes));
}
static int case_decision(CaseTree *tree,Type type,Variant tag) {
    int covered=tree->branch!=NULL,divided=tree->side[0]||tree->side[1];
    Family family=types[type].family;
    unsigned char *slot=&case_memo[family][tag][covered][divided];
    ++case_steps;
    if(*slot) { ++case_reuses; return *slot-1; }
    int expected=!tag?(covered||divided?OM_CASE_OVERLAP:OM_CASE_BIND):
        covered?OM_CASE_EARLIER:family!=variants[tag].family?OM_CASE_WRONG_TYPE:variants[tag].side;
    ++case_calls;
    int answer=om_case_step(family_words[family],variants[tag].word,covered,divided);
    if(answer!=expected) om_fail("E_BIND_PROFILE","경우의 위치 판정이 기준 규칙과 다릅니다.");
    *slot=(unsigned char)(answer+1);
    return answer;
}
/* Preorder. The root plus at most 32 new nodes per source pattern.
   Reuse only whole, byte-identical complete trees. Never reuse an error. */
static unsigned char shape_cells[MAX_NODES*32+1];
static int describe_cases(CaseTree *tree,int pos) {
    if(pos>=(int)sizeof(shape_cells)) om_fail("E_INTERNAL","대조 트리의 크기가 잘못됐습니다.");
    shape_cells[pos++]=(unsigned char)(tree->branch?4:!!tree->side[0]+2*!!tree->side[1]);
    for(int i=0;i<2;++i) if(tree->side[i]) pos=describe_cases(tree->side[i],pos);
    return pos;
}
static int checked_gap(CaseTree *tree,const Variant *path,int depth) {
    ++case_matches;
    int n=describe_cases(tree,0);
    coverage_cells+=(unsigned)n;
    unsigned hash=0;
    if(n<=32) for(int i=0;i<n;++i) hash=hash*31u+shape_cells[i];
    hash%=64;
    if(complete_shapes[hash].length==n && !memcmp(complete_shapes[hash].bytes,shape_cells,n)) {
        ++coverage_reuses;
        if(depth) om_fail("E_BIND_PROFILE","완전한 대조의 재사용 판정이 잘못됐습니다.");
        return 0;
    }
    unsigned char gap[32];
    ++coverage_calls;
    int length=om_case_gap(shape_cells,n,gap);
    if(length!=depth) om_fail("E_BIND_PROFILE","빠진 경우의 깊이가 기준 규칙과 다릅니다.");
    for(int i=0;i<length;++i) if(gap[i]!=variants[path[i]].side)
        om_fail("E_BIND_PROFILE","빠진 경우의 위치가 기준 규칙과 다릅니다.");
    if(!length && n<=32) {
        complete_shapes[hash].length=n;
        memcpy(complete_shapes[hash].bytes,shape_cells,n);
    }
    return length;
}
#endif
static void register_pattern(Node *branch,CaseTree *tree,Type type,Environment *env) {
    for(Pattern *p=branch->pattern;p;p=p->inner) {
        int side=variants[p->tag].side,earlier=tree->branch!=NULL;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        if(cases_enabled) {
            side=case_decision(tree,type,p->tag);
            earlier=side==OM_CASE_EARLIER;
        }
#endif
        if(earlier) om_fail("E_PATTERN","이미 앞의 경우가 이 값을 처리합니다.");
        /* Wrong-family arms retain the original typed error here. */
        type=payload_type(type,p->tag);
        CaseTree **child=&tree->side[side];
        if(!*child) *child=om_alloc(sizeof(**child));
        tree=*child;
    }
    int overlap=tree->branch||tree->side[0]||tree->side[1];
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(cases_enabled) overlap=case_decision(tree,type,V_INVALID)==OM_CASE_OVERLAP;
#endif
    if(overlap) om_fail("E_PATTERN","서로 겹치는 경우입니다.");
    tree->branch=branch;
    if(branch->name) bind(env,branch,type,0);
}
static int first_gap(CaseTree *tree,Type type,Variant *path,int depth,Type *missing) {
    if(!tree) { *missing=type; return depth; }
    if(tree->branch) return 0;
    if(depth>=32 || !types[type].family) om_fail("E_INTERNAL","대조 트리의 깊이 또는 자료형이 잘못됐습니다.");
    for(int tag=V_SOME;tag<=V_STOPPED;++tag) if(variants[tag].family==types[type].family) {
        path[depth]=(Variant)tag;
        int found=first_gap(tree->side[variants[tag].side],payload_type(type,(Variant)tag),path,depth+1,missing);
        if(found) return found;
    }
    return 0;
}
static void require_coverage(CaseTree *tree,Type type) {
    Variant path[32];
    Type missing=TY_NONE;
    int depth=first_gap(tree,type,path,0,&missing);
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(cases_enabled) depth=checked_gap(tree,path,depth);
#endif
    if(!depth) return;
    char example[1024]="";
    for(int i=0;i<depth;++i) {
        if(i) strcat(example,"(");
        strcat(example,variants[path[i]].korean);
    }
    if(missing) strcat(example,"(내용)");
    for(int i=1;i<depth;++i) strcat(example,")");
    om_fail("E_PATTERN","처리하지 않은 경우가 있습니다. 빠진 패턴: %s",example);
}
