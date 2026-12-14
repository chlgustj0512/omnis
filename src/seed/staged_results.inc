/* Only the first untransferred result is needed for the exit decision.
   Its expression and the next input stay on the current checking stack.
   No expression, name, or document pointer is sent to the checked VM. */
typedef struct {
    Expr *expression;
    int first,next;
} StageSite;
enum { ST_CALL,ST_ASSEMBLE,ST_ELEMENT,ST_BORROW,ST_ADMIT };
enum { ST_EMPTY,ST_EARLIER,ST_CURRENT,ST_REJECT };
#ifdef OMNIS_BOOTSTRAP_NATIVE
static unsigned stage_steps,stage_calls,stage_reuses;
static int explain_results,stage_enabled;
static unsigned char stage_memo[5][2][2][2];
static void begin_stages(void) {
    stage_enabled=om_stages_available();
    memset(stage_memo,0,sizeof(stage_memo));
}
static void explain_stage(const StageSite *site) {
    if(!explain_results || !site) return;
    Expr *e=site->expression;
    if(e->kind==EX_CALL) {
        Node *first=e->arguments[site->first].site.declaration;
        Node *next=e->arguments[site->next].site.declaration;
        om_fail("E_UNHANDLED","'%s' 호출에서 %d번째로 쓴 입력 '%s'의 결과가 대기 중입니다. %d번째 입력 '%s'에서 실패를 전파하면 앞의 결과가 사라집니다. 먼저 실패 가능한 계산을 확인하세요.",
                e->ref.declaration->name,site->first+1,first->name,site->next+1,next->name);
    }
    if(e->kind==EX_RECORD || e->kind==EX_COPY) {
        const char *first=site->first<0?"복사 원본":e->arguments[site->first].site.declaration->name;
        om_fail("E_UNHANDLED","묶음의 '%s'에 확인할 결과가 남았습니다. '%s' 칸을 준비하다가 실패하면 앞의 결과가 사라집니다.",
                first,e->arguments[site->next].site.declaration->name);
    }
    if(e->kind==EX_LIST)
        om_fail("E_UNHANDLED","모음의 %d번째 값에 확인할 결과가 남았습니다. %d번째 값을 준비하다가 실패하면 앞의 결과가 사라집니다.",
                site->first+1,site->next+1);
    om_fail("E_UNHANDLED","모음의 앞선 값에 확인할 결과가 남았습니다. 뒤의 계산에서 실패를 전파하기 전에 먼저 처리하세요.");
}
#endif
static int stage_decision(int mode,int waiting,int pending,int stored) {
    int expected=(mode==ST_ADMIT && pending && !stored)?ST_REJECT:
                 waiting?ST_EARLIER:(pending && mode!=ST_ADMIT && mode!=ST_BORROW)?ST_CURRENT:ST_EMPTY;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(stage_enabled) {
        static const char *const names[]={"call","assemble","element","borrow","admission"};
        ++stage_steps;
        unsigned char *m=&stage_memo[mode][!!waiting][!!pending][!!stored];
        if(*m) { ++stage_reuses; return *m-1; }
        ++stage_calls;
        int answer=om_stage_decision(names[mode],waiting,pending,stored);
        if(answer!=expected) om_fail("E_BIND_PROFILE","입력 준비 중에 남는 결과가 기준 규칙과 다릅니다.");
        *m=(unsigned char)(answer+1);
        return answer;
    }
#endif
    return expected;
}
static const StageSite *stage_after(StageSite *here,const StageSite *waiting,int mode,int index,int pending) {
    int choice=stage_decision(mode,waiting!=NULL,pending,0);
    if(choice==ST_EARLIER) return waiting;
    if(choice==ST_EMPTY) return NULL;
    if(choice!=ST_CURRENT) om_fail("E_INTERNAL","입력 준비 경로를 확인할 수 없습니다.");
    here->first=index;
    return here;
}
