/* Check an actual OBC execution. Serialize values only at task and channel
   boundaries. Keep execution-local identities separate from the value hash:
   two independent workers may be admitted in a different order. */
static void review_link(Value v) {
    Family family=types[v.type].family;
    if(!channel_end(family)&&family!=F_TASK&&family!=F_ISSUE)
        om_fail("E_TASK_REVIEW","작업 비교에서 파일 권한을 대조할 수 없습니다.");
    core_require(v.payload!=NULL);
    review_count();
    int channel=channel_end(family);
    unsigned serial=channel?((Channel *)v.payload)->serial:((TaskReceipt *)v.payload)->serial;
    char ref[48];
    snprintf(ref,sizeof(ref),"%s[\"%s\",%u]",review_links->length?",":"",channel?"channel":"ticket",serial);
    append(review_links,ref);
}
static void review_value(Value v) {
    /* A failed observation must stop the command, not turn into guest
       cancellation or reduce the guest's remaining fuel. */
    jmp_buf *trap=task_resource_trap;
    task_resource_trap=NULL;
    Allocation *base=allocations;
    size_t used=allocated;
    unsigned long saved=steps;
    Buffer tree={0},scalar={0},links={0};
    steps=0;
    review_links=&links;
    result_tree_node(&tree,&scalar,v,0,0);
    review_links=NULL;
    printf(",\"dataSha256\":\"%s\",\"links\":[%s]",revision_hash(tree.data,tree.length),links.data?links.data:"");
    release_since(base,used);
    steps=saved;
    task_resource_trap=trap;
}
static void review_arguments(CoreMachine *m,CoreInst *i,Value *args,int accepted) {
    int site=trace_site(i);
    for(int k=0;k<i->b+i->c;++k) {
        review_count();
        int slot=k<i->b?i->arg_slots[k]:-1;
        /* OBC inputs retain their declared type and binding slot, not a
           second copy of the source node. Never trace a placeholder. */
        printf("{\"event\":\"input\",\"actor\":%u,\"site\":%d,\"ticket\":%u,\"parameter\":%d",
               m->serial,site,accepted?task_stats.started:0,slot);
        review_value(args[k]);
        puts("}");
    }
}
static void review_channel(CoreMachine *m,CoreInst *i,Value *args,Value result) {
    static const char *const names[]={"open","direct","sender","arm","send","receive","close","recover"};
    if(i->c==CH_CODE) return; /* Pure conversion from error to text. */
    core_require(i->c>=0&&i->c<CH_CODE);
    review_count();
    int success=i->c==CH_SENDER||result.tag==V_OK;
    Channel *ch=i->c<=CH_DIRECT?(success?(Channel *)result.payload:NULL):(Channel *)args[0].payload;
    int site=trace_site(i),peer_site=-1;
    CoreMachine *rx=NULL;
    Value delivered={0};
    if(i->c==CH_SEND&&success&&ch->direct) {
        /* The sender completed BOTH operations. The receiver will resume
           after its receive instruction without dispatching it again. */
        rx=ch->owner[CH_RX];
        core_require(rx!=NULL);
        CoreFrame *frame=core_frame(rx,rx->depth);
        core_require(frame->pc>0);
        CoreInst *wait=&core_functions[frame->fn].code[frame->pc-1];
        core_require(wait->op==IR_CHANNEL&&wait->c==CH_RECEIVE);
        peer_site=trace_site(wait);
        core_require(frame->sp>0);
        delivered=frame->values[core_functions[frame->fn].slots+frame->sp-1];
        core_require(delivered.type==wait->type&&delivered.tag==V_OK);
    }
    printf("{\"event\":\"connection\",\"actor\":%u,\"site\":%d,\"operation\":\"%s\","
           "\"channel\":%u,\"ok\":%s",m->serial,site,names[i->c],ch?ch->serial:0,success?"true":"false");
    if(rx) printf(",\"receiver\":%u,\"receiveSite\":%d",rx->serial,peer_site);
    review_value(result);
    if(i->c==CH_SEND) {
        fputs(",\"sent\":{\"type\":",stdout);
        print_core_string(types[args[1].type].spelling);
        review_value(args[1]);
        putchar('}');
    }
    if(success&&(rx||i->c==CH_RECEIVE||i->c==CH_RECOVER)) {
        Value message=unwrap(rx?delivered:result);
        fputs(",\"received\":{\"type\":",stdout);
        print_core_string(types[message.type].spelling);
        review_value(message);
        putchar('}');
    }
    puts("}");
}
static void review_request(const char *entry,char **argv,const int *inputs,int count) {
    Allocation *base=allocations;
    size_t used=allocated;
    Buffer request={0};
    append_bytes(&request,entry,strlen(entry)+1);
    for(int k=0;k<count;++k) {
        const char *item=argv[inputs[k]+1];
        append_bytes(&request,item,strlen(item)+1);
    }
    printf(",\"review\":\"omnis-task-review/1\",\"quantum\":%u,\"requestSha256\":\"%s\"",
           task_quantum,revision_hash(request.data,request.length));
    release_since(base,used);
}
static uint64_t review_begin_ticks,review_ticks;
static void review_usage(void) {
    printf(",\"quantum\":%u,\"usage\":{\"ticksPerSecond\":%llu,\"ticks\":%llu,"
           "\"instructions\":%lu,\"gcPeakBytes\":%zu,\"collections\":%zu}",
           task_quantum,fold_usage.frequency,review_ticks,obc_dispatches,gc_stats.peak,gc_stats.cycles);
}
