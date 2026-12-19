/* Up to 64 independent result obligations per word. A boundary owns the
   scope mask, the compiled rules own the decision. Answers never include a
   name, ID, slot base or a document pointer. The seed checks them against
   its original order: remaining elements, staged input, first lost slot. */
enum { RF_RETURN,RF_PROPAGATE,RF_BREAK,RF_CONTINUE,RF_SCOPE,RF_REPLACE };
enum { RF_TAIL=65,RF_STAGED,RF_JUMP_TAIL };
#ifdef OMNIS_BOOTSTRAP_NATIVE
static int results_enabled;
static unsigned result_changes,result_merges,result_boundaries,result_words,result_calls,result_reuses;
typedef struct { uint64_t before,mask,after; int operation; } ChangeMemo;
typedef struct {
    uint64_t pending,leaving;
    int action,tails,outer,own,staged,answer;
} ExitMemo;
static ChangeMemo result_ops[128];
static ExitMemo result_exits[128];
static unsigned result_index(uint64_t x,uint64_t y,unsigned tag) {
    uint64_t h=x*UINT64_C(0x9e3779b97f4a7c15)+y*UINT64_C(0xc2b2ae3d27d4eb4f);
    return (unsigned)((h^(h>>24)^(h>>57)^tag)&127);
}
static void begin_result_check(void) {
    results_enabled=om_results_available();
    memset(result_ops,0,sizeof(result_ops));
    memset(result_exits,0,sizeof(result_exits));
}
#endif
static uint64_t change_obligations(uint64_t before,uint64_t mask,int retain) {
    uint64_t expected=retain?(before|mask):(before&~mask);
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(results_enabled) {
        ++result_changes;
        int op=retain?1:2;
        ChangeMemo *m=&result_ops[result_index(before,mask,(unsigned)op)];
        if(m->operation==op && m->before==before && m->mask==mask) { ++result_reuses; return m->after; }
        ++result_calls;
        uint64_t answer=om_result_change(before,mask,retain);
        if(answer!=expected) om_fail("E_BIND_PROFILE","처리할 결과의 변경이 기준 규칙과 다릅니다.");
        *m=(ChangeMemo){before,mask,answer,op};
        return answer;
    }
#endif
    return expected;
}
/* Union the obligations of continuing paths. The return value detects
   the loop fixed point without comparing pointers or scratch capacity. */
static int merge_paths(ResultFlow *into,const ResultFlow *other) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(results_enabled) ++result_merges;
#endif
    int changed=0;
    const OwnedResult *rows=pending_rows(other);
    for(int j=0;j<other->count;++j) {
        ResultFields *target=pending_fields(into,rows[j].owner,1);
        for(int i=0;i<RF_WORDS;++i) if(rows[j].fields.bits[i]) {
            uint64_t before=target->bits[i];
            target->bits[i]=change_obligations(before,rows[j].fields.bits[i],1);
            changed|=target->bits[i]!=before;
        }
    }
    return changed;
}
static int reference_boundary(int action,int tails,int outer,int own,int staged,uint64_t pending,uint64_t leaving) {
    if(action==RF_RETURN || action==RF_PROPAGATE) {
        if(tails) return RF_TAIL;
        if(staged) return RF_STAGED;
    } else if(action==RF_BREAK || action==RF_CONTINUE) {
        if(tails>outer+(action==RF_CONTINUE?own:0)) return RF_JUMP_TAIL;
    }
    uint64_t lost=pending&leaving;
    if(!lost) return 0;
    int slot=1;
    while(!(lost&1)) { ++slot; lost>>=1; }
    return slot;
}
static int result_boundary(int action,int tails,int outer,int own,int staged,uint64_t pending,uint64_t leaving) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(results_enabled) {
        static const char *const names[]={"return","propagate","break","continue","scope","replace"};
        ++result_words;
        unsigned tag=(unsigned)(action*19+tails*13+outer*7+own*3+staged);
        ExitMemo *m=&result_exits[result_index(pending,leaving,tag)];
        if(m->action==action+1 && m->tails==tails && m->outer==outer && m->own==own &&
           m->staged==staged && m->pending==pending && m->leaving==leaving) {
            ++result_reuses;
            return m->answer;
        }
        ++result_calls;
        int answer=om_result_leave(names[action],tails,outer,own,staged,pending,leaving);
        if(answer!=reference_boundary(action,tails,outer,own,staged,pending,leaving))
            om_fail("E_BIND_PROFILE","경로를 떠날 때의 미처리 결과 판정이 기준 규칙과 다릅니다.");
        *m=(ExitMemo){pending,leaving,action+1,tails,outer,own,staged,answer};
        return answer;
    }
#endif
    return reference_boundary(action,tails,outer,own,staged,pending,leaving);
}
/* Select the first departing owner in declaration order. Non-slot
   obligations (unfinished lists and staged arguments) have priority even
   on an empty path. A jump can leave several nested scopes at once. */
static void check_leaving(const ResultFlow *flow,int action,const StageSite *staged,const LoopFlow *to,const Node *binding) {
    if(binding && !traits[binding->binding_type].width) return;
    const OwnedResult *rows=pending_rows(flow),*lost=NULL;
    if(binding) {
        int pos=owner_position(flow,binding);
        if(pos<flow->count && rows[pos].owner==binding) lost=&rows[pos];
    } else for(int i=0;i<flow->count;++i) {
        if(to) {
            const Node *n=rows[i].owner;
            while(n && n!=to->node) n=n->parent;
            if(!n) continue;
        }
        lost=&rows[i]; break;
    }
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(results_enabled) ++result_boundaries;
#endif
    uint64_t pending=lost?first_result_word(&lost->fields):0;
    if(lost && !pending) om_fail("E_INTERNAL","처리가 끝난 결과가 남아 있습니다.");
    int answer=result_boundary(action,flow->pending_tail,to?to->base_tail:0,to?to->own_tail:0,
                               staged!=NULL,pending,UINT64_MAX);
    if(answer==RF_TAIL) om_fail("E_UNHANDLED","목록에 아직 처리하지 않은 결과가 남을 수 있습니다.");
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(answer==RF_STAGED) explain_stage(staged);
#endif
    if(answer==RF_STAGED) om_fail("E_UNHANDLED","앞서 계산한 함수 인자를 전달하기 전에 전파가 일어날 수 있습니다. 실패 가능한 계산을 먼저 처리하세요.");
    if(answer==RF_JUMP_TAIL) om_fail("E_UNHANDLED","반복을 벗어나면 목록의 나머지 결과가 처리되지 않습니다.");
    if(answer) {
        if(!lost) om_fail("E_INTERNAL","처리할 결과의 선언을 찾지 못했습니다.");
        om_fail("E_UNHANDLED","'%s'에 담긴 결과를 처리하거나 넘기기 전에 이 경로가 끝나거나 값이 바뀝니다.",lost->owner->name);
    }
}
