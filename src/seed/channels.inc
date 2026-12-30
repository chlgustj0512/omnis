/* One receive capability and one send capability address the same cell. Each
   side binds on first use. A suspended operation keeps its evaluated operands
   in its frame, so retrying the instruction never evaluates user code twice. */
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
static void channel_finish(CoreMachine *m,int reason) {
    for(int side=0;side<2;side++)
        while(m->channels[side]) channel_close_cell(m->channels[side],reason,m->serial);
    m->channel_wait=NULL;
}
static int channel_can_send(Channel *ch) {
    CoreMachine *rx=ch->owner[CH_RX];
    if(ch->direct) return rx&&rx->channel_wait==ch&&!rx->channel_sending&&!rx->cancel_requested;
    return ch->permit&&!ch->item.type;
}
static int channel_ready(CoreMachine *m) {
    Channel *ch=m->channel_wait;
    return !ch||ch->end||(m->channel_sending?channel_can_send(ch):ch->item.type!=0);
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
    /* The cell holds the descriptor. The sender already owns immutable
       backing storage. Acceptance, reading and recovery only move a root. */
    jmp_buf trap; jmp_buf *outer=task_run->trap;
    if(setjmp(trap)) { task_run->trap=outer; return channel_error(type,CH_SPACE); }
    task_run->trap=&trap;
    Channel *ch=om_alloc(sizeof(*ch));
    task_run->trap=outer;
    ch->serial=++task_run->channel_serial; ch->direct=direct; ch->element=element;
    task_run->channel_reserved+=cost;
    if(task_trace&&(info[element].family==F_RECORD||info[element].family==F_FILE_CHUNK||channel_choice(element)))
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
static void operand_channel(CoreMachine *m,CoreInst *i,Value *item,Channel *ch,int sending) {
    CoreFrame *frame=core_frame(m,m->depth);
    CoreFunction *fn=&run_code()[frame->fn];
    OperandPlace stack=operand_place(m,(int)(item-(frame->values+channel_stack_base(fn))));
    OperandPlace cell={ch->serial,0,1};
    operand_define(i,(int)(i-fn->code),sending?"send":"receive",
                   sending?cell:stack,sending?stack:cell,1,NULL);
}
static int channel_execute(CoreMachine *m,CoreInst *i,Value *args,Value *out) {
    int op=i->c; Type type=i->type;
    if(op<=CH_DIRECT) { *out=channel_open(type,op==CH_DIRECT); return 1; }
    if(op==CH_CODE) { *out=(Value){.type=TY_TEXT,.text=channel_errors[args[0].boolean]}; return 1; }
    Channel *ch=(Channel *)args[0].payload;
    core_require(ch!=NULL);
    if(op==CH_SENDER) { *out=(Value){.type=type,.payload=&ch->item}; return 1; }
    int side=run_types()[i->a].family==F_CHANNEL_TX?CH_TX:CH_RX;
    m->channel_wait=NULL;
    if(op==CH_RECOVER) {
        if(!ch->end||!ch->item.type) { *out=channel_error(type,ch->end?CH_EMPTY:CH_STILL_OPEN); return 1; }
        if(operand_trace) operand_channel(m,i,args,ch,0);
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
        if(operand_trace) operand_channel(m,i,args,ch,0);
        if(ch->end) task_run->channel_reserved-=channel_charge(ch);
        *out=channel_ok(type,ch->item); ch->item=(Value){0}; channel_event("read",ch,m->serial); return 1;
    } else if(op==CH_SEND&&channel_can_send(ch)) {
        if(operand_trace) operand_channel(m,i,args+1,ch,1);
        if(ch->direct) {
            CoreMachine *rx=ch->owner[CH_RX];
            CoreFrame *frame=core_frame(rx,rx->depth);
            CoreFunction *fn=&run_code()[frame->fn];
            CoreInst *wait=&fn->code[frame->pc];
            core_require(wait->op==IR_CHANNEL&&wait->c==CH_RECEIVE&&frame->sp>0);
            if(operand_trace) operand_channel(rx,wait,frame->values+channel_stack_base(fn)+frame->sp-1,ch,0);
            frame->values[channel_stack_base(fn)+frame->sp-1]=channel_ok(wait->type,args[1]);
            ++frame->pc; rx->channel_wait=NULL;
            channel_event("handoff",ch,m->serial); channel_event("read",ch,rx->serial);
        } else {
            ch->item=args[1]; ch->permit=0; channel_event("accept",ch,m->serial);
        }
    } else {
        if(op==CH_RECEIVE&&!ch->direct) ch->permit=1;
        m->channel_wait=ch; m->channel_sending=op==CH_SEND;
        ++task_run->channel_parks;
        channel_event(op==CH_SEND?"wait-send":"wait-receive",ch,m->serial); return 0;
    }
    *out=channel_ok(type,(Value){.boolean=1}); return 1;
}
