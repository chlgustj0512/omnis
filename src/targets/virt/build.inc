static int virt_block_size(const char *value) {
    int n=0;
    for(const char *s=value;*s;s++) {
        if(*s<'0'||*s>'9'||(n=n*10+(*s-'0'))>65536)
            om_fail("E_ARGUMENT","--uart-block에는 1부터 65536까지의 바이트 수를 지정하세요.");
    }
    if(!n) om_fail("E_ARGUMENT","--uart-block은 빈 입력을 받지 않습니다.");
    return n;
}

static void virt_ranges(const RvTrace *trace) {
    fputs(",\"ranges\":[",stdout);
    for(int j=0;j<trace->length;j++) {
        const RvRange *r=trace->rows+j;
        printf("%s{\"start\":%u,\"end\":%u,\"kind\":\"%s\"",j?",":"",
               VIRT_BASE+r->first,VIRT_BASE+r->end,
               r->instruction?"statement":r->fn>=0?"frame":"startup");
        if(r->fn>=0) {
            const Node *n=core_functions[r->fn].source;
            fputs(",\"function\":",stdout);
            print_core_string(n->name);
            if(n->module) { fputs(",\"module\":",stdout); print_core_string(n->module); }
            printf(",\"unit\":%d,",n->unit);
            if(r->instruction) print_origin(r->instruction->source,r->instruction->line);
            else print_origin(core_functions[r->fn].source,n->line);
        }
        putchar('}');
    }
    putchar(']');
}
static int virt_build(const char *output,const char *name,int block,int stats,int sites,int generated) {
    if(!rv_elf_name(output)) om_fail("E_RV_FILE","독립 실행에는 .elf 파일을 지정하세요.");
    int entry=block?find_callable(name):find_entry(name);
    VirtBoot boot={.block=block};
    RvEmit e=rv_emit_target(entry,RV_ELF,0,&boot);
    /* The existing ELF generator and independent reader have checked every
       byte at the original base. Change only entry, p_vaddr and p_paddr. */
    core_require(e.file_size==RV_ELF+(unsigned)e.pc && e.code==e.file+RV_ELF &&
                 !e.data_size && rv_header_valid(e.file,e.pc));
    rv_put(e.file+24,VIRT_BASE,8);
    rv_put(e.file+80,VIRT_BASE,8);
    rv_put(e.file+88,VIRT_BASE,8);
    RvTrace trace={0};
    if(stats) trace=rv_trace_plan(&e);
    const char *hash=revision_hash((const char *)e.file,e.file_size);
    publish_bytes(output,(const char *)e.file,e.file_size,0,0);
    printf("{\"target\":\"rv64-virt\",\"profile\":\"omnis-virt/1\",\"bytes\":%u,\"sha256\":\"%s\","
           "\"sites\":%d,\"generated\":%d,\"reused\":%d,\"base\":%u,\"stackBase\":%u,"
           "\"stackBytes\":%u,\"uartBlock\":%d,\"inputs\":%d,\"faultHandler\":%u",
           e.file_size,hash,sites,generated,sites-generated,VIRT_BASE,VIRT_STACK,RV_RAM_SIZE,
           block,core_functions[entry].params,VIRT_BASE+boot.fault);
    if(stats) virt_ranges(&trace);
    puts("}");
    return 0;
}
