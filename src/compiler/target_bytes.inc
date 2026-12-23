/* Refine the scoped worker only, conditional on open and one byte read
   succeeding. No file is opened by the checker. Keep the parent's original
   partial result, and never add conditional outcomes to proven failures. */
enum { TARGET_BYTE_STEPS=32768, TARGET_BYTE_COUNT=256 };

typedef struct { int returned; TargetSite *fault; TargetRange range; } TargetCase;
static int target_case_same(const TargetCase *a,const TargetCase *b) {
    return a->returned==b->returned&&a->fault==b->fault&&
           a->range.function==b->range.function&&a->range.pc==b->range.pc;
}
static void target_byte_cases(TargetValues *v) {
    CoreInst *launch=core_functions[v->worker.function].code+v->worker.pc;
    CoreFunction *worker=core_functions+launch->a;
    TargetByte source={0};
    TargetCase cases[TARGET_BYTE_COUNT]={0};
    int returned=0,failed=0,range_errors=0;
    /* This pass runs last. Reuse the function index and reserve a separate
       total instruction budget. Untested values are unknown, never passes. */
    v->path[0]=v->worker;
    v->steps=v->cells=v->limited=0; v->until=v->cell_limit=TARGET_BYTE_STEPS;
    for(int n=0;n<TARGET_BYTE_COUNT&&v->steps<v->until;n++) {
        TargetByte trial={.input=n};
        v->trial=&trial;
        TargetValue result;
        int end=target_walk(v,launch->a,1,&result);
        v->trial=NULL;
        if(!n) {
            if(!trial.read) return;
            source=trial;
        }
        if(!trial.read||trial.owner!=source.owner||trial.pc!=source.pc||trial.offset!=source.offset)
            continue;
        if(end==1) {
            cases[n].returned=1; ++returned;
            if(result.tags==V_ERR&&result.range.function) {
                cases[n].range=result.range; ++range_errors;
            }
        } else if(end<0&&trial.fault) { cases[n].fault=trial.fault; ++failed; }
        if(n+1<TARGET_BYTE_COUNT&&v->steps==v->until) v->limited=1;
    }
    CoreInst *read=source.owner->code+source.pc;
    Node *n=read->source;
    int json=target_view.json,unknown=TARGET_BYTE_COUNT-returned-failed;
    if(json) {
        printf(",\"byteCases\":{\"condition\":\"scoped-open-and-byte-succeeded\",\"rootTask\":%d,"
               "\"instructions\":%d,\"limited\":%s,\"returned\":%d,\"failed\":%d,\"unknown\":%d,"
               "\"launch\":",target_view.tasks->file_in,v->steps,v->limited?"true":"false",returned,failed,unknown);
        target_call_print(&v->worker);
        if(range_errors) printf(",\"rangeErrors\":%d",range_errors);
        printf(",\"read\":{\"instruction\":%d,\"offset\":\"%lld\",",source.pc,(long long)source.offset);
        print_origin(n,read->line);
        target_field("file",n->filename);
        target_field("function",source.owner->source->name);
        target_field("functionId",source.owner->source->id);
        fputs("},\"ranges\":[",stdout);
    } else {
        printf("작업 %02x에서 시작한 %s · %s:%d [%s] 위치 %lld의 바이트를 읽는 데 성공한 경우\n",
               (unsigned)target_view.tasks->file_in,worker->source->name,n->filename,read->line,n->path_text,(long long)source.offset);
        printf("  본문 반환까지 수치 중단 없음 %d개 · 중단 %d개 · 미확인 %d개 (파일 끝과 읽기 실패 제외)\n",
               returned,failed,unknown);
        if(range_errors) printf("  반환 중 처리 가능한 범위 실패 %d개\n",range_errors);
    }
    /* Partition the measured values. Use a stride only if at least three
       inputs agree. Values skipped between members retain their own result.
       Two failures are equal only at the very same emitted guard. */
    unsigned char used[TARGET_BYTE_COUNT]={0};
    int shown=0;
    for(int a=0;a<TARGET_BYTE_COUNT;a++) {
        if(used[a]) continue;
        int b=a,step=1;
        while(a+step<TARGET_BYTE_COUNT&&(used[a+step]||!target_case_same(cases+a+step,cases+a)))
            ++step;
        while(b+step<TARGET_BYTE_COUNT&&!used[b+step]&&target_case_same(cases+b+step,cases+a)) {
            /* Leave the start of a contiguous interval for the next group. */
            if(step>1&&b+step+1<TARGET_BYTE_COUNT&&target_case_same(cases+b+step+1,cases+a)) break;
            b+=step;
        }
        if(step>1&&b-a<2*step) { b=a; step=1; }
        for(int k=a;k<=b;k+=step) used[k]=1;
        TargetSite *s=cases[a].fault;
        TargetRange range=cases[a].range;
        if(json) {
            printf("%s{\"first\":%d,\"last\":%d,\"step\":%d,\"outcome\":\"%s\"",a?",":"",a,b,step,
                   s?"fault":cases[a].returned?"return":"unknown");
            if(s) printf(",\"runtimeIndex\":%d",s->index);
            if(range.function) { target_field("error","E_RANGE"); target_range_origin(range); }
            putchar('}');
        } else if((s||range.function)&&shown++<8) {
            printf("  바이트 %d",a);
            if(b!=a) printf("~%d",b);
            if(step>1) printf(" (%d 간격)",step);
            if(range.function) {
                fputs(" → 실패 반환 E_RANGE",stdout); target_range_origin(range); putchar('\n');
                continue;
            }
            CoreInst *at=s->function->code+s->pc;
            printf(" → %s:%d [%s] %s · 중간 명령 %d · %s\n",at->source->filename,at->line,
                   at->source->path_text,s->function->source->name,s->pc,target_reason(s->reason,0));
        }
    }
    if(json) fputs("]}",stdout);
    else if(shown>8) printf("  나머지 구간 %d개는 --json으로 확인하세요.\n",shown-8);
}
