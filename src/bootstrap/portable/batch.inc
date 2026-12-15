/* A verified image, a list of independent data-only calls, one atomic report.
   Reuse the goal/probe evaluator, including its typed result serialization.
   No effectful images or file grants. No results printed on a failing case. */
#ifdef OM_PROBE_OBSERVERS
/* Observe only run_prepared_entry. The GC counters also include the prepared
   input values. Never restart the image-wide instruction budget for a sample. */
typedef struct {
    LARGE_INTEGER time;
    unsigned long instructions;
#ifdef OM_VALUE_INPUTS
    unsigned long unboxed;
#endif
    size_t peak, collections;
#ifdef OM_REGION_FRAMES
    size_t allocations, bytes;
#endif
} BatchUsage;
static BatchUsage batch_usage_rows[OM_ITEM_LIMIT];
static int batch_measured;
static void batch_start(int k) {
    if(k!=batch_measured||k>=OM_ITEM_LIMIT) om_fail("E_INTERNAL","실행 측정 순서가 다릅니다.");
    BatchUsage *row=&batch_usage_rows[k];
    row->instructions=obc_dispatches;
#ifdef OM_REGION_FRAMES
    row->allocations=om_memory.allocations;
    row->bytes=om_memory.allocated_bytes;
#endif
#ifdef OM_VALUE_INPUTS
    row->unboxed=om_inputs_count;
#endif
    if(!QueryPerformanceCounter(&row->time)) om_fail("E_CLOCK","실행 시간을 읽을 수 없습니다.");
}
static void batch_end(void) {
    LARGE_INTEGER end;
    if(!QueryPerformanceCounter(&end)) om_fail("E_CLOCK","실행 시간을 읽을 수 없습니다.");
    BatchUsage *row=&batch_usage_rows[batch_measured++];
    if(end.QuadPart<row->time.QuadPart || obc_dispatches<row->instructions)
        om_fail("E_INTERNAL","실행 측정값이 거꾸로 갔습니다.");
    row->time.QuadPart=end.QuadPart-row->time.QuadPart;
    row->instructions=obc_dispatches-row->instructions;
#ifdef OM_REGION_FRAMES
    row->allocations=om_memory.allocations-row->allocations;
    row->bytes=om_memory.allocated_bytes-row->bytes;
#endif
#ifdef OM_VALUE_INPUTS
    row->unboxed=om_inputs_count-row->unboxed;
#endif
    row->peak=gc_stats.peak;
    row->collections=gc_stats.cycles;
}
static void batch_emit_usage(Buffer *out,int count) {
    LARGE_INTEGER freq;
    if(count!=batch_measured || !QueryPerformanceFrequency(&freq) || freq.QuadPart<=0)
        om_fail("E_CLOCK","측정 횟수 또는 시계 주파수를 확인할 수 없습니다.");
    char line[192];
    snprintf(line,sizeof(line),",\"usage\":{\"ticksPerSecond\":%lld,\"samples\":[",freq.QuadPart);
    append(out,line);
    for(int i=0;i<count;i++) {
        BatchUsage *row=&batch_usage_rows[i];
        snprintf(line,sizeof(line),"%s{\"ticks\":%lld,\"instructions\":%lu,\"gcPeakBytes\":%zu,\"collections\":%zu",
                 i?",":"",row->time.QuadPart,row->instructions,row->peak,row->collections);
        append(out,line);
#ifdef OM_REGION_FRAMES
        if(om_memory.report) {
            snprintf(line,sizeof(line),",\"allocations\":%zu,\"allocatedBytes\":%zu",
                     row->allocations,row->bytes);
            append(out,line);
        }
#endif
#ifdef OM_VALUE_INPUTS
        if(om_inputs_active) {
            append(out,",\"unboxedInputs\":");
            integer_text(out,(int)row->unboxed);
        }
#endif
        append(out,"}");
    }
    append(out,"]}");
}
#endif
#ifdef OM_REGION_FRAMES
/* Reserve a single result area for the largest proved input. Only owned
   text and state snapshots survive each probe, so the next call can reuse it. */
static void batch_bound_outputs(OmRegionPlan *plan,const Probes *batch,const int *entries) {
    if(!plan->outputs) return;
    OmRegionSpace *space=&plan->space;
    om_region_cases=om_alloc((size_t)batch->count*sizeof(*om_region_cases));
    for(int k=0;k<batch->count;++k) {
        const Probe *r=batch->rows+k;
        int fn=entries[k];
        OmRegionCase *row=om_region_cases+k;
        row->input=plan->nodes[fn].output_input;
        if(!row->input) continue;
        unsigned long start=steps;
        for(int i=0;i<r->argc;++i)
            row->literals[i]=entry_data(r->args[i],functions[fn].inputs[i]->declared);
        row->cost=steps-start;
        steps=start;
        const Expr *source=row->literals[row->input-1];
        if(source->kind!=EX_LIST) om_fail("E_ENTRY_DATA","결과 개수를 계산할 목록 입력이 필요합니다.");
        row->length=source->length;
        row->result=core_functions[fn].result;
        if(row->length) {
            size_t size=om_region_cell_bytes(row->result);
            if(row->length>MEMORY_LIMIT/size || row->length>=(1u<<27))
                om_fail("E_RESOURCE","결과 목록이 한 목록의 저장 한도를 넘었습니다.");
            size_t bytes=sizeof(Allocation)+sizeof(ListStorage)+(size_t)row->length*size;
            if(bytes>space->output_bytes) space->output_bytes=bytes;
        }
        if(row->length>space->capacity) space->capacity=row->length;
    }
}
#endif
static _Noreturn void batch_usage(void) {
    om_fail("E_ARGUMENT","omnis run-many 파일.obc [--expect 파일지문] "
#ifdef OM_PROBE_OBSERVERS
            "[--usage] "
#endif
#ifdef OM_VALUE_INPUTS
#ifdef OM_REGION_FRAMES
            "[--unbox-inputs | --region] "
#else
            "[--unbox-inputs] "
#endif
#endif
            "--case 함수 [--arg 값 ...] [--case 함수 ...]");
}
static int portable_batch(int argc,wchar_t **argv) {
    if(argc<5) batch_usage();
    const char *path=utf8(argv[2]);
    int at=3;
    const char *expected=NULL;
    if(!wcscmp(argv[at],L"--expect")) {
        if(at+2>=argc) batch_usage();
        expected=utf8(argv[at+1]);
        at+=2;
    }
#ifdef OM_PROBE_OBSERVERS
    int measure=at<argc&&!wcscmp(argv[at],L"--usage");
    if(measure) ++at;
#endif
#ifdef OM_VALUE_INPUTS
    int unbox=at<argc&&!wcscmp(argv[at],L"--unbox-inputs");
    if(unbox) ++at;
#endif
#ifdef OM_REGION_FRAMES
    int region=at<argc && !wcscmp(argv[at],L"--region");
    if(region) {
        if(unbox) batch_usage();
        ++at;
    }
    OmRegionPlan plan={0};
    int entries[OM_ITEM_LIMIT];
#endif
    Probes *batch=om_alloc(sizeof(*batch));
    while(at<argc) {
        if(wcscmp(argv[at++],L"--case")||at>=argc||!*argv[at]||!wcsncmp(argv[at],L"--",2)) batch_usage();
        const wchar_t *entry=argv[at++];
        probe_parse(batch,entry,argc,argv,&at);
        Probe *r=batch->rows+batch->count-1;
        if(r->keep||r->want) batch_usage();
    }
    if(!batch->count) batch_usage();
    tool_document_location(path);
    size_t size;
    const char *image=read_file_bytes(path,ONS_LIMIT,&size);
    const char *hash=revision_hash(image,size);
    if(expected&&!equal(expected,hash))
        om_fail("E_EXPECT","검산할 실행 파일의 지문이 달라졌습니다.");
    open_standalone_checker(NULL,NULL);
    /* The embedded contracts VM already owns this checker instance. */
    load_obc(image,size);
    /* The source effect graph is not carried by an OBC. Only allow images
       whose verified feature set excludes tasks and all resource lifetimes. */
    if(task_types_present()||scope_features_present())
        om_fail("E_BATCH_EFFECT","작업이나 외부 자원을 사용하는 실행 파일은 개별 실행으로 검산하세요.");
    for(int i=0;i<batch->count;++i) {
        Probe *r=batch->rows+i;
        int fn=find_callable(r->entry);
#ifdef OM_REGION_FRAMES
        if(region) entries[i]=fn;
#endif
        if(functions[fn].params!=r->argc)
            om_fail("E_ENTRY","%d번째 검산의 입력 수가 맞지 않습니다.",i+1);
    }
#ifdef OM_VALUE_INPUTS
    if(unbox) om_input_prepare();
#endif
#ifdef OM_REGION_FRAMES
    if(region) {
        om_region_plan(&plan,entries,batch->count);
        om_region_require(&plan);
        batch_bound_outputs(&plan,batch,entries);
        om_region_reserve(&plan.space);
    }
#endif
#ifdef OM_PROBE_OBSERVERS
    if(measure) {
        batch_measured=0;
        om_before_probe=batch_start;
        om_after_probe=batch_end;
    }
#endif
    probes_run(batch,0);
#ifdef OM_PROBE_OBSERVERS
    om_before_probe=NULL;
    om_after_probe=NULL;
#endif
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-batch/1\",\"imageSha256\":");json_string(&out,hash);
    append(&out,",\"results\":[");
    for(int i=0;i<batch->count;++i) {
        Probe *r=batch->rows+i;
        if(i) append(&out,",");
        append(&out,"{\"entry\":");json_string(&out,r->entry);
        append(&out,",\"args\":[");
        for(int j=0;j<r->argc;++j) {
            if(j) append(&out,",");
            json_string(&out,r->args[j]);
        }
        append(&out,"],\"type\":");json_string(&out,r->type);
        append(&out,",\"value\":");json_string(&out,r->before);
        append(&out,",\"state\":");json_string(&out,project_hash(r->state));
        append(&out,"}");
    }
    append(&out,"]");
#ifdef OM_PROBE_OBSERVERS
    if(measure) batch_emit_usage(&out,batch->count);
#endif
#ifdef OM_REGION_FRAMES
    if(region) {
        core_require(om_region_pool.completed==batch->count && !om_region_running);
        append(&out,",\"region\":");
        om_region_summary(&out,&plan);
        if(plan.outputs) {
            char row[160];
            snprintf(row,sizeof(row),",\"outputCapacity\":%u,\"outputBytes\":%zu,\"outputItems\":%zu",
                     plan.space.capacity,plan.space.output_bytes,om_region_items);
            append(&out,row);
        }
        append(&out,",\"guardedCalls\":");
        integer_text(&out,om_region_pool.completed);
        append(&out,"}");
    }
#endif
#ifdef OM_VALUE_INPUTS
    om_inputs_active=0;
#endif
    append(&out,"}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","묶음 실행 결과를 출력하지 못했습니다.");
    return 0;
}
