/* Closed means that the following sibling is unreachable, not that a
   value was returned. A jump closes this body but can reopen an outer loop.
   The seed's rules also serve as independent guards on the compiled checker.
   No document pointer or source location belongs to a decision cache. */
#ifdef OMNIS_BOOTSTRAP_NATIVE
static int path_enabled;
static unsigned path_statements,path_conditions,path_loops,path_calls,path_reuses;
static unsigned char path_actions[2][K_FIELD+1][2],path_arms[2][625],path_modes[4][4][2][2][2];
static void begin_path_check(void) {
    path_enabled=om_paths_available();
    memset(path_actions,0,sizeof(path_actions));
    memset(path_arms,0,sizeof(path_arms));
    memset(path_modes,0,sizeof(path_modes));
}
static int guard_path(unsigned char *slot,int answer,int witness) {
    ++path_calls;
    if(answer!=witness) om_fail("E_BIND_PROFILE","흐름 검사기의 응답이 문장의 실행 경로와 다릅니다.");
    *slot=(unsigned char)(answer+1);
    return answer;
}
#endif

static void require_arms(Node *node,int three) {
    /* There are at most three distinct legal arms. Four are sufficient
       to locate the first error, even in a very long invalid statement. */
    Node *rows[4];
    int count=0,seen=0,answer=0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    const char *names[4];
    int key=0;
#endif
    for(Node *b=node->child;b && count<4;b=b->next) {
        int bit=b->kind==K_THEN?1:b->kind==K_ELSE?2:b->kind==K_UNKNOWN?4:0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        key=key*5+(bit==4?3:bit?bit:4);
        names[count]=bit?kind_names[b->kind]:"invalid";
#endif
        rows[count++]=b;
        if(!answer && (!bit || (bit==4 && !three) || (seen&bit))) answer=count;
        seen|=bit;
    }
    if(!answer) answer=(seen&3)!=3?5:three && !(seen&4)?6:0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(path_enabled) {
        ++path_conditions;
        unsigned char *slot=&path_arms[three][key];
        if(*slot) { ++path_reuses; answer=*slot-1; }
        else answer=guard_path(slot,om_path_arms(three,names,count),answer);
    }
#endif
    if(answer && answer<=4) {
        location(rows[answer-1]);
        om_fail("E_STRUCTURE","조건 종류에 맞는 갈래를 한 번씩 지정하세요.");
    }
    location(node);
    if(answer==5) om_fail("E_STRUCTURE","조건에 참일때와 거짓일때가 모두 필요합니다.");
    if(answer==6) om_fail("E_STRUCTURE","논리 조건에 모름일때 갈래가 필요합니다.");
}

static int closes_loop(Node *n,int body_ends) {
    /* Only literal evidence counts. In particular a variable that happens
       to hold true at the first iteration is not an unconditional loop. */
    int fact=0;
    if(n->mode==LOOP_EACH && n->expr->kind==EX_LIST && n->expr->length) fact=1;
    if(n->mode==LOOP_TIMES && n->expr->kind==EX_VALUE && n->expr->value.number.sign>0) fact=2;
    if(n->mode==LOOP_WHILE && n->expr->kind==EX_VALUE && n->expr->value.boolean==LOGIC_TRUE) fact=3;
    int enters=n->mode==LOOP_FOREVER || fact;
    int ends=!n->has_break && ((body_ends && !n->has_continue) ||
                               n->mode==LOOP_FOREVER || n->mode==LOOP_WHILE);
    int answer=!enters?0:ends?2:1;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(path_enabled) {
        static const char *const evidence[]={"none","nonempty","positive","true"};
        ++path_loops;
        unsigned char *slot=&path_modes[n->mode][fact][body_ends][n->has_break][n->has_continue];
        if(*slot) { ++path_reuses; answer=*slot-1; }
        else answer=guard_path(slot,om_path_loop(loop_modes[n->mode],evidence[fact],body_ends,
                                                 n->has_break,n->has_continue),answer);
    }
#endif
    n->first_iteration=answer!=0;
    return answer==2;
}

static int closes_statement(Node *node,int ended,int open) {
    Kind k=node->kind;
    int closes=k==K_RETURN || k==K_BREAK || k==K_CONTINUE ||
               ((k==K_IF || k==K_MATCH || k==K_LOOP) && !open);
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(path_enabled) {
        ++path_statements;
        unsigned char *slot=&path_actions[ended][k][open];
        int answer;
        if(*slot) { ++path_reuses; answer=*slot-1; }
        else answer=guard_path(slot,om_path_statement(ended,kind_names[k],open),
                               ended?OM_PATH_UNREACHABLE:closes?OM_PATH_STOP:OM_PATH_NEXT);
        ended=answer==OM_PATH_UNREACHABLE;
        closes=answer==OM_PATH_STOP;
    }
#endif
    if(ended) om_fail("E_UNREACHABLE","반환 뒤에는 실행할 문장을 둘 수 없습니다.");
    return closes;
}
