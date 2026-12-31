/* One receive capability and one send capability address the same cell.
   Each side binds on first use. Parked operations keep their evaluated
   endpoint in the request and any send payload on their own stack. */
enum { CH_RX,CH_TX };
enum { CH_ACTIVE,CH_CLOSED,CH_FAILED,CH_CANCELLED,CH_LIMITED,CH_SPACE,CH_OWNER,
       CH_FULL,CH_NEEDS_RECEIVE,CH_STILL_OPEN,CH_EMPTY };
static const char *const channel_errors[]={"","closed","peer_failed","peer_cancelled","peer_limited",
    "no_space","wrong_owner","slot_full","direct_requires_receive","still_open","empty"};
static size_t channel_slot_bytes(Type element) {
    return channel_sum(sizeof(Value),run_types()[element].channel_bytes);
}
static size_t channel_charge(const void *cell) {
    const Channel *ch=cell;
    return ch->direct||(ch->end&&!ch->item.type)?0:channel_slot_bytes(ch->element);
}

static Value channel_error(Type result,int reason) {
    return (Value){.type=result,.tag=V_ERR,.inline_type=run_types()[result].second,.boolean=reason};
}
static Value channel_ok(Type result,Value value) {
    const TypeInfo *info=run_types();
#ifdef OMNIS_CHANNEL_CHOICES
    if(info[info[result].first].family==F_OPTION) {
        /* Wrapping may run on the sender's turn, after the receiver
           has parked. Do not allocate or borrow the mutable cell. */
        core_require(value.type==info[result].first && (value.tag==V_NONE||value.tag==V_SOME));
        value.inner_inline=value.inline_type;
        value.inner_tag=value.tag;
    }
#endif
    value.inline_type=info[result].first; value.type=result; value.tag=V_OK; return value;
}
static void channel_event(const char *name,Channel *ch,unsigned actor) {
    if(task_trace) printf("{\"event\":\"channel-%s\",\"channel\":%u,\"actor\":%u}\n",name,ch->serial,actor);
}
static void channel_detach(Channel *ch) {
    for(int side=0;side<2;side++) if(ch->owner[side]) {
        *ch->previous[side]=ch->next[side];
        if(ch->next[side]) ch->next[side]->previous[side]=ch->previous[side];
        ch->owner[side]=NULL; ch->next[side]=NULL; ch->previous[side]=NULL;
    }
}
/* Ownership lists deliver peer-termination notifications. An unreachable
   channel has nobody to notify. Detach all weak links before sweeping any
   cell, while its neighbours and the owner's list heads are still valid. */
static void gc_prune_channels(void) {
    if(!task_run->channel_serial) return;
    for(CoreMachine *m=task_run->head;m;m=m->next) for(int side=0;side<2;side++) {
        for(Channel *ch=m->channels[side],*next;ch;ch=next) {
            next=ch->next[side];
            if(!((Allocation *)ch-1)->mark) channel_detach(ch);
        }
    }
}
static void channel_close_cell(Channel *ch,int reason,unsigned actor) {
    if(!ch->item.type) task_run->channel_reserved-=channel_charge(ch);
#ifdef OMNIS_TASK_REVIEW
    if(task_review) {
        review_count();
        audit_row();
        printf("\"event\":\"seal\",\"channel\":%u,\"actor\":%u,\"reason\":\"%s\",\"buffered\":%s}\n",
               ch->serial,actor,channel_errors[reason],ch->item.type?"true":"false");
    }
#endif
    ch->end=reason; ch->permit=0;
    channel_detach(ch);
    if(task_trace) printf("{\"event\":\"channel-close\",\"channel\":%u,\"actor\":%u,\"reason\":\"%s\",\"buffered\":%s}\n",
                          ch->serial,actor,channel_errors[reason],ch->item.type?"true":"false");
}
static void channel_clear_request(CoreMachine *m) {
    m->request=(ChannelRequest){0};
    m->result=(Value){0};
}
static void channel_finish(CoreMachine *m,int reason) {
    for(int side=0;side<2;side++)
        while(m->channels[side]) channel_close_cell(m->channels[side],reason,m->serial);
    /* Cancellation may follow acceptance but precede the receiver's turn.
       The delivered message cannot be recovered or returned to the sender. */
    if(m->request.site) channel_clear_request(m);
}
static Channel *channel_waiting(const CoreMachine *m) {
    if(!m->request.site || channel_delivered(m)) return NULL;
    return (Channel *)m->transfer.payload;
}
static int channel_sending(const CoreMachine *m) {
    return m->request.site->c==CH_SEND;
}
static int channel_can_send(Channel *ch) {
    CoreMachine *rx=ch->owner[CH_RX];
    if(ch->direct) return rx&&channel_waiting(rx)==ch&&!channel_sending(rx)&&!rx->cancel_requested;
    return ch->permit&&!ch->item.type;
}
static int channel_ready(CoreMachine *m) {
    Channel *ch=channel_waiting(m);
    return !ch||ch->end||(channel_sending(m)?channel_can_send(ch):ch->item.type!=0);
}
static Value channel_refuse(Type type,size_t cost) {
    if(task_trace) {
        printf("{\"event\":\"slot-refused\",\"actor\":%u,\"slotLimitBytes\":%zu,\"accountedSlotBytes\":%zu,",
               task_run->actor,task_run->io.channel_budget,task_run->channel_reserved);
        if(cost>MEMORY_LIMIT) puts("\"aboveVmLimit\":true}");
        else printf("\"requiredSlotBytes\":%zu}\n",cost);
    }
    return channel_error(type,CH_SPACE);
}
static Value channel_open(Type type,int direct) {
    const TypeInfo *info=run_types();
    Type element=info[info[type].first].first;
    size_t cost=direct?0:channel_slot_bytes(element);
    if(cost>task_run->io.channel_budget) return channel_refuse(type,cost);
    size_t cell_bytes=sizeof(Allocation)+sizeof(Channel);
    if(cost>task_run->io.channel_budget-task_run->channel_reserved||cell_bytes>room_for(cell_bytes)) {
        gc_collect();
        if(cost>task_run->io.channel_budget-task_run->channel_reserved) return channel_refuse(type,cost);
    }
    /* The cell holds the descriptor. Admission reserves the maximum
       retained size. Reading and recovery only move a root. */
    jmp_buf trap; jmp_buf *outer=task_run->trap;
    if(setjmp(trap)) { task_run->trap=outer; return channel_error(type,CH_SPACE); }
    task_run->trap=&trap;
    Channel *ch=om_alloc(sizeof(*ch));
    task_run->trap=outer;
    ch->serial=++task_run->channel_serial; ch->direct=direct; ch->element=element;
    task_run->channel_reserved+=cost;
    if(task_trace&&(info[element].family==F_RECORD||info[element].family==F_ARRAY||info[element].family==F_FILE_CHUNK||channel_choice(element)))
        printf("{\"event\":\"channel-open%s\",\"channel\":%u,\"actor\":%u,\"reservedSlotBytes\":%zu}\n",
               direct?"-direct":"",ch->serial,task_run->actor,cost);
    else channel_event(direct?"open-direct":"open",ch,task_run->actor);
    return channel_ok(type,(Value){.payload=&ch->item});
}
static int channel_stack_base(const CoreFunction *fn) {
#ifdef OM_WIDE_LOCALS
    return frame_width(fn);
#else
    return fn->slots;
#endif
}
/* Restore the original endpoint for retries (including a closed peer).
   Only a committed receive resumes past the instruction. Do this before
   checking the image boundary so a stop reports the next source site. */
static void channel_resume(CoreMachine *m) {
    ChannelRequest r=m->request;
    CoreFrame *frame=core_frame(m,m->depth);
    CoreFunction *fn=&run_code()[frame->fn];
    core_require(frame->pc==r.pc && fn->code+r.pc==r.site &&
                 r.slot>=0 && r.slot<frame->sp);
    frame->values[channel_stack_base(fn)+r.slot]=m->transfer;
    frame->pc=suspended_pc(m,m->depth,frame);
    channel_clear_request(m);
}
static void operand_channel(CoreMachine *m,CoreInst *i,int pc,int slot,Channel *ch,int sending) {
    OperandPlace stack=operand_place(m,slot);
    OperandPlace cell={ch->serial,0,1};
    operand_define(i,pc,sending?"send":"receive",sending?cell:stack,sending?stack:cell,1,NULL);
}
static void channel_handoff(Channel *ch,Value item,unsigned actor) {
    CoreMachine *rx=ch->owner[CH_RX];
    ChannelRequest r=rx->request;
    core_require(r.site->op==IR_CHANNEL && r.site->c==CH_RECEIVE && item.type==ch->element);
    if(operand_trace) operand_channel(rx,r.site,r.pc,r.slot,ch,0);
    /* One publication retires this request. No buffered message, no
       scheduling point and no second attempt by a subsequent send. */
    rx->transfer=channel_ok(r.site->type,item);
    channel_event("handoff",ch,actor);
    channel_event("read",ch,rx->serial);
}
#ifdef OMNIS_CHANNEL_CHOICES
/* Array.from_list may still refer to spare capacity, a growing buffer or
   a page tree. A buffered value must not pin those through a nested record
   or option. First inspect without modifying the sender. Only if necessary,
   rebuild the containing path in fresh storage. No collection or suspension
   inside the copy. Only the final value is published. */
static int channel_snapshot(Value *item,int copy) {
    const TypeInfo *info=run_types();
    typedef struct { Value *next; unsigned left; } Span;
    Span stack[MAX_NODES];
    int depth=1;
    stack[0]=(Span){item,1};
    unsigned extra=0;
    while(depth) {
        Span *span=&stack[depth-1];
        if(!span->left) { --depth; continue; }
        Value *v=span->next++;
        --span->left;
        Type t=v->inline_type?v->inline_type:v->type;
        /* The send already pays for one bounded block. Count additional
           leaves, not wrappers: n children add n-1 branches. Checking a
           single machine word must not change the program's tick limit. */
        if(span->left && ++extra==64) { om_tick(); extra=0; }
        if(!info[t].channel_arrays) continue;
        core_require(depth<MAX_NODES);
        if(info[t].family==F_OPTION) {
            if(v->tag==V_NONE) continue;
            core_require(v->tag==V_SOME&&v->payload);
            if(copy) {
                if(sizeof(Allocation)+sizeof(Value)>available_bytes()) return 0;
                Value *box=om_alloc(sizeof(Value));
                *box=*v->payload;
                v->payload=box;
            }
            stack[depth++]=(Span){v->payload,1};
            continue;
        }
        ListStorage *s=v->storage;
        unsigned n=v->length;
        if(!n) {
            if(!copy&&s) return 0;
            if(copy) v->storage=NULL;
            continue;
        }
        core_require(s&&n<=s->used);
        int children=info[t].family==F_RECORD||info[info[t].first].channel_arrays;
        int exact=!s->indirect&&!s->tier&&s->capacity==n;
        if(!exact && !copy) return 0;
        if(exact && !children) continue;
        if(copy) {
            /* Reuse the list codec, including typed scalar widths. A
               paged byte array need not expand into full Value cells. */
            size_t width=children?sizeof(Value):scalar_cell_size(info[t].first);
            if(sizeof(Allocation)+sizeof(ListStorage)+n*width>available_bytes()) return 0;
            ListStorage *out=width<sizeof(Value)?dense_storage(n,n,width):list_storage(n,n);
            Value source=*v; source.type=t; /* An inline option carries the outer type. */
            for(unsigned k=0;k<n;++k) {
                if(!(k%64)) om_tick();
                flat_assign(out,k,list_item(source,k));
            }
            out->used=n;
            v->storage=s=out;
        }
        if(children) {
            core_require(!s->packed);
            stack[depth++]=(Span){s->items,n};
        }
    }
    return 1;
}
static int channel_prepare_item(Value *item) {
    const TypeInfo *type=run_types()+item->type;
    if(!type->channel_arrays||channel_snapshot(item,0)) return 1;
    /* Arguments are still frame roots. If room is tight, collect once
       before taking the rollback point. Never retry a consumed permit. */
    if(type->channel_bytes>available_bytes()) gc_room(type->channel_bytes);
    Allocation *base=*allocation_head();
    size_t bytes=allocated;
    jmp_buf trap; jmp_buf *outer=task_run->trap;
    if(setjmp(trap)) {
        /* A computation limit is still a task stop, not a slot refusal. */
        task_run->trap=outer;
        release_since(base,bytes);
        longjmp(*outer,1);
    }
    if(outer) task_run->trap=&trap;
    int ready=channel_snapshot(item,1);
    task_run->trap=outer;
    if(!ready) release_since(base,bytes);
    return ready;
}
#endif
static int channel_execute(CoreMachine *m,CoreInst *i,int pc,int slot,Value *args,Value *out) {
    int op=i->c; Type type=i->type;
    if(op<=CH_DIRECT) { *out=channel_open(type,op==CH_DIRECT); return 1; }
    if(op==CH_CODE) { *out=(Value){.type=TY_TEXT,.text=channel_errors[args[0].boolean]}; return 1; }
    Channel *ch=(Channel *)args[0].payload;
    core_require(ch!=NULL);
    if(op==CH_SENDER) { *out=(Value){.type=type,.payload=&ch->item}; return 1; }
    int side=run_types()[i->a].family==F_CHANNEL_TX?CH_TX:CH_RX;
    if(op==CH_RECOVER) {
        if(!ch->end||!ch->item.type) { *out=channel_error(type,ch->end?CH_EMPTY:CH_STILL_OPEN); return 1; }
        if(operand_trace) operand_channel(m,i,pc,slot,ch,0);
        task_run->channel_reserved-=channel_charge(ch);
        *out=channel_ok(type,ch->item); ch->item=(Value){0}; channel_event("recover",ch,m->serial); return 1;
    }
    if(ch->bound[side]&&ch->bound[side]!=m->serial+1) { *out=channel_error(type,CH_OWNER); return 1; }
    if(op==CH_CLOSE) {
        int fresh=!ch->end;
        if(fresh) channel_close_cell(ch,CH_CLOSED,m->serial);
        *out=channel_ok(type,(Value){.boolean=fresh}); return 1;
    }
    if(ch->end && !(op==CH_RECEIVE&&ch->item.type)) { *out=channel_error(type,ch->end); return 1; }
    if(op==CH_ARM&&ch->direct) { *out=channel_error(type,CH_NEEDS_RECEIVE); return 1; }
    if(!ch->bound[side]&&!ch->end) {
        ch->bound[side]=m->serial+1; ch->owner[side]=m;
        ch->previous[side]=&m->channels[side]; ch->next[side]=m->channels[side];
        if(ch->next[side]) ch->next[side]->previous[side]=&ch->next[side];
        m->channels[side]=ch;
    }
    if(op==CH_ARM) {
        if(ch->item.type) { *out=channel_error(type,CH_FULL); return 1; }
        ch->permit=1; channel_event("permit",ch,m->serial);
    } else if(op==CH_RECEIVE&&ch->item.type) {
        if(operand_trace) operand_channel(m,i,pc,slot,ch,0);
        if(ch->end) task_run->channel_reserved-=channel_charge(ch);
        *out=channel_ok(type,ch->item); ch->item=(Value){0}; channel_event("read",ch,m->serial); return 1;
    } else if(op==CH_SEND&&channel_can_send(ch)) {
        Value item=args[1];
#ifdef OMNIS_CHANNEL_CHOICES
        if(!ch->direct && !channel_prepare_item(&item)) {
            *out=channel_error(type,CH_SPACE);
            return 1;
        }
#endif
        if(operand_trace) operand_channel(m,i,pc,slot+1,ch,1);
        if(ch->direct) channel_handoff(ch,item,m->serial);
        else {
            ch->item=item; ch->permit=0; channel_event("accept",ch,m->serial);
        }
    } else {
        if(op==CH_RECEIVE&&!ch->direct) ch->permit=1;
        core_require(!m->request.site && !m->result.type);
        m->request=(ChannelRequest){i,pc,slot};
        m->transfer=args[0];
        args[0]=(Value){0};
        ++task_run->channel_parks;
        channel_event(op==CH_SEND?"wait-send":"wait-receive",ch,m->serial); return 0;
    }
    *out=channel_ok(type,(Value){.boolean=1}); return 1;
}
