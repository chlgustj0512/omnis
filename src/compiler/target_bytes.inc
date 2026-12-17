/* Refine the scoped worker only, conditional on open and one byte read
   succeeding. No file is opened by the checker. Keep the parent's original
   partial result, and never add conditional outcomes to proven failures. */
enum { TARGET_BYTE_STEPS=32768, TARGET_BYTE_COUNT=256 };

static void target_byte_cases(TargetValues *v) {
    CoreInst *launch=core_functions[v->worker.function].code+v->worker.pc;
    CoreFunction *worker=core_functions+launch->a;
    TargetByte source={0};
    TargetSite *faults[TARGET_BYTE_COUNT]={0};
    int results[TARGET_BYTE_COUNT]={0},returned=0,failed=0;
    /* This pass runs last. Reuse the function index and reserve a separate
       total instruction budget. Untested values are unknown, never passes. */
    v->path[0]=v->worker;
    v->steps=v->limited=0; v->until=TARGET_BYTE_STEPS;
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
        if(end==1) { results[n]=1; ++returned; }
        else if(end<0&&trial.fault) { results[n]=-1; faults[n]=trial.fault; ++failed; }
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
    }
    /* Partition the measured values. Use a stride only if at least three
       inputs agree. Values skipped between members retain their own result.
       Two failures are equal only at the very same emitted guard. */
    unsigned char used[TARGET_BYTE_COUNT]={0};
    int shown=0;
    for(int a=0;a<TARGET_BYTE_COUNT;a++) {
        if(used[a]) continue;
        int b=a,step=1;
        while(a+step<TARGET_BYTE_COUNT&&(used[a+step]||results[a+step]!=results[a]||faults[a+step]!=faults[a]))
            ++step;
        while(b+step<TARGET_BYTE_COUNT&&!used[b+step]&&results[b+step]==results[a]&&faults[b+step]==faults[a]) {
            /* Leave the start of a contiguous interval for the next group. */
            if(step>1&&b+step+1<TARGET_BYTE_COUNT&&results[b+step+1]==results[a]&&faults[b+step+1]==faults[a]) break;
            b+=step;
        }
        if(step>1&&b-a<2*step) { b=a; step=1; }
        for(int k=a;k<=b;k+=step) used[k]=1;
        TargetSite *s=faults[a];
        if(json) {
            printf("%s{\"first\":%d,\"last\":%d,\"step\":%d,\"outcome\":\"%s\"",a?",":"",a,b,step,
                   s?"fault":results[a]?"return":"unknown");
            if(s) printf(",\"runtimeIndex\":%d",s->index);
            putchar('}');
        } else if(s&&shown++<8) {
            CoreInst *at=s->function->code+s->pc;
            printf("  바이트 %d",a);
            if(b!=a) printf("~%d",b);
            if(step>1) printf(" (%d 간격)",step);
            printf(" → %s:%d [%s] %s · 중간 명령 %d · %s\n",at->source->filename,at->line,
                   at->source->path_text,s->function->source->name,s->pc,target_reason(s->reason,0));
        }
    }
    if(json) fputs("]}",stdout);
    else if(shown>8) printf("  나머지 중단 구간 %d개는 --json으로 확인하세요.\n",shown-8);
}
