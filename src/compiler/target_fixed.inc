/* Value analysis for the signed64 target only. Reuse the host's checked,
   wrapping and saturating policies on single-word operands. Range failures
   are ordinary values until the caller explicitly consumes or passes them. */
typedef struct { TargetValue value; TargetSite *trap; } TargetOutcome;

static void target_decimal(TargetValue value) {
    if(value.wide) printf("%llu",(unsigned long long)value.large);
    else printf("%lld",(long long)value.number);
}
static void target_scalar(TargetValue value,Type type,int json) {
    if(!truth_type(type)) target_decimal(value);
    else if(json) fputs(value.number==LOGIC_UNKNOWN?"unknown":value.number?"true":"false",stdout);
    else fputs(value.number==LOGIC_UNKNOWN?"모름":value.number?"참":"거짓",stdout);
}
static Number target_word(TargetValue x) {
    if(x.wide) return (Number){.word=1,.d=1,.n=x.large,.sign=1};
    return (Number){.word=1,.d=1,.sign=(x.number>0)-(x.number<0),
                    .n=x.number<0?0-(uint64_t)x.number:(uint64_t)x.number};
}
static int target_fixed_op(CoreFunction *f,int pc,TargetValue a,TargetValue b,TargetValue *out) {
    CoreInst *i=f->code+pc;
    const char *op=i->primitive;
    Value answer;
    if(i->op==IR_UNARY) {
        if(b.type!=i->a||(!fixed(b.type)&&b.type!=TY_INTEGER)) return 0;
        if(equal(op,"widen")&&b.wide) return 1; /* RV_RANGE on the guest */
        if(i->b==EX_FIXED&&fixed_arity(op)==1) answer=fixed_convert(op,i->type,target_word(b));
        else if(i->b==EX_UNARY&&fixed(b.type)&&equal(op,"-"))
            answer=fixed_convert(op,i->type,num_neg(target_word(b)));
        else if(i->b==EX_UNARY&&fixed(b.type)&&equal(op,"+")) { *out=b; return -1; }
        else return 0;
    } else {
        if(!fixed(a.type)||a.type!=b.type||a.type!=i->a||b.type!=i->b) return 0;
        if(i->c==EX_BINARY&&i->type==TY_BOOLEAN&&precedence(op)==30) {
            Value left={.type=a.type,.number=target_word(a)},right={.type=b.type,.number=target_word(b)};
            answer=binary_value(EX_BINARY,op,TY_BOOLEAN,left,right);
            *out=(TargetValue){.type=TY_BOOLEAN,.number=answer.boolean};
            return -1;
        }
        if(!fixed_math(op)&&fixed_arity(op)!=2) return 0;
        answer=fixed_binary(op,i->type,target_word(a),target_word(b));
    }
    out->type=answer.type;
    out->tags=(unsigned)answer.tag;
    if(answer.tag==V_ERR) {
        out->range=(TargetRange){(int)(f-core_functions)+1,pc};
        return -1;
    }
    Number n=answer.number;
    if(n.sign<0) out->number=n.n==(UINT64_C(1)<<63)?INT64_MIN:-(int64_t)n.n;
    else if(n.n>INT64_MAX) { out->large=n.n; out->wide=1; }
    else out->number=(int64_t)n.n;
    return -1;
}

/* Both construction orders occur: a tag followed by a payload, or a
   packed constructor after the payload. Never infer a user-supplied reason. */
static int target_result_wrap(TargetValue *box,TargetValue payload) {
    unsigned tag=box->tags;
    if(tag!=V_OK&&!(tag==V_ERR&&payload.range.function)) return 0;
    if(payload.type!=payload_type(box->type,(Variant)tag)||payload.tags>UINT_MAX>>4) return 0;
    payload.type=box->type;
    payload.tags=(payload.tags<<4)|tag;
    *box=payload;
    return 1;
}
static void target_range_origin(TargetRange range) {
    CoreFunction *f=core_functions+range.function-1;
    CoreInst *i=f->code+range.pc;
    Node *n=i->source;
    Type type=types[i->type].first;
    if(target_view.json) {
        printf(",\"origin\":{\"instruction\":%d,",range.pc); print_origin(n,i->line);
        target_field("file",n->filename); target_field("function",f->source->name);
        target_field("functionId",f->source->id); target_field("operation",i->primitive);
        target_field("type",types[type].spelling);
        putchar('}');
    } else {
        printf(" · %s:%d [%s] %s · %s · %s",n->filename,i->line,n->path_text,
               f->source->name,i->primitive,types[type].spelling);
        if(n->id) printf(" · 고정 ID %s",n->id);
    }
}
static const char *target_outcome_kind(const TargetOutcome *o) {
    if(o->trap) return "fault";
    TargetValue value=o->value;
    if(value.tags==V_ERR&&value.range.function) return "error";
    if(value.tags!=V_OK&&value.tags) return NULL;
    Type type=value.tags?types[value.type].first:value.type;
    if(!fixed(type)&&type!=TY_INTEGER&&!truth_type(type)) return NULL;
    return value.tags?"ok":"value";
}
static void target_outcomes(TargetOutcome *out,int count,int tasks) {
    int json=target_view.json;
    if(json) fputs(",\"outcomes\":[",stdout);
    else puts("확인한 입력으로 계산을 마쳤을 때의 반환과 기기 중단 예측입니다. 실행 자원과 장치 상태는 별도입니다.");
    for(int j=0;j<count;j++) {
        TargetOutcome *o=out+j;
        TargetValue v=o->value;
        const char *kind=target_outcome_kind(o);
        if(json) {
            printf("%s{\"kind\":\"%s\"",j?",":"",kind?kind:"unknown");
            if(tasks) printf(",\"task\":%d",j+1);
        } else if(tasks) printf("작업 %02x · ",j+1);
        if(!kind) {
            if(!json) fputs("반환 미확인",stdout);
        } else if(o->trap) {
            if(json) printf(",\"runtimeIndex\":%d",o->trap->index);
            else printf("기기 중단 · %s",target_reason(o->trap->reason,0));
        } else if(v.tags==V_ERR) {
            if(json) target_field("code","E_RANGE");
            else fputs("처리 가능한 실패 반환 E_RANGE",stdout);
            target_range_origin(v.range);
        } else {
            Type type=v.tags?types[v.type].first:v.type;
            if(json) { target_field("type",types[type].spelling); fputs(",\"value\":\"",stdout); }
            else fputs(v.tags?"성공 반환 ":"값 반환 ",stdout);
            target_scalar(v,type,json);
            if(json) putchar('"');
        }
        putchar(json?'}':'\n');
    }
    if(json) putchar(']');
}
