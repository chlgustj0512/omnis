/* Check an actual OBC execution. Serialize values only at task and channel
   boundaries. Keep execution-local identities separate from the value hash:
   two independent workers may be admitted in a different order. */
/* Standalone OBC 1/2 stores every origin but only functions have an
   explicit origin index. parse_document orders top-level paths numerically.
   prepare_record_types and check_body each retain their subsequence of
   this order. Decode that partition only for a review; linked OBC 3 has
   explicit indices and can omit unused functions. */
typedef struct { int number; Node *origin; } ReviewRoot;
static int review_order(const void *a,const void *b) {
    return ((const ReviewRoot *)a)->number-((const ReviewRoot *)b)->number;
}
static void review_origins(Node **origins,int count) {
    int records=0;
    for(Type t=FIRST_COMPOUND;t<type_count;t++) if(types[t].family==F_RECORD) records++;
    if(!records) return;
    Allocation *base=allocations;
    size_t used=allocated;
    DocumentIds ids={0};
    int capacity=records+function_count;
    ReviewRoot *rows=om_alloc((size_t)capacity*sizeof(*rows));
    int roots_seen=0;
    for(int k=0;k<count;k++) {
        Node *n=origins[k];
        if(n->id && !document_unique(&ids,count,n->id))
            om_fail("E_TASK_ID","작업 기록에서 원문의 고정 ID가 중복됩니다.");
        if(!strchr(n->path_text,'-')) {
            if(roots_seen==capacity) goto invalid;
            /* obc_path already bounded every part to 1..1000000. */
            rows[roots_seen++]=(ReviewRoot){atoi(n->path_text),n};
        }
    }
    qsort(rows,(size_t)roots_seen,sizeof(*rows),review_order);
    int fn=0;
    Type next=FIRST_COMPOUND;
    for(int k=0;k<roots_seen;k++) {
        Node *n=rows[k].origin;
        if(k && rows[k-1].number==rows[k].number) goto invalid;
        if(fn<function_count && functions[fn].node->document_index==n->document_index) {
            fn++;
            continue;
        }
        while(next<type_count && types[next].family!=F_RECORD) next++;
        if(next==type_count) goto invalid;
        Node *record=record_decls[next++];
        record->id=n->id;
        record->path_text=n->path_text;
    }
    if(fn!=function_count) goto invalid;
    for(;next<type_count;next++) if(types[next].family==F_RECORD) goto invalid;
    release_since(base,used);
    return;
invalid:
    om_fail("E_TASK_ID","작업 기록에서 함수와 묶음의 선언 위치를 확인할 수 없습니다.");
}
/* Include nominal identity even when no payload is present. Keep the
   declaration order within the type (e.g. both result arms), never
   the package slot, pointer or local type number. Stop at each named
   record. Actual fields are visited by result_tree_node, so recursive
   schemas cannot cause a recursive walk of the entire definition. */
static int review_record_paths;
static void review_declarations(Buffer *out,Type t,int *started) {
    if(types[t].family==F_PLAIN) return;
    if(types[t].family!=F_RECORD) {
        review_declarations(out,types[t].first,started);
        review_declarations(out,types[t].second,started);
        return;
    }
    Node *n=record_decls[t];
    append(out,*started?",":",\"recordDeclarations\":[");
    *started=1;
    if(n->id) json_string(out,n->id);
    else {
        /* Only an unedited, byte-identical application may rely on a
           local path. The editor verifies that condition separately. */
        if(n->unit || !n->path_text)
            om_fail("E_TASK_ID","작업 기록에서 묶음의 선언을 찾지 못했습니다.");
        review_record_paths=1;
        append(out,"{\"appPath\":"); json_string(out,n->path_text); append(out,"}");
    }
}
static void review_type(Buffer *out,Type t) {
    int started=0;
    review_declarations(out,t,&started);
    if(started) append(out,"]");
}
static void review_link(Value v) {
    Family family=types[v.type].family;
    const char *kind;
    unsigned serial;
    if(channel_end(family)) {
        core_require(v.payload!=NULL);
        kind="channel"; serial=((Channel *)v.payload)->serial;
    } else if(family==F_TASK||family==F_ISSUE) {
        core_require(v.payload!=NULL);
        kind="ticket"; serial=((TaskReceipt *)v.payload)->serial;
    } else {
        if(!file_effect_trace || (family!=F_FILE_SOURCE&&family!=F_FILE_READER&&family!=F_FILE_RECEIVER))
            om_fail("E_TASK_REVIEW","파일 권한은 파일 입력을 지정한 작업 비교에서 대조할 수 있습니다.");
        kind=family==F_FILE_SOURCE?"grant":family==F_FILE_READER?"reader":"receiver";
        serial=(unsigned)v.boolean;
    }
    review_count();
    char ref[48];
    snprintf(ref,sizeof(ref),"%s[\"%s\",%u]",review_links->length?",":"",kind,serial);
    append(review_links,ref);
}
/* Only a successful byte or chunk read reaches this hook. Match the
   exact slice to the pinned input, even when the app discards the data. */
static void review_file_data(Value option,int chunk) {
    jmp_buf *trap=task_resource_trap;
    task_resource_trap=NULL;
    Allocation *base=allocations;
    size_t used=allocated;
    unsigned char byte=0;
    if(!chunk) byte=(unsigned char)option.number.n;
    const char *data=chunk?option.text:(const char *)&byte;
    printf(",\"readSha256\":\"%s\"",revision_hash(data,chunk?option.length:1));
    release_since(base,used);
    task_resource_trap=trap;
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
        audit_row();
        printf("\"event\":\"input\",\"actor\":%u,\"site\":%d,\"ticket\":%u,\"parameter\":%d",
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
        delivered=frame->values[frame_width(&core_functions[frame->fn])+frame->sp-1];
        core_require(delivered.type==wait->type&&delivered.tag==V_OK);
    }
    audit_row();
    printf("\"event\":\"connection\",\"actor\":%u,\"site\":%d,\"operation\":\"%s\","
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
    /* Paths never enter the trace. The editor holds the exact input
       files open and binds their contents to these one-based positions. */
    int grants=0;
    for(int k=0;k<count;++k) {
        int file=equal(argv[inputs[k]],"--read-file");
        const char *item=file?"":argv[inputs[k]+1];
        if(file) {
            printf("%s%d",grants?",":",\"filePositions\":[",k+1);
            ++grants;
        }
        append_bytes(&request,item,strlen(item)+1);
    }
    if(grants) putchar(']');
    const char *format=grants?"omnis-task-files/1":"omnis-task-review/2";
    if(chunk_pool.enabled) {
        format="omnis-task-chunks/1";
        printf(",\"chunkLimitBytes\":%zu,\"chunkHeaderBytes\":%zu,\"chunkMaxBytes\":%u",
               chunk_pool.limit,sizeof(Allocation),(unsigned)FILE_CHUNK_LIMIT);
    }
    printf(",\"review\":\"%s\",\"quantum\":%u,\"requestSha256\":\"%s\"",
           format,task_quantum,revision_hash(request.data,request.length));
    release_since(base,used);
}
static uint64_t review_begin_ticks,review_ticks;
static void review_usage(void) {
    printf(",\"quantum\":%u,\"usage\":{\"ticksPerSecond\":%llu,\"ticks\":%llu,"
           "\"instructions\":%lu,\"gcPeakBytes\":%zu,\"collections\":%zu}",
           task_quantum,fold_usage.frequency,review_ticks,obc_dispatches,gc_stats.peak,gc_stats.cycles);
}
