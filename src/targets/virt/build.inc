static int virt_block_size(const char *value) {
    int n=0;
    for(const char *s=value;*s;s++) {
        if(*s<'0'||*s>'9'||(n=n*10+(*s-'0'))>65536)
            om_fail("E_ARGUMENT","--uart-block에는 1부터 65536까지의 바이트 수를 지정하세요.");
    }
    if(!n) om_fail("E_ARGUMENT","--uart-block은 빈 입력을 받지 않습니다.");
    return n;
}

static void virt_ranges(const RvTrace *trace,unsigned extent) {
    fputs(",\"ranges\":[",stdout);
    for(int j=0;j<trace->length;j++) {
        const RvRange *r=trace->rows+j;
        printf("%s{\"start\":%u,\"end\":%u,\"kind\":\"%s\"",j?",":"",
               VIRT_BASE+r->first,VIRT_BASE+r->end,
               r->instruction?"statement":r->fn>=0?"frame":"startup");
        if(r->fn>=0) {
            Node *n=trace->code[r->fn].source;
            fputs(",\"function\":",stdout);
            print_core_string(n->name);
            if(n->module) { fputs(",\"module\":",stdout); print_core_string(n->module); }
            printf(",\"unit\":%d,",n->unit);
            if(r->instruction) print_origin_for(r->instruction->source,r->instruction->line,trace->multiple);
            else print_origin_for(n,n->line,trace->multiple);
        }
        putchar('}');
    }
    if(extent>(unsigned)trace->bytes)
        printf(",{\"start\":%u,\"end\":%u,\"kind\":\"padding\"}",VIRT_BASE+trace->bytes,VIRT_BASE+extent);
    putchar(']');
}
/* Type indexes belong to this image. Keep declaration and field origins
   alongside the bit ranges so a result can be read without guessing IDs. */
static void vr_manifest(const VirtIO *io) {
    if(!io->words) return;
    int count=0;
    for(Type t=FIRST_COMPOUND;t<type_count;t++) {
        VrWord *w=io->words+t;
        if(!w->bits || w->refs || types[t].family!=F_RECORD) continue;
        if(!count++) printf(",\"records\":{\"format\":\"%s\",\"tag\":%d,\"types\":[",
                            io->max_bits>64?"words/1":"word/1",VR_TAG);
        else putchar(',');
        Node *record=record_decls[t];
        printf("{\"type\":%d,\"bits\":%d,\"name\":",t,w->bits);
        print_core_string(types[t].spelling);
        printf(",\"unit\":%d,",record->unit);
        print_origin(record,record->line);
        fputs(",\"fields\":[",stdout);
        for(Node *n=record->child;n;n=n->next) {
            VrWord *f=io->words+n->declared;
            Type leaf=f->leaf;
            const char *kind=types[leaf].family==F_RECORD?"record":leaf==TY_LOGIC?"logic":
                types[leaf].family==F_FILE_CHUNK?"fileChunk":
                leaf==TY_BOOLEAN?"boolean":bit_width(leaf)?"bits":fixed_unsigned(leaf)?"unsigned":"signed";
            printf("%s{\"name\":",n==record->child?"":",");
            print_core_string(n->name);
            printf(",\"offset\":%u,\"bits\":%d,\"presence\":%d,\"kind\":\"%s\",",
                   (unsigned)w->offset[n->slot],f->bits,f->options,kind);
            if(types[leaf].family==F_RECORD) printf("\"record\":%d,",leaf);
            print_origin(n,n->line);
            putchar('}');
        }
        fputs("]}",stdout);
    }
    if(count && io->max_bits>64) {
        printf("],\"maxBits\":%d,\"scratchBytesPerTask\":%d,"
               "\"channelWords\":{\"base\":%u,\"stride\":%u,\"bytes\":%u},"
               "\"ticketWords\":{\"base\":%u,\"stride\":%u,\"bytes\":%u}}",
               io->max_bits,8*io->scratch,VI_END,8u*io->channel_extra,vr_tickets(io)-VI_END,
               vr_tickets(io),vr_ticket_stride(io),VC_CAP*vr_ticket_stride(io));
    } else if(count) fputs("]}",stdout);
}
static void vt_manifest(VirtTasks *v,const RvEmit *e) {
    printf(",\"sliceUs\":%d,\"traceSwitches\":%s,\"userBase\":%u,\"userEnd\":%u,"
           "\"contextBase\":%u,\"contextBytes\":%u,\"tasks\":[",
           v->slice_us,v->trace?"true":"false",VIRT_BASE+v->complete,VIRT_BASE+vt_end(e->pc),
           VT_CONTEXT,(unsigned)(v->io?VT_MAX_TASKS:v->count)*VT_STRIDE);
    for(int k=0;k<v->count;k++) {
        int fn=v->roots[k];
        Node *n=core_functions[fn].source;
        printf("%s{\"slot\":%d,\"entry\":%u,\"stackBase\":%u,\"stackBytes\":%u,\"name\":",
               k?",":"",k+1,VIRT_BASE+e->functions[fn].start,vt_stack(k),RV_RAM_SIZE);
        print_core_string(v->names[k]);
        if(v->list_reserve) printf(",\"reservedLists\":%d",v->list_writers[fn]?v->list_reserve:0);
        Type record=v->io?vr_result(core_functions[fn].result):0;
        if(record) printf(",\"record\":%d",record);
        int state=v->io&&vc_state_layout(core_functions[fn].result);
        if(state) printf(",\"stateEncoding\":\"tag-word/1\",\"stateTag\":%d",VC_STATE_TAG);
        if(v->io && (state||record||v->io->extended||v->io->tickets||v->io->lists)) {
            fputs(",\"result\":",stdout);
            print_core_string(types[core_functions[fn].result].spelling);
        }
        printf(",\"unit\":%d,",n->unit);
        print_origin(n,n->line);
        putchar('}');
    }
    putchar(']');
    if(v->disk)
        printf(",\"diskIn\":{\"slot\":%d,\"format\":\"omdisk/1\",\"readOnly\":true,"
               "\"limitBytes\":%llu,\"chunkBytes\":%d,\"lengthBits\":%d,"
               "\"base\":%u,\"controlBytes\":%u,\"cacheBytes\":%u}",
               v->file_in,(unsigned long long)VD_LIMIT,FILE_CHUNK_LIMIT,VF_LENGTH,
               VD_BASE,VD_CONTROL,VD_CACHE);
    else if(v->file_in)
        printf(",\"fileIn\":{\"slot\":%d,\"format\":\"omfile/1\",\"base\":%u,\"limitBytes\":%u,"
               "\"chunkBytes\":%d,\"lengthBits\":%d}",
               v->file_in,VF_BASE,VF_LIMIT,FILE_CHUNK_LIMIT,VF_LENGTH);
    target_reader_leases(v,1);
    if(v->uart_in)
        printf(",\"uartIn\":{\"slot\":%d,\"channel\":0,\"irq\":%d,\"width\":8,\"mode\":\"direct\"}",
               v->uart_in,VU_IRQ);
    if(v->uart_out)
        printf(",\"uartOut\":{\"slot\":%d,\"channel\":%d,\"irq\":%d,\"width\":8,\"mode\":\"direct\","
               "\"exit\":{\"ok\":0,\"failure\":1,\"fault\":%d},"
               "\"diagnostics\":{\"format\":\"ring/1\",\"base\":%u,\"capacity\":%u}}",
               v->uart_out,!!v->uart_in,VU_IRQ,RV_BAD,VU_LOG,VU_LOG_SIZE);
    if(!v->io) return;
    vr_manifest(v->io);
    if(v->io->lists) {
        printf(",\"lists\":{\"base\":%u,\"controlBytes\":%u,\"capacity\":%d,\"maxItems\":%d,"
               "\"slotBytes\":%d,\"reuse\":\"prefix-and-scan/1\"",
               VL_BASE,VL_DATA-VL_BASE,VC_CAP,VL_MAX,VL_MAX<<v->io->list_shift);
        if(v->list_reserve)
            printf(",\"reservation\":{\"perWriter\":%d,\"initial\":%d}",v->list_reserve,v->list_initial);
        putchar('}');
    }
    if(v->io->tickets)
        printf(",\"tickets\":{\"base\":%u,\"bytes\":%u,\"capacity\":%d}",VW_BASE,VW_END-VW_BASE,VC_CAP);
    if(v->io->issues) {
        printf(",\"issues\":{\"base\":%u,\"bytes\":%u,\"capacity\":%d,\"reuse\":\"reachable/1\",\"types\":[",
               VI_BASE,VI_END-VI_BASE,VI_MAX);
        unsigned char *seen=om_alloc((size_t)type_count);
        int emitted=0;
        for(VcSite *s=v->io->first;s;s=s->next) if(vc_spawn_op(s->op->op)) {
            Type t=types[core_functions[s->op->a].result].second;
            if(seen[t]) continue;
            seen[t]=1;
            printf("%s{\"id\":%d,\"name\":",emitted++?",":"",t);
            print_core_string(types[t].spelling);
            putchar('}');
        }
        fputs("]}",stdout);
    }
    for(int k=0;k<v->count;k++) if(v->io->issues||v->io->state_roots||vc_tag(core_functions[v->roots[k]].result)==ST_TEXT) {
        fputs(",\"textSymbols\":[",stdout);
        for(int i=0;i<VC_REASONS;i++) {
            if(i) putchar(',');
            print_core_string(i?channel_errors[i]:"E_RANGE");
        }
        putchar(']');
        break;
    }
    printf(",\"channels\":{\"base\":%u,\"bytes\":%u,\"capacity\":%d,\"taskCapacity\":%d,"
           "\"reuse\":\"serial-and-scan/1\",\"rootMap\":{\"base\":%u,\"bytes\":%d,\"entries\":%d},\"literals\":[",
           VC_GLOBAL,VC_END-VC_GLOBAL,VC_CAP,VT_MAX_TASKS,
           VIRT_BASE+v->io->table,v->io->table_bytes,v->io->entries);
    for(VcText *t=v->io->text;t;t=t->next) {
        printf("%s{\"symbol\":%d,\"text\":",t==v->io->text?"":",",t->id);
        print_core_string(t->value);
        putchar('}');
    }
    fputs("],\"sites\":[",stdout);
    for(VcSite *s=v->io->first;s;s=s->next) {
        CoreInst *i=s->op;
        printf("%s{\"pc\":%u,\"operation\":\"%s\",",s==v->io->first?"":",",VIRT_BASE+s->address,
               i->op==IR_START?"start":i->op==IR_SCOPE?"scope":i->op==IR_CLEANUP?"cleanup":
               i->op==IR_WAIT?"wait":i->op==IR_CANCEL?"cancel":vi_inspect(i)?vi_inspect(i):
               vf_site(i)?vf_site(i):s->list_field?"list.compare":vl_site(i)?vl_site(i):channel_ops[i->c]);
        if(v->list_reserve && vc_spawn_op(i->op))
            printf("\"reservedLists\":%d,",v->list_writers[i->a]?v->list_reserve:0);
        if(i->op==IR_WAIT && vl_result(i->type)) fputs("\"listResult\":true,",stdout);
        if(i->op==IR_CHANNEL) {
            Type element=i->c<=CH_DIRECT?i->a:types[i->a].first;
            if(types[element].family==F_RECORD) printf("\"record\":%d,",element);
        }
        print_origin(i->source,i->line);
        putchar('}');
    }
    fputs("]}",stdout);
}
/* The root may report a descendant's fault. Follow the same call,
   spawn, scope and cleanup edges as the compiler, including cycles.
   This filters unrelated tasks, not infeasible branches within a task. */
static int virt_fault_reachable(const RvEmit *e,int root,const CoreFunction *owner) {
    int *queue=om_alloc((size_t)function_count*sizeof(*queue));
    unsigned char *seen=om_alloc((size_t)function_count);
    int count=1;
    queue[0]=root;
    seen[root]=1;
    for(int j=0;j<count;j++) {
        int fn=queue[j];
        const CoreFunction *f=core_functions+fn;
        if(f==owner) return 1;
        for(int pc=0;pc<f->count;pc++) {
            const CoreInst *i=f->code+pc;
            if(e->functions[fn].depth[pc]<0 || !core_calls_function(i->op)) continue;
            int child=i->a;
            core_require(child>=0 && child<function_count && core_functions[child].source);
            if(seen[child]) continue;
            seen[child]=1;
            queue[count++]=child;
        }
    }
    return 0;
}
/* A byte-identical executable can come from a package with different
   stable IDs. Include the checked input and lock, without rereading either.
   Bump the domain if the source attribution convention changes. */
static void virt_fault_key(const char *image,const RvEmit *e,const VirtTasks *tasks,int block) {
    TargetFault *f=&target_view.fault;
    char material[240];
    int n=snprintf(material,sizeof(material),"omnis-virt-fault/1:%s:%s:%s",
                   f->source,f->lock?f->lock:"-",image);
    core_require(n>0 && (size_t)n<sizeof(material));
    f->key=revision_hash(material,(size_t)n);
    if(!f->expected) return;
    target_view.phase="fault";
    tool_document_location("--fault");
    if(!equal(f->expected,f->key))
        om_fail("E_FAULT_KEY","빌드 기록과 원문·패키지 판본 또는 기기 실행 파일이 다릅니다.");
    if(block||(!tasks->count)!=(!f->task)||f->task>tasks->count||!f->site||
       (f->task&&!virt_fault_reachable(e,tasks->roots[f->task-1],f->site->function)))
        om_fail("E_FAULT_SITE","이 기기의 오류 명령과 보고된 작업 형식·코드·주소가 맞지 않습니다.");
}
static int virt_build(const char *output,const char *name,int block,int stats,int sites,int generated,VirtTasks *v) {
    if(output&&!rv_elf_name(output)) om_fail("E_RV_FILE","독립 실행에는 .elf 파일을 지정하세요.");
    VirtBoot boot={.block=block};
    int entry;
    if(v->count) {
        if(name||block) om_fail("E_ARGUMENT","작업 목록과 단일 시작 함수 또는 --uart-block을 함께 지정할 수 없습니다.");
        if(!v->slice_us) v->slice_us=1000;
        for(int k=0;k<v->count;k++)
            v->roots[k]=vt_mode(v,k+1)!=VT_TASK
                       ?find_callable(v->names[k]):find_entry(v->names[k]);
        boot.tasks=v;
        entry=v->roots[0];
    } else {
        if(v->list_reserve) om_fail("E_ARGUMENT","--list-reserve에는 시작 작업이 필요합니다.");
        if(v->trace||v->slice_us) om_fail("E_ARGUMENT","--slice-us와 --trace-switches에는 시작 작업이나 직렬 작업이 필요합니다.");
        entry=block?find_callable(name):find_entry(name);
    }
    RvEmit e=rv_emit_target(entry,RV_ELF,0,&boot,NULL);
    /* The existing ELF generator and independent reader have checked every
       byte at the original base. Change only entry, p_vaddr and p_paddr. */
    unsigned extent=boot.tasks?vt_end(e.pc):(unsigned)e.pc;
    core_require(e.file_size==RV_ELF+extent && e.code==e.file+RV_ELF &&
                 !e.data_size && rv_header_valid(e.file,extent));
    if(extent>(unsigned)e.pc) memset(e.code+e.pc,0,extent-e.pc);
    rv_put(e.file+24,VIRT_BASE,8);
    rv_put(e.file+80,VIRT_BASE,8);
    rv_put(e.file+88,VIRT_BASE,8);
    RvTrace trace={0};
    if(stats) trace=rv_trace_plan(&e);
    const char *hash=revision_hash((const char *)e.file,e.file_size);
    virt_fault_key(hash,&e,v,block);
    if(target_view.active) return target_ready(e.file_size,hash);
    publish_bytes(output,(const char *)e.file,e.file_size,0,0);
    printf("{\"target\":\"rv64-virt\",\"profile\":\"%s\",\"bytes\":%u,\"sha256\":\"%s\","
           "\"sites\":%d,\"generated\":%d,\"reused\":%d,\"base\":%u,\"stackBase\":%u,"
           "\"stackBytes\":%u,\"uartBlock\":%d,\"inputs\":%d,\"faultHandler\":%u",
           v->io?"omnis-virt-channels/1":v->count?"omnis-virt-tasks/1":"omnis-virt/1",e.file_size,hash,sites,generated,sites-generated,VIRT_BASE,VIRT_STACK,RV_RAM_SIZE,
           block,core_functions[entry].params,VIRT_BASE+boot.fault);
    target_field("faultKey",target_view.fault.key);
    if(v->count) vt_manifest(v,&e);
    if(stats) virt_ranges(&trace,extent);
    puts("}");
    return 0;
}
