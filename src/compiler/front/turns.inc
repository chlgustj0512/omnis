/* Inspect the scheduler without walking a frame after it has returned,
   and without keeping a pointer to any machine across a collection. */
#define OMNIS_TASK_TURNS 1
static int trace_turns,quantum_set,channel_budget_set;
static unsigned parse_task_quantum(const char *p) {
    unsigned value=0;
    for(;*p;++p) {
        if(!digit(*p)||value>(TASK_SCOPE_LIMIT-(unsigned)(*p-'0'))/10) {
            value=0; break;
        }
        value=10*value+(unsigned)(*p-'0');
    }
    if(!value) om_fail("E_ARGUMENT","차례당 명령 수는 1~%u 사이의 정수로 지정하세요.",(unsigned)TASK_SCOPE_LIMIT);
    return value;
}
static void trace_turn_position(CoreMachine *m,int status,unsigned long dispatches,int stalled,const TurnPoint *observed) {
    const char *state;
    if(m->closing) state=stalled?"children":"finalize";
    else if(status==CORE_READY) state="yield";
    else if(status==CORE_WAITING) state="wait";
    else if(status==CORE_CHANNEL_WAIT) state=m->channel_sending?"send":"receive";
    else if(status==CORE_CHUNK_WAIT) state="chunk";
    else if(status==CORE_DONE) state="return";
    else state=m->cancel_requested?"cancelled":"resource";
    int pc=-1,site=-1,depth=m->depth;
    if(!m->closing&&(status==CORE_READY||status==CORE_WAITING||
                     status==CORE_CHANNEL_WAIT||status==CORE_CHUNK_WAIT)) {
        CoreFrame *frame=core_frame(m,m->depth);
        pc=frame->pc;
        site=trace_site(&core_functions[frame->fn].code[pc]);
    }
    if(status==CORE_LIMIT&&observed) {
        site=trace_site(observed->at);
        pc=observed->pc; depth=observed->depth;
    }
    printf("{\"event\":\"%s\",\"actor\":%u,\"state\":\"%s\"",
           stalled?"blocked":"turn",m->serial,state);
    if(!stalled) printf(",\"turn\":%u,\"dispatches\":%lu",task_run->stats.turns,dispatches);
    if(!stalled && m->ticket) printf(",\"ticks\":%lu",m->ticks);
    if(status==CORE_LIMIT&&observed) printf(",\"line\":%d",observed->at->line);
    if(pc>=0) printf(",\"site\":%d,\"pc\":%d,\"depth\":%d",site,pc,depth);
    if(m->closing&&stalled) {
        int comma=0;
        fputs(",\"children\":[",stdout);
        for(CoreMachine *child=task_run->head;child;child=child->next) if(child->owner==m) {
            printf("%s%u",comma?",":"",child->serial); comma=1;
        }
        putchar(']');
    } else if(status==CORE_WAITING) {
        printf(",\"ticket\":%u",((TaskReceipt *)m->waiting)->serial);
    } else if(status==CORE_CHANNEL_WAIT) {
        Channel *ch=m->channel_wait;
        CoreMachine *peer=ch->owner[m->channel_sending?CH_RX:CH_TX];
        printf(",\"channel\":%u,\"direct\":%s,\"buffered\":%s",ch->serial,
               ch->direct?"true":"false",ch->item.type?"true":"false");
        /* A handle can be in transit. Never infer a peer from its creator. */
        if(peer) printf(",\"peer\":%u",peer->serial);
    }
    puts("}");
}
static void trace_task_turn(CoreMachine *m,int status,unsigned long dispatches,const TurnPoint *observed) {
    trace_turn_position(m,status,dispatches,0,observed);
}
static void report_task_stall(void) {
    /* Report an actual suspended instruction, never the last instruction
       of an unrelated task that happened to finish in the previous round. */
    CoreMachine *focus=NULL;
    for(CoreMachine *m=task_run->head;m;m=m->next) {
        int wait=m->closing?m->closing:m->waiting?CORE_WAITING:CORE_CHANNEL_WAIT;
        if(task_trace) trace_turn_position(m,wait,0,1,NULL);
        if(!m->closing&&(!focus||(!focus->channel_wait&&m->channel_wait))) focus=m;
    }
    if(!focus) return;
    CoreFrame *frame=core_frame(focus,focus->depth);
    location(core_functions[frame->fn].code[frame->pc].source);
    if(focus->channel_wait)
        om_fail("E_TASK_CYCLE","작업 %u의 연결 %u에서 %s 대기 중입니다. 더 진행할 작업이 없습니다. trace-tasks로 전체 대기를 확인하세요.",
                focus->serial,focus->channel_wait->serial,focus->channel_sending?"보내기":"받기");
    om_fail("E_TASK_CYCLE","작업 %u가 작업표 %u의 완료를 기다립니다. 더 진행할 작업이 없습니다. trace-tasks로 전체 대기를 확인하세요.",
            focus->serial,((TaskReceipt *)focus->waiting)->serial);
}
static int task_trace_options(int argc,wchar_t **argv) {
    task_trace=1;
    trace_turns=argc>3&&!wcscmp(argv[3],L"--turns");
    if(trace_turns) task_observer=trace_task_turn;
    return trace_turns?4:3;
}
static int task_execution_option(const char *key,const char *value,int allow_quantum) {
    if(allow_quantum&&!quantum_set&&equal(key,"--task-quantum")) {
        task_quantum=parse_task_quantum(value); quantum_set=1;
        return 1;
    }
    if((equal(key,"--channel-bytes")&&!channel_budget_set)||(equal(key,"--chunk-bytes")&&!chunk_pool.enabled)) {
        int chunks=equal(key,"--chunk-bytes");
        const char *p=value; size_t bytes=0;
        if(!*p) om_fail("E_ARGUMENT","메모리 예산을 지정하세요.");
        for(;*p;++p) {
            if(!digit(*p)||bytes>(MEMORY_LIMIT-(unsigned)(*p-'0'))/10)
                om_fail(chunks?"E_CHUNK_BUDGET":"E_CHANNEL_BUDGET","예산은 0~134217728 사이의 바이트 수입니다.");
            bytes=10*bytes+(unsigned)(*p-'0');
        }
        if(chunks) { chunk_pool.enabled=1; chunk_pool.limit=bytes; }
        else { channel_budget=bytes; channel_budget_set=1; }
        return 1;
    }
    return 0;
}
static void begin_task_trace(void) {
    task_stall=report_task_stall;
    if(task_trace&&(quantum_set||trace_turns))
        printf("{\"event\":\"schedule\",\"quantum\":%u,\"scheduled\":%s}\n",task_quantum,task_program()?"true":"false");
}
static void trace_execution_result(const char *value,int watching) {
    printf(",\"started\":%u,\"peak\":%u,\"waits\":%u,\"turns\":%u",
           task_run->stats.started,task_run->stats.peak,task_run->stats.waits,task_run->stats.turns);
    if(task_trace&&(quantum_set||trace_turns))
        printf(",\"dispatches\":%lu",task_run->dispatches);
    if(task_audit) audit_counts();
    if(task_run->channel_serial) printf(",\"channelParks\":%u",task_run->channel_parks);
    if(file_trace||watching||operand_trace) printf(",\"fileObservations\":%u",file_observations);
    if(operand_trace) printf(",\"operandDefinitions\":%u",operand_count);
    if(watching) printf(",\"valueReads\":%u,\"valueWrites\":%u",watch_reads,watch_writes);
    if(chunk_pool.enabled) printf(",\"chunkLimitBytes\":%zu,\"chunkPeakBytes\":%zu,\"chunkParks\":%u,\"chunkRefusals\":%u",
                                 chunk_pool.limit,chunk_pool.peak,chunk_pool.parks,chunk_pool.refusals);
    fputs(",\"value\":",stdout);
    print_core_string(value); puts("}");
}
