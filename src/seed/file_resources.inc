/* Host-selected read capabilities. The public value carries no path or
   operating-system handle. Leases expire by generation when their scope closes. */
enum { FILE_NO_SCOPE=1, FILE_NO_ROOM, FILE_ACQUIRE_FAILED, FILE_EXPIRED,
       FILE_BAD_OFFSET, FILE_READ_FAILED, FILE_CLOSE_FAILED, FILE_NOT_OWNER, FILE_NO_RECEIVER, FILE_CHUNK_BUDGET, FILE_BAD_LENGTH };
enum { MAX_FILE_GRANTS=64 };
_Static_assert(MAX_FILE_GRANTS>=MAX_PARAMS,"file grant capacity");
static HANDLE file_grants[MAX_FILE_GRANTS];
static struct { HANDLE handle; unsigned serial; int generation,grant; } file_leases[TASK_SLOTS];
static int file_generation;

static const char *file_error_text(int code) {
    static const char *const names[]={"","읽기구역없음","읽기공간부족","읽기열기실패",
        "읽기표만료","파일위치범위밖","파일읽기실패","파일닫기실패","읽기소유구역아님","파일인수구역없음","조각예산부족","조각길이범위밖"};
    core_require(code>=FILE_NO_SCOPE&&code<=FILE_BAD_LENGTH);
    return names[code];
}
static const char *file_error_code(int code) {
    static const char *const codes[]={"","scope_required","capacity","open_failed","expired",
        "offset_range","read_failed","close_failed","not_owner","receiver_unavailable","chunk_budget","length_range"};
    core_require(code>=FILE_NO_SCOPE&&code<=FILE_BAD_LENGTH);
    return codes[code];
}
static Value file_error_detail(CoreInst *i,Value error) {
    if(i->op==IR_FILE_CODE) return (Value){.type=TY_TEXT,.text=file_error_code(error.boolean)};
    if(!error.length) return (Value){.type=i->type,.tag=V_NONE};
    return (Value){.type=i->type,.tag=V_SOME,.inline_type=TY_INTEGER,
                   .number=(Number){.word=1,.sign=1,.n=error.length,.d=1}};
}
static DWORD file_release_grants(void) {
    DWORD failure=0;
    for(int k=0;k<MAX_FILE_GRANTS;++k) if(file_grants[k]) {
        HANDLE handle=file_grants[k]; file_grants[k]=NULL;
        if(!CloseHandle(handle)&&!failure) failure=GetLastError();
    }
    return failure;
}
static void file_exit_grants(void) {
    /* A fatal evaluator diagnostic can bypass the cooperative scheduler.
       Release still-owned native leases before the host grants. A failed
       close has already been reported and its slot must not be retried. */
    for(unsigned k=0;k<TASK_SLOTS;++k) if(file_leases[k].serial) {
        file_leases[k].serial=0;
        if(!CloseHandle(file_leases[k].handle)) fprintf(stderr,"E_FILE_CLOSE (Win32 %lu)\n",GetLastError());
        else file_leases[k].handle=NULL;
    }
    DWORD failure=file_release_grants();
    if(failure) fprintf(stderr,"E_FILE_GRANT_CLOSE (Win32 %lu)\n",failure);
}
static HANDLE file_open_grant(int index,const wchar_t *path,DWORD sharing) {
    HANDLE handle=CreateFileW(path,GENERIC_READ,sharing,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(handle==INVALID_HANDLE_VALUE) om_fail("E_FILE_GRANT","입력 파일을 열 수 없습니다 (Win32 %lu).",GetLastError());
    file_grants[index]=handle;
    BY_HANDLE_FILE_INFORMATION info;
    if(GetFileType(handle)!=FILE_TYPE_DISK||!GetFileInformationByHandle(handle,&info)||
       (info.dwFileAttributes&FILE_ATTRIBUTE_DIRECTORY))
        om_fail("E_FILE_GRANT","읽기권한에는 일반 디스크 파일을 지정하세요.");
    return handle;
}
static Value file_grant(Type type,int index,const wchar_t *path) {
    file_open_grant(index,path,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE);
    return (Value){.type=type,.boolean=index+1};
}
static Value file_error(Type type,int code,DWORD os_error) {
    return (Value){.type=type,.tag=V_ERR,.inline_type=types[type].second,.boolean=code,.length=os_error};
}
static Value file_new_reader(Type type,unsigned slot) {
    file_leases[slot].generation=++file_generation;
    return (Value){.type=type,.tag=V_OK,.inline_type=types[type].first,.length=slot+1,.boolean=file_generation};
}
static int file_live(Value reader) {
    core_require(reader.length>0&&reader.length<=TASK_SLOTS);
    unsigned slot=reader.length-1;
    return file_leases[slot].serial&&file_leases[slot].generation==reader.boolean;
}
static int file_can_handoff(CoreMachine *scope) {
    return scope&&!scope->closing&&!scope->cancel_requested&&!((TaskReceipt *)scope->ticket)->is_cleanup;
}
static Value file_receiver(CoreMachine *actor,Type type) {
    CoreMachine *owner=task_owner(actor);
    if(!file_can_handoff(owner)) return file_error(type,FILE_NO_SCOPE,0);
    return (Value){.type=type,.tag=V_OK,.inline_type=types[type].first,.boolean=(int)owner->serial};
}
static Value file_move(CoreMachine *actor,Type type,Value reader,Value receiver) {
    if(!file_live(reader)) return file_error(type,FILE_EXPIRED,0);
    CoreMachine *from=task_owner(actor);
    if(!file_can_handoff(from)) return file_error(type,FILE_NOT_OWNER,0);
    CoreMachine **link=&from->cleanups;
    while(*link&&(*link)->file_slot!=reader.length) link=&(*link)->next;
    if(!*link) return file_error(type,FILE_NOT_OWNER,0);
    CoreMachine *to=from->owner;
    while(to&&to->serial!=(unsigned)receiver.boolean) to=to->owner;
    if(!file_can_handoff(to)) return file_error(type,FILE_NO_RECEIVER,0);
    if(file_generation==INT_MAX) return file_error(type,FILE_NO_ROOM,0);
    /* Transfer the already-reserved close and failure link, even at capacity.
       No allocation, host call or scheduling point after changing the old list. */
    CoreMachine *closer=*link;
    *link=closer->next;
    task_attach_cleanup(to,closer);
    if(task_trace) printf("{\"event\":\"file-move\",\"actor\":%u,\"ticket\":%u,\"from\":%u,\"to\":%u}\n",
                          actor->serial,closer->serial,from->serial,to->serial);
    return file_new_reader(type,reader.length-1);
}
static Value file_acquire(CoreMachine *actor,CoreInst *i,Value source) {
    Type t=i->type;
    CoreMachine *owner=task_owner(actor);
    if(!owner) return file_error(t,FILE_NO_SCOPE,0);
    core_require(source.boolean>0&&source.boolean<=MAX_PARAMS&&file_grants[source.boolean-1]);
    unsigned slot=0;
    while(slot<TASK_SLOTS&&file_leases[slot].handle) ++slot;
    if(slot==TASK_SLOTS||task_count==TASK_SLOTS||file_generation==INT_MAX) return file_error(t,FILE_NO_ROOM,0);

    /* Everything capable of raising a resource error precedes DuplicateHandle.
       The new handle and its close record become visible in the same VM step. */
    Allocation *base=allocations; size_t bytes=allocated;
    jmp_buf trap; jmp_buf *outer=task_resource_trap;
    if(setjmp(trap)) {
        task_resource_trap=outer; release_since(base,bytes);
        return file_error(t,FILE_NO_ROOM,0);
    }
    task_resource_trap=&trap;
    CoreMachine *closer=task_reserve(owner,0);
    closer->is_scope=1; closer->file_slot=slot+1;
    closer->wait_type=file_close_wait_type(types[t].second);
    core_require(closer->wait_type!=TY_NONE);
    task_resource_trap=outer;
    HANDLE lease;
    if(!DuplicateHandle(GetCurrentProcess(),file_grants[source.boolean-1],GetCurrentProcess(),&lease,0,FALSE,DUPLICATE_SAME_ACCESS)) {
        DWORD error=GetLastError(); release_since(base,bytes);
        return file_error(t,FILE_ACQUIRE_FAILED,error);
    }
    task_admit(closer);
    file_leases[slot].handle=lease; file_leases[slot].serial=closer->serial;
    file_leases[slot].grant=source.boolean;
    task_defer(actor,closer);
    task_event("file-open",actor->serial,closer->serial);
    return file_new_reader(t,slot);
}
static void chunk_pressure_event(const char *event,CoreMachine *actor,unsigned ticket,uint64_t offset) {
    if(task_trace)
        printf("{\"event\":\"chunk-%s\",\"actor\":%u,\"ticket\":%u,\"offset\":%llu,\"heldBytes\":%zu,\"limitBytes\":%zu}\n",
               event,actor->serial,ticket,(unsigned long long)offset,chunk_pool.used,chunk_pool.limit);
}
#ifdef OMNIS_TASK_REVIEW
/* The scheduler does not yield between a read and trace_file_read.
   Record the reservation before EOF or a failed host call releases it. */
static size_t review_chunk_held,review_chunk_reserved;
#endif
static Value file_read_at(Type t,Value reader,Number index,unsigned char *buffer,DWORD capacity,CoreMachine *actor) {
    if(!file_live(reader)) return file_error(t,FILE_EXPIRED,0);
    unsigned slot=reader.length-1;
    uint64_t offset;
    if(!num_nonnegative_i64(index,&offset)) return file_error(t,FILE_BAD_OFFSET,0);
    if(!capacity) return file_error(t,FILE_BAD_LENGTH,0);
    int managed=actor&&chunk_pool.enabled;
    int probe=0;
    Allocation *reservation=NULL;
    if(managed) {
        size_t preferred=sizeof(Allocation)+capacity;
        if(preferred>chunk_pool.limit) preferred=chunk_pool.limit;
        if(chunk_pool.limit-chunk_pool.used<preferred) collect_chunk_space();
        size_t free_bytes=chunk_pool.limit-chunk_pool.used;
#ifdef OMNIS_TASK_REVIEW
        if(task_review) {
            review_chunk_held=chunk_pool.used;
            review_chunk_reserved=0;
        }
#endif
        if(free_bytes<=sizeof(Allocation)) {
            if(actor->chunk_wait!=CHUNK_RETRY&&chunk_pool.limit>sizeof(Allocation)) {
                actor->chunk_wait=CHUNK_PARKED; ++chunk_pool.parks;
                chunk_pressure_event("park",actor,file_leases[slot].serial,offset);
                return (Value){0};
            }
            /* One stack byte distinguishes EOF and I/O failure from a real
               byte that the budget cannot retain. No user value is published. */
            capacity=1; probe=1;
        } else {
            size_t usable=free_bytes-sizeof(Allocation);
            if(usable<capacity) capacity=(DWORD)usable;
            buffer=om_alloc(capacity);
            reservation=allocations; chunk_pool.used+=reservation->bytes;
#ifdef OMNIS_TASK_REVIEW
            if(task_review) review_chunk_reserved=reservation->bytes;
#endif
            if(chunk_pool.used>chunk_pool.peak) chunk_pool.peak=chunk_pool.used;
        }
    }
    OVERLAPPED at={0};
    at.Offset=(DWORD)offset; at.OffsetHigh=(DWORD)(offset>>32);
    DWORD count=0,error=0,request=capacity;
    HANDLE handle=file_leases[slot].handle;
    /* A valid start can still put the exclusive end outside signed file
       positions. Only then sample the live object, never the path or a
       cached length. Keep the reservation and trace accounting unchanged. */
    if(request>(uint64_t)INT64_MAX-offset) {
        LARGE_INTEGER size;
        if(!GetFileSizeEx(handle,&size)) {
            error=GetLastError();
            request=0;
        } else {
            /* Here any nonempty suffix is strictly shorter than capacity. */
            request=size.QuadPart>(int64_t)offset?(DWORD)(size.QuadPart-(int64_t)offset):0;
        }
    }
    if(request&&!ReadFile(handle,buffer,request,&count,&at)) {
        error=GetLastError();
        if(error==ERROR_HANDLE_EOF) error=0;
        count=0;
    }
    if(reservation&&!count) {
        /* Nothing is allocated between this reservation and the host result. */
        chunk_pool.used-=reservation->bytes;
        release_since(reservation->next,allocated-reservation->bytes);
    }
    if(probe&&count) {
        ++chunk_pool.refusals;
        chunk_pressure_event("refused",actor,file_leases[slot].serial,offset);
        return file_error(t,FILE_CHUNK_BUDGET,0);
    }
    if(task_trace&&actor) {
        printf("{\"event\":\"file-read-chunk\",\"actor\":%u,\"ticket\":%u,\"offset\":%llu,\"bytes\":%lu,\"state\":\"%s\",\"osCode\":%lu",
               task_actor,file_leases[slot].serial,(unsigned long long)offset,count,error?"error":count?"data":"end",error);
        if(managed) printf(",\"reservedBytes\":%zu,\"poolBytes\":%zu",count?sizeof(Allocation)+capacity:0,chunk_pool.used);
        puts("}");
    }
    if(error) return file_error(t,FILE_READ_FAILED,error);
    Value *option=om_alloc(sizeof(Value));
    *option=(Value){.type=types[t].first,.tag=V_NONE};
    if(count) {
        option->tag=V_SOME; option->inline_type=types[option->type].first;
        if(!actor) option->number=(Number){.word=1,.sign=buffer[0]!=0,.n=buffer[0],.d=1};
        else if(managed) { option->text=(const char *)buffer; option->length=count; }
        else {
            char *data=om_alloc(count);
            memcpy(data,buffer,count); option->text=data; option->length=count;
        }
    }
    return (Value){.type=t,.tag=V_OK,.payload=option};
}
static Value file_read_unmanaged(Type type,Value reader,Number offset,unsigned capacity,CoreMachine *actor) {
    unsigned char buffer[FILE_CHUNK_LIMIT];
    return file_read_at(type,reader,offset,buffer,capacity,actor);
}
static Value file_read_chunk(Type type,Value reader,Number offset,const Number *limit,CoreMachine *actor) {
    unsigned capacity=FILE_CHUNK_LIMIT;
    if(limit) {
        if(limit->sign<=0) capacity=0;
        else if(!num_bounded_unsigned(*limit,FILE_CHUNK_LIMIT,&capacity)) capacity=FILE_CHUNK_LIMIT;
    }
    /* Keep the unpooled 4 KiB scratch buffer off the managed path. */
    unsigned char probe;
    return chunk_pool.enabled?file_read_at(type,reader,offset,&probe,capacity,actor)
                             :file_read_unmanaged(type,reader,offset,capacity,actor);
}
/* The effect stream interleaves acquisitions, transfers, reads and releases in
   one execution. Generation numbers also identify readers after their expiry. */
static void trace_file_cap(CoreMachine *m,CoreInst *inst,int pc,int input,int receiver,Value result) {
#ifdef OMNIS_TASK_REVIEW
    if(task_review) review_count();
#endif
    int open=inst->op==IR_FILE_OPEN,move=inst->op==IR_FILE_MOVE;
    int site=trace_site(inst);
    CoreMachine *owner=task_owner(m);
    audit_row();
    printf("\"event\":\"%s\",\"site\":%d,\"pc\":%d,\"actor\":%u,\"owner\":%u",
           open?"file-open":move?"file-move":"file-receiver",site,pc,m->serial,owner?owner->serial:0);
    if(open) printf(",\"grant\":%d",input);
    if(move) printf(",\"reader\":%d,\"to\":%d",input,receiver);
    if(result.tag==V_ERR) {
        printf(",\"state\":\"error\",\"code\":\"%s\"",file_error_code(result.boolean));
        if(result.length) printf(",\"osCode\":%u",result.length);
    } else {
        fputs(",\"state\":\"ok\"",stdout);
        if(open||move) printf(",\"nextReader\":%d,\"ticket\":%u",result.boolean,file_leases[result.length-1].serial);
        else printf(",\"to\":%d",result.boolean);
    }
    puts("}"); ++file_cap_events;
}
/* An expired reader can share a recycled slot with a different grant. Only
   a live generation identifies a ticket. Positions outside i64 stay absent. */
static void trace_file_read(CoreMachine *m,CoreInst *inst,int pc,Value reader,Number index,const Number *limit,Value result) {
#ifdef OMNIS_TASK_REVIEW
    if(task_review) review_count();
#endif
    int site=trace_site(inst),chunk=inst->op!=IR_FILE_BYTE;
    audit_row();
    printf("\"event\":\"file-read\",\"site\":%d,\"pc\":%d,\"actor\":%u,\"operation\":\"%s\"",
           site,pc,m->serial,chunk?"chunk":"byte");
    if(watch_function>=0||operand_trace) printf(",\"depth\":%d",m->depth);
    if(file_live(reader)) {
        unsigned slot=reader.length-1;
        printf(",\"grant\":%d,\"ticket\":%u",file_leases[slot].grant,file_leases[slot].serial);
    }
    uint64_t offset;
    if(num_nonnegative_i64(index,&offset)) printf(",\"offset\":%llu",(unsigned long long)offset);
    else if(file_effect_trace) {
        Allocation *base=allocations; size_t used=allocated;
        printf(",\"invalidOffset\":\"%s\"",num_text(index));
        release_since(base,used);
    }
    if(limit) {
        Allocation *base=allocations; size_t used=allocated;
        printf(",\"maximum\":\"%s\"",num_text(*limit));
        release_since(base,used);
    }
    if(file_effect_trace) printf(",\"reader\":%d",reader.boolean);
#ifdef OMNIS_TASK_REVIEW
    if(task_review&&chunk_pool.enabled&&chunk) {
        printf(",\"retry\":%s",m->chunk_wait==CHUNK_RETRY?"true":"false");
        /* Invalid positions and expired readers never reach the pool. */
        if(file_live(reader)&&num_nonnegative_i64(index,&offset)&&(!limit||limit->sign>0))
            printf(",\"heldBytes\":%zu,\"reservedBytes\":%zu",review_chunk_held,review_chunk_reserved);
    }
#endif
    if(!result.type) fputs(",\"state\":\"park\"",stdout);
    else if(result.tag==V_ERR) {
        printf(",\"state\":\"error\",\"code\":\"%s\"",file_error_code(result.boolean));
        if(result.length) printf(",\"osCode\":%u",result.length);
    } else if(result.payload->tag==V_NONE) fputs(",\"state\":\"end\"",stdout);
    else {
        printf(",\"state\":\"data\",\"bytes\":%u",chunk?result.payload->length:1u);
#ifdef OMNIS_TASK_REVIEW
        if(task_review) review_file_data(*result.payload,chunk);
#endif
    }
    puts("}");
    ++file_observations;
}
static void file_finish(CoreMachine *m) {
    unsigned slot=m->file_slot-1;
    core_require(slot<TASK_SLOTS&&file_leases[slot].handle&&file_leases[slot].serial==m->serial);
    file_leases[slot].serial=0; /* Every language alias expires, including on failure. */
    if(CloseHandle(file_leases[slot].handle)) {
        file_leases[slot].handle=NULL;
        m->result=(Value){.type=m->wait_type,.tag=V_OK,.inline_type=TY_BOOLEAN,.boolean=1};
        task_event("file-close",m->serial,m->serial);
    } else {
        /* The slot is quarantined. Retrying an uncertain close can affect
           another resource if the host reused the numeric handle. */
        DWORD error=GetLastError();
        Type reason=types[m->wait_type].second;
        m->result=(Value){.type=m->wait_type,.tag=V_ERR,.inline_type=types[reason].first,
                          .boolean=FILE_CLOSE_FAILED,.length=error};
        task_event("file-close-failed",m->serial,m->serial);
    }
    if(file_effect_trace) {
#ifdef OMNIS_TASK_REVIEW
        if(task_review) review_count();
#endif
        audit_row();
        printf("\"event\":\"file-close\",\"ticket\":%u,\"owner\":%u,\"grant\":%d,\"reader\":%d",
               m->serial,m->owner->serial,file_leases[slot].grant,file_leases[slot].generation);
        if(m->result.tag==V_ERR) printf(",\"state\":\"error\",\"code\":\"close_failed\",\"osCode\":%u",m->result.length);
        else fputs(",\"state\":\"ok\"",stdout);
        puts("}"); ++file_cap_events;
    }
}
