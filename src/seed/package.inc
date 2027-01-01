/* ONS1 seed profile. A node's persistent identity is its UUID. The
   expression encoding contains declaration UUIDs, never display names. */

static const char *canonical_literal(Expr *e) {
    if(e->value.type==TY_INTEGER) return num_text(e->value.number);
    /* Store exact decimal literals as a significand and decimal exponent.
       num_literal already validated this input and its resource bounds. */
    const char *s=e->number_literal; char *digits=om_alloc(strlen(s)+1);
    size_t n=0; int after_dot=0,exponent=0;
    for(;*s&&*s!='e'&&*s!='E';++s) {
        if(*s=='.') { after_dot=1; continue; }
        digits[n++]=*s; exponent-=after_dot;
    }
    if(*s) exponent+=(int)strtol(s+1,NULL,10);
    size_t start=0;
    while(start<n && digits[start]=='0') ++start;
    if(start==n) return "0e0";
    while(n>start+1 && digits[n-1]=='0') { --n; ++exponent; }
    digits[n]=0; char suffix[24]; snprintf(suffix,sizeof(suffix),"e%d",exponent);
    return join_text(digits+start,suffix,"");
}
static int has_record_type(Type t) {
    if(types[t].family==F_RECORD) return 1;
    if(types[t].family==F_PLAIN) return 0;
    return has_record_type(types[t].first)||has_record_type(types[t].second);
}
/* Existing built-in types retain their byte representation. A nominal
   leaf is stored by declaration ID, independently of its display name. */
static void write_type(Buffer *b,Type t) {
    if(!has_record_type(t)) { json_string(b,types[t].spelling); return; }
    append(b,"[");
    if(types[t].family==F_RECORD) {
        json_string(b,"record"); append(b,","); json_string(b,record_decls[t]->id);
    } else {
        json_string(b,family_words[types[t].family]); append(b,","); write_type(b,types[t].first);
        if(types[t].family==F_ARRAY) { char n[16]; snprintf(n,sizeof(n),",%u",types[t].array_length); append(b,n); }
        if(types[t].family==F_RESULT||types[t].family==F_TASK) { append(b,","); write_type(b,types[t].second); }
    }
    append(b,"]");
}
static void write_expression(Buffer *b,Expr *e) {
    append(b,"[");
    switch(e->kind) {
        case EX_VALUE:
            if(bit_width(e->value.type)) {
                char digits[67]; append(b,"\"bits\",");
                json_string(b,bit_string(digits,bit_width(e->value.type),e->value.number.n));
                break;
            }
            json_string(b,types[e->value.type].spelling); append(b,",");
            if(e->value.type==TY_TEXT) json_string(b,e->value.text);
            else if(e->value.type==TY_BOOLEAN) append(b,e->value.boolean?"true":"false");
            else if(e->value.type==TY_LOGIC) json_string(b,"unknown_value");
            else json_string(b,canonical_literal(e));
            break;
        case EX_REF:
            append(b,"\"ref\","); json_string(b,e->ref.declaration->id); break;
        case EX_LIST:
            append(b,types[e->type].family==F_ARRAY?"\"array\",":"\"list\","); write_type(b,e->type); append(b,",[");
            for(Expr *item=e->elements;item;item=item->next_element) {
                if(item!=e->elements) append(b,",");
                write_expression(b,item);
            }
            append(b,"]"); break;
        case EX_TEXT_LENGTH: case EX_TEXT_AT: case EX_TEXT_FIND: case EX_TEXT_JOIN: case EX_TEXT_DECODE: case EX_TEXT_NUMBER: case EX_TEXT_TAKE: case EX_TEXT_REPLACE:
            append(b,"\"text."); append(b,e->name); append(b,"\"");
            append(b,","); write_expression(b,e->left);
            if(e->right) { append(b,","); write_expression(b,e->right); }
            if(e->elements) { append(b,","); write_expression(b,e->elements); }
            break;
        case EX_FILE_OPEN: case EX_FILE_BYTE: case EX_FILE_CODE: case EX_FILE_OS_CODE: case EX_FILE_RECEIVE: case EX_FILE_MOVE:
        case EX_FILE_CHUNK: case EX_CHUNK_LENGTH: case EX_CHUNK_AT:
            append(b,"\"file."); append(b,file_operations[e->kind-EX_FILE_OPEN]); append(b,"\"");
            if(e->left) { append(b,","); write_expression(b,e->left); }
            if(e->right) { append(b,","); write_expression(b,e->right); }
            if(e->elements) { append(b,","); write_expression(b,e->elements); }
            break;
        case EX_CHANNEL:
            append(b,"\"channel."); append(b,channel_ops[e->slot]); append(b,"\"");
            if(e->annotation) { append(b,","); write_type(b,e->annotation); }
            if(e->left) { append(b,","); write_expression(b,e->left); }
            if(e->right) { append(b,","); write_expression(b,e->right); }
            break;
        case EX_REASON:
            json_string(b,"task.reason"); append(b,","); write_type(b,e->annotation);
            append(b,","); write_expression(b,e->left); break;
        case EX_CLEANUP: case EX_IS_CLEANUP: case EX_CHILD_FAILED: case EX_SCOPE: case EX_ISSUE_ID: case EX_ISSUES:
        case EX_START: case EX_WAIT: case EX_CANCEL: case EX_CANCELLED:
            append(b,"\"task."); append(b,task_names[e->kind]); append(b,"\"");
            append(b,","); write_expression(b,e->left);
            if(e->right) { append(b,","); write_expression(b,e->right); }
            break;
        case EX_FIXED:
            append(b,"\"machine\","); write_type(b,e->annotation);
            append(b,","); json_string(b,e->name); append(b,","); write_expression(b,e->left);
            if(e->right) { append(b,","); write_expression(b,e->right); }
            break;
        case EX_ARRAY_OP:
            append(b,"\"array."); append(b,array_words[e->slot]); append(b,"\"");
            if(e->slot==ARR_FROM) { append(b,","); write_type(b,e->annotation); }
            append(b,","); write_expression(b,e->left);
            if(e->right) { append(b,","); write_expression(b,e->right); }
            break;
        case EX_AT: case EX_APPEND: case EX_LENGTH: case EX_REPLACE:
            json_string(b,e->kind==EX_AT?"at":e->kind==EX_APPEND?"append":e->kind==EX_REPLACE?"replace":"length");
            append(b,","); write_expression(b,e->left);
            if(e->right) { append(b,","); write_expression(b,e->right); }
            if(e->kind==EX_REPLACE) { append(b,","); write_expression(b,e->elements); }
            break;
        case EX_PROPAGATE:
            append(b,"\"propagate\","); write_expression(b,e->left); break;
        case EX_STRUCTURE_EQUAL:
            append(b,"\"structural_equal\","); write_expression(b,e->left); append(b,","); write_expression(b,e->right); break;
        case EX_VARIANT:
            append(b,"\"variant\","); write_type(b,e->type);
            append(b,","); json_string(b,variants[e->tag].word);
            if(e->left) { append(b,","); write_expression(b,e->left); }
            break;
        case EX_UNARY: case EX_BINARY:
            json_string(b,e->kind==EX_UNARY?"unary":"binary"); append(b,",");
            json_string(b,e->name); append(b,","); write_expression(b,e->left);
            if(e->right) { append(b,","); write_expression(b,e->right); }
            break;
        case EX_FIELD:
            append(b,"\"field\","); write_expression(b,e->left);
            append(b,","); json_string(b,e->ref.declaration->id); break;
        case EX_CALL: case EX_RECORD: case EX_COPY:
            if(e->kind==EX_COPY) { append(b,"\"copy\","); write_expression(b,e->left); }
            else { json_string(b,e->kind==EX_CALL?"call":"record"); append(b,","); json_string(b,e->ref.declaration->id); }
            append(b,",[");
            for(int i=0;i<e->argc;++i) {
                if(i) append(b,",");
                append(b,"["); json_string(b,e->arguments[i].site.declaration->id); append(b,",");
                write_expression(b,e->arguments[i].value); append(b,"]");
            }
            append(b,"]"); break;
    }
    append(b,"]");
}
static void field(Buffer *b,int *count,const char *key) {
    if((*count)++) append(b,",");
    json_string(b,key); append(b,":");
}
static void write_pattern(Buffer *b,Pattern *p) {
    append(b,"["); json_string(b,variants[p->tag].word);
    if(p->inner) { append(b,","); write_pattern(b,p->inner); }
    append(b,"]");
}
static void write_attributes(Buffer *b,Node *n) {
    append(b,"{"); int count=0;
    if(n->module_construct) { field(b,&count,"construct"); json_string(b,"module"); }
    if(n->kind==K_LOOP) {
        if(n->mode==LOOP_TIMES||n->mode==LOOP_EACH) {
            field(b,&count,n->mode==LOOP_TIMES?"count":"items"); write_expression(b,n->expr);
        }
        field(b,&count,"mode"); json_string(b,loop_modes[n->mode]);
    }
    if(n->module) { field(b,&count,"module"); json_string(b,n->module); }
    if(n->name) { field(b,&count,"name"); json_string(b,n->name); }
    if(n->pattern) { field(b,&count,"pattern"); write_pattern(b,n->pattern); }
    if(n->kind==K_SET||n->kind==K_BREAK||n->kind==K_CONTINUE) {
        field(b,&count,"target"); json_string(b,n->target_site.declaration->id);
    }
    if(n->kind==K_LOOP&&n->mode==LOOP_WHILE) { field(b,&count,"test"); write_expression(b,n->expr); }
    if(n->declared && n->kind!=K_SET) { field(b,&count,"type"); write_type(b,n->declared); }
    if(n->expr && n->kind!=K_LOOP) { field(b,&count,"value"); write_expression(b,n->expr); }
    if(n->module) { field(b,&count,"visibility"); json_string(b,visibility_names[n->visibility]); }
    append(b,"}");
}
static void write_node(Buffer *b,Node *n) {
    append(b,"{\"attributes\":"); write_attributes(b,n);
    append(b,",\"children\":[");
    for(Node *child=n->child;child;child=child->next) {
        if(child!=n->child) append(b,",");
        append(b,"{\"id\":"); json_string(b,child->id);
        append(b,",\"positionKey\":");
        char position[24]; snprintf(position,sizeof(position),"%d",child->path[child->depth-1]);
        json_string(b,position); append(b,"}");
    }
    append(b,"],\"id\":"); json_string(b,n->id);
    append(b,",\"kind\":"); json_string(b,kind_names[n->kind]); append(b,"}");
}
static int by_id(const void *a,const void *b) {
    return strcmp((*(Node *const *)a)->id,(*(Node *const *)b)->id);
}
static void revision_hex(const char *source,size_t length,char out[65]) {
    unsigned char digest[32]; BCRYPT_ALG_HANDLE algorithm=NULL;
    if(BCryptOpenAlgorithmProvider(&algorithm,BCRYPT_SHA256_ALGORITHM,NULL,0)!=0)
        om_fail("E_RESOURCE","판본 계산을 시작할 수 없습니다.");
    NTSTATUS status=BCryptHash(algorithm,NULL,0,(PUCHAR)source,(ULONG)length,digest,sizeof(digest));
    BCryptCloseAlgorithmProvider(algorithm,0);
    if(status!=0) om_fail("E_RESOURCE","판본 지문을 계산할 수 없습니다.");
    for(size_t i=0;i<sizeof(digest);++i) snprintf(out+2*i,3,"%02x",(unsigned)digest[i]);
}
static char *revision_hash(const char *source,size_t length) {
    char hex[65];
    revision_hex(source,length,hex);
    char *out=om_alloc(sizeof hex);
    memcpy(out,hex,sizeof hex);
    return out;
}
static void ensure_package_ids(void) {
    if(!package_id) package_id=fresh_uuid();
    if(!package_extensions) package_extensions="{}";
    for(int i=0;i<node_count;++i) {
        if(!nodes[i]->id) {
            const char *id;
            do { id=fresh_uuid(); } while(equal(id,package_id)||node_with_id(id));
            nodes[i]->id=id;
        }
    }
}
/* Drop intermediate allocations while retaining the caller's state and
   the independently owned results copied after the end checkpoint. */
static void discard_between(Allocation *base,size_t base_bytes,Allocation *end,size_t end_bytes) {
    Allocation **link=&allocations;
    while(*link!=end) link=&(*link)->next;
    while(*link!=base) { Allocation *p=*link; *link=p->next; release_allocation(p); }
    allocated-=end_bytes-base_bytes;
}
static char *retain_text(Allocation *base,size_t base_bytes,const char *text) {
    Allocation *end=allocations; size_t end_bytes=allocated;
    char *result=om_copy(text,strlen(text));
    discard_between(base,base_bytes,end,end_bytes);
    return result;
}
static char *serialize_package(void) {
    ensure_package_ids();
    Allocation *base=allocations; size_t base_bytes=allocated;
    Node **ordered=om_alloc((size_t)node_count*sizeof(Node *));
    memcpy(ordered,nodes,(size_t)node_count*sizeof(Node *));
    qsort(ordered,(size_t)node_count,sizeof(Node *),by_id);
    Buffer content={0};
    append(&content,"{\"extensions\":"); append(&content,package_extensions);
    append(&content,has_modules()?",\"formatVersion\":2,\"nodes\":[":",\"formatVersion\":1,\"nodes\":[");
    for(int i=0;i<node_count;++i) {
        if(i) append(&content,",");
        write_node(&content,ordered[i]);
    }
    append(&content,"],\"packageId\":"); json_string(&content,package_id);
    size_t boundary=content.length;
    append(&content,",\"roots\":["); int emitted=0;
    for(int i=0;i<node_count;++i) if(!ordered[i]->parent) {
        if(emitted++) append(&content,",");
        json_string(&content,ordered[i]->id);
    }
    append(&content,"]}");
    const char *hash=revision_hash(content.data,content.length);
    Buffer stored={0};
    append_bytes(&stored,content.data,boundary);
    append(&stored,",\"revision\":"); json_string(&stored,hash);
    append(&stored,content.data+boundary);
    return retain_text(base,base_bytes,stored.data);
}

typedef struct { Json *object,*attrs; const char *id; int visited; } StoredNode;
typedef struct { StoredNode *nodes; int n; Buffer source; } Decoder;

static StoredNode *find_stored(Decoder *d,Json *id) {
    const char *wanted=string_value(id); int low=0,high=d->n;
    while(low<high) {
        int mid=low+(high-low)/2,order=strcmp(wanted,d->nodes[mid].id);
        if(order==0) return &d->nodes[mid];
        if(order<0) high=mid; else low=mid+1;
    }
    bad_package("연결 대상 고정 번호가 없습니다.");
}
static void restore_reference(Decoder *d,Json *id) {
    StoredNode *target=find_stored(d,id);
    const char *name=string_value(property(target->attrs,"name",'"'));
    for(Json *a=target->attrs->child;a;a=a->next) if(equal(a->key,"module")) {
        append(&d->source,display_name(string_value(a))); append(&d->source,"::");
    }
    append(&d->source,display_name(name)); append(&d->source,"@");
    json_string(&d->source,target->id);
}
static void require_count(Json *v,char kind,int count) {
    if(!v||v->kind!=kind||v->count!=count) bad_package("저장된 자리 수 또는 종류가 잘못됐습니다.");
}
static Family restore_type(Decoder *d,Json *v,int depth) {
    if(depth>32) om_fail("E_RESOURCE","저장된 자료형의 중첩 한도를 넘었습니다.");
    if(v->kind=='"') {
        Type type=stored_type(string_value(v)); append(&d->source,types[type].spelling);
        return types[type].family;
    }
    if(v->kind!='['||v->count<2) bad_package("저장된 자료형에 종류와 내용이 필요합니다.");
    const char *kind=string_value(v->child); Json *arg=v->child->next;
    if(equal(kind,"record")) {
        require_count(v,'[',2); StoredNode *n=find_stored(d,arg);
        if(!equal(string_value(property(n->object,"kind",'"')),"record")) bad_package("묶음 종류가 묶음 선언을 가리켜야 합니다.");
        restore_reference(d,arg); return F_RECORD;
    }
    Family family=family_word(kind);
    if(equal(kind,"channel.receive_end")) family=F_CHANNEL_RX;
    if(equal(kind,"channel.send_end")) family=F_CHANNEL_TX;
    if(!family) bad_package("알 수 없는 합성 자료형입니다.");
    require_count(v,'[',family==F_RESULT||family==F_TASK||family==F_ARRAY?3:2);
    append(&d->source,kind); append(&d->source,"<"); restore_type(d,arg,depth+1);
    if(family==F_RESULT||family==F_TASK) { append(&d->source,","); restore_type(d,arg->next,depth+1); }
    if(family==F_ARRAY) {
        if(arg->next->kind!='i') bad_package("배열 길이에는 정수가 필요합니다.");
        append(&d->source,","); append(&d->source,json_copy(arg->next));
    }
    append(&d->source,">"); return family;
}
/* Parentheses are significant for mixed logic, comparisons, and equal-
   precedence operands on the non-associative side of the parse tree. */
static void restore_expression(Decoder *d,Json *expr,int depth,int parent_prec,int right_child) {
    if(depth>300) om_fail("E_RESOURCE","저장된 식이 너무 깊습니다.");
    if(expr->kind!='['||!expr->child) bad_package("저장된 식에 종류가 필요합니다.");
    const char *kind=string_value(expr->child);
    Json *operand=expr->child->next; Buffer *out=&d->source;
    if(equal(kind,"machine")) {
        if(expr->count<4) bad_package("고정 폭 정수식이 불완전합니다.");
        Type t=stored_type(string_value(operand));
        const char *op=string_value(operand->next);
        int bits=bit_arity(op),arity=bits?bits:fixed_arity(op);
        if(!arity||!(bits?machine_scalar(t):equal(op,"widen")?t==TY_INTEGER:fixed(t)))
            bad_package("비트열 또는 정수의 폭과 연산을 확인하세요.");
        require_count(expr,'[',3+arity);
        append(out,bits&&!equal(op,"slice")&&!equal(op,"reinterpret")?"bits":types[t].spelling);
        append(out,"."); append(out,op); append(out,"(");
        Json *arg=operand->next->next;
        restore_expression(d,arg,depth+1,0,0);
        if(arity==2) { append(out,","); restore_expression(d,arg->next,depth+1,0,0); }
        append(out,")"); return;
    }
    if(equal(kind,"list")||equal(kind,"array")) {
        require_count(expr,'[',3);
        if(restore_type(d,operand,0)!=(equal(kind,"list")?F_LIST:F_ARRAY)||operand->next->kind!='[')
            bad_package("모음 종류와 항목 배열이 필요합니다.");
        append(out,".of(");
        for(Json *item=operand->next->child;item;item=item->next) {
            if(item!=operand->next->child) append(out,",");
            restore_expression(d,item,depth+1,0,0);
        }
        append(out,")"); return;
    }
    const TextSignature *text_op=!strncmp(kind,"text.",5)?text_signature(text_operation(kind+5)):NULL;
    if(text_op) {
        require_count(expr,'[',1+text_arity(text_op));
        append(out,kind); append(out,"("); restore_expression(d,operand,depth+1,0,0);
        for(Json *item=operand->next;item;item=item->next) {
            append(out,","); restore_expression(d,item,depth+1,0,0);
        }
        append(out,")"); return;
    }
    if(!strncmp(kind,"array.",6)) {
        int op=0; while(op<ARR_COUNT&&!equal(kind+6,array_words[op])) ++op;
        if(op==ARR_COUNT) bad_package("알 수 없는 배열 연산입니다.");
        require_count(expr,'[',op==ARR_GET||op==ARR_AT||op==ARR_FROM?3:2);
        if(op==ARR_FROM) {
            if(restore_type(d,operand,0)!=F_ARRAY) bad_package("변환 대상이 배열이어야 합니다.");
            operand=operand->next;
        } else append(out,"array");
        append(out,"."); append(out,array_words[op]); append(out,"(");
        restore_expression(d,operand,depth+1,0,0);
        if(operand->next) { append(out,","); restore_expression(d,operand->next,depth+1,0,0); }
        append(out,")"); return;
    }
    if(equal(kind,"at")||equal(kind,"length")||equal(kind,"append")||equal(kind,"replace")) {
        require_count(expr,'[',equal(kind,"length")?2:equal(kind,"replace")?4:3);
        append(out,"list."); append(out,kind); append(out,"(");
        restore_expression(d,operand,depth+1,0,0);
        for(Json *arg=operand->next;arg;arg=arg->next) { append(out,","); restore_expression(d,arg,depth+1,0,0); }
        append(out,")"); return;
    }
    if(equal(kind,"structural_equal")) {
        require_count(expr,'[',3); append(out,"observation.structural_equal(");
        restore_expression(d,operand,depth+1,0,0); append(out,",");
        restore_expression(d,operand->next,depth+1,0,0); append(out,")"); return;
    }
    if(!strncmp(kind,"file.",5)&&file_kind(kind+5)!=EX_VALUE) {
        ExprKind op=file_kind(kind+5);
        require_count(expr,'[',op==EX_FILE_RECEIVE?1:op==EX_FILE_CHUNK&&expr->count==4?4:file_two_operands(op)?3:2);
        append(out,kind); append(out,"(");
        for(Json *arg=operand;arg;arg=arg->next) {
            if(arg!=operand) append(out,",");
            restore_expression(d,arg,depth+1,0,0);
        }
        append(out,")"); return;
    }
    if(!strncmp(kind,"channel.",8)&&channel_op(kind+8)>=0) {
        int op=channel_op(kind+8);
        require_count(expr,'[',op==CH_SEND?3:2); append(out,kind);
        if(op<=CH_DIRECT) {
            append(out,"<"); restore_type(d,operand,0); append(out,">()");
        } else {
            append(out,"("); restore_expression(d,operand,depth+1,0,0);
            if(op==CH_SEND) { append(out,","); restore_expression(d,operand->next,depth+1,0,0); }
            append(out,")");
        }
        return;
    }
    if(equal(kind,"task.reason")) {
        require_count(expr,'[',3); append(out,"task.reason<"); restore_type(d,operand,0);
        append(out,">("); restore_expression(d,operand->next,depth+1,0,0); append(out,")"); return;
    }
    if(!strncmp(kind,"task.",5)&&task_kind(kind+5)!=EX_VALUE) {
        if(expr->count!=2&&!((equal(kind,"task.start")||equal(kind,"task.scope")||equal(kind,"task.cleanup"))&&expr->count==3)) bad_package("작업 연산의 인자 수가 잘못됐습니다.");
        append(out,kind); append(out,"("); restore_expression(d,operand,depth+1,0,0);
        if(operand->next) { append(out,","); restore_expression(d,operand->next,depth+1,0,0); }
        append(out,")"); return;
    }
    if(equal(kind,"propagate")) {
        require_count(expr,'[',2); append(out,"result.propagate(");
        restore_expression(d,operand,depth+1,0,0); append(out,")"); return;
    }
    if(equal(kind,"variant")) {
        if(expr->count<3||expr->count>4) bad_package("저장된 갈래 값의 자리 수가 잘못됐습니다.");
        Family family=restore_type(d,operand,0);
        Variant tag=variant_word(string_value(operand->next));
        if(!tag||variants[tag].family!=family) om_fail("E_TYPE","이 자료형에 없는 갈래입니다.");
        require_count(expr,'[',tag==V_NONE?3:4);
        append(out,"."); append(out,variants[tag].word); append(out,"(");
        if(tag!=V_NONE) restore_expression(d,operand->next->next,depth+1,0,0);
        append(out,")"); return;
    }
    if(equal(kind,"field")) {
        require_count(expr,'[',3);
        restore_expression(d,operand,depth+1,90,0);
        append(out,"."); restore_reference(d,operand->next); return;
    }
    if(equal(kind,"call")||equal(kind,"record")||equal(kind,"copy")) {
        require_count(expr,'[',3); int copy=equal(kind,"copy");
        if(copy) { append(out,"record.copy("); restore_expression(d,operand,depth+1,0,0); }
        else { restore_reference(d,operand); append(out,"("); }
        Json *args=operand->next;
        if(args->kind!='['||args->count>(equal(kind,"call")?MAX_PARAMS:MAX_NODES)) bad_package("입력 또는 칸 목록을 확인하세요.");
        for(Json *arg=args->child;arg;arg=arg->next) {
            require_count(arg,'[',2);
            if(copy||arg!=args->child) append(out,", ");
            restore_reference(d,arg->child); append(out,":");
            restore_expression(d,arg->child->next,depth+1,0,0);
        }
        append(out,")"); return;
    }
    if(equal(kind,"binary")||equal(kind,"unary")) {
        int binary=equal(kind,"binary"); require_count(expr,'[',binary?4:3);
        const char *op=string_value(operand);
        if(binary ? !precedence(op) : !(equal(op,"-")||equal(op,"+")||equal(op,"not")))
            bad_package("지원하는 연산 기호가 필요합니다.");
        int prec=binary?precedence(op):60;
        int group=prec<parent_prec ||
            (prec==parent_prec && (prec==30 || (binary && (prec==70 ? !right_child : right_child)))) ||
            ((prec==10||prec==20) && (parent_prec==10||parent_prec==20) && prec!=parent_prec);
        if(group) append(out,"(");
        if(!binary) { append(out,op); append(out," "); }
        restore_expression(d,operand->next,depth+1,prec,0);
        if(binary) {
            append(out," "); append(out,op); append(out," ");
            restore_expression(d,operand->next->next,depth+1,prec,1);
        }
        if(group) append(out,")");
        return;
    }
    require_count(expr,'[',2);
    if(equal(kind,"ref")) restore_reference(d,operand);
    else if(equal(kind,"bits")) {
        const char *raw=string_value(operand);
        (void)bit_literal(raw); append(out,raw);
    }
    else if(equal(kind,"text")) append(out,quote_name(string_value(operand),'"'));
    else if(equal(kind,"boolean")) {
        if(operand->kind!='t'&&operand->kind!='f') bad_package("판정 값이 잘못됐습니다.");
        append(out,operand->kind=='t'?"true":"false");
    } else if(equal(kind,"logic")) {
        if(!equal(string_value(operand),"unknown_value")) bad_package("저장된 논리 리터럴을 확인하세요.");
        append(out,"logic.unknown_value");
    } else if(equal(kind,"integer")||equal(kind,"rational")) {
        const char *number=string_value(operand);
        if(!digit(*number)) bad_package("수 리터럴에 숫자가 필요합니다.");
        for(const char *p=number;*p;++p) if(!digit(*p)&&*p!='e'&&*p!='-')
            bad_package("정규 수 리터럴이 잘못됐습니다.");
        append(out,number);
    } else bad_package("지원하지 않는 식 종류입니다.");
}
static void restore_pattern(Buffer *out,Json *pattern,Json *attrs,int depth) {
    if(depth>32) om_fail("E_RESOURCE","패턴 중첩 한도를 넘었습니다.");
    if(pattern->kind!='['||pattern->count<1||pattern->count>2) bad_package("저장된 패턴을 확인하세요.");
    Variant tag=variant_word(string_value(pattern->child));
    if(!tag) bad_package("지원하지 않는 패턴 갈래입니다.");
    append(out,variants[tag].word);
    if(tag==V_NONE) { require_count(pattern,'[',1); return; }
    append(out,"(");
    if(pattern->count==2) restore_pattern(out,pattern->child->next,attrs,depth+1);
    else append(out,quote_name(string_value(property(attrs,"name",'"')),'"'));
    append(out,")");
}
static void restore_node(Decoder *d,StoredNode *n,const char *path,int depth) {
    if(depth>OM_PATH_DEPTH) om_fail("E_RESOURCE","포함 트리 깊이 한도를 넘었습니다.");
    if(n->visited++) bad_package("같은 노드가 두 번 포함되거나 포함 순환이 있습니다.");
    task_run->site=(SourceLocation){task_run->site.file,path,NULL,task_run->site.line};
    Json *obj=n->object,*attrs=n->attrs; Buffer *out=&d->source;
    const char *kind=string_value(property(obj,"kind",'"'));
    (void)kind_of(kind);
    append(out,path); append(out," "); append(out,kind); append(out," @id:"); json_string(out,n->id);
    const char *scope=NULL;
    for(Json *v=attrs->child;v;v=v->next) {
        if(equal(v->key,"module")) { scope=string_value(v); continue; }
        if(equal(v->key,"name")) {
            const char *name=string_value(v);
            if(!equal(kind,"case")) { append(out," name:"); append(out,quote_name(name,'"')); }
            if(scope) { append(out," module:"); append(out,quote_name(scope,'"')); }
        }
        else if(equal(v->key,"construct")) {
            if(!equal(kind,"record")||!equal(string_value(v),"module"))
                bad_package("묶음 생성 범위가 잘못됐습니다.");
            append(out," construct:module");
        }
        else if(equal(v->key,"visibility")) {
            const char *vis=string_value(v);
            if(!equal(vis,"module")&&!equal(vis,"package")&&!equal(vis,"public"))
                bad_package("알 수 없는 공개 범위입니다.");
            append(out," visibility:"); append(out,vis);
        }
        else if(equal(v->key,"pattern")) {
            append(out," pattern:"); restore_pattern(out,v,attrs,0);
        }
        else if(equal(v->key,"type")) {
            append(out," type:"); restore_type(d,v,0);
        } else if(equal(v->key,"target")) {
            append(out," target:");
            if(equal(kind,"break")||equal(kind,"continue")) {
                append(out,"@"); json_string(out,find_stored(d,v)->id);
            } else restore_reference(d,v);
        }
        else if(equal(v->key,"mode")) {
            const char *mode=string_value(v); int i=0;
            while(i<=LOOP_FOREVER&&!equal(mode,loop_modes[i])) ++i;
            if(i>LOOP_FOREVER) bad_package("지원하지 않는 반복 방식입니다.");
            append(out," mode:"); append(out,mode);
        }
        else if(equal(v->key,"value")||equal(v->key,"items")||equal(v->key,"test")||equal(v->key,"count")) {
            append(out," "); append(out,v->key); append(out,":"); restore_expression(d,v,0,0,0);
        }
        else bad_package("알 수 없는 문장 속성입니다.");
    }
    append(out,"\n"); Json *children=property(obj,"children",'[');
    int previous=0;
    for(Json *child=children->child;child;child=child->next) {
        require_count(child,'{',2);
        const char *position=string_value(property(child,"positionKey",'"'));
        if(!digit(*position)||*position=='0'||strlen(position)>7) bad_package("자식 순서가 잘못됐습니다.");
        int index=0;
        for(const char *p=position;*p;++p) {
            if(!digit(*p)) bad_package("이번 저장 형식은 양의 정수 순서를 지원합니다.");
            index=index*10+(*p-'0');
        }
        if(index<=previous||index>1000000) bad_package("자식 순서가 중복되거나 범위를 벗어났습니다.");
        previous=index;
        restore_node(d,find_stored(d,property(child,"id",'"')),join_text(path,"-",position),depth+1);
    }
}
static const char *loaded_revision;
static char *decode_package(const char *text) {
    Allocation *base=allocations; size_t base_bytes=allocated;
    const char *cursor=text; Json *doc=read_json(&cursor,0);
    if(*cursor) bad_package("정규 파일 끝에 추가 내용이 있습니다.");
    require_count(doc,'{',6);
    Json *version=property(doc,"formatVersion",'i');
    if(version->end-version->start!=1||(*version->start!='1'&&*version->start!='2')) bad_package("지원하지 않는 저장 형식 판본입니다.");
    Json *revision=property(doc,"revision",'"');
    /* Object order and canonical quoting have already been checked. */
    Json *package=property(doc,"packageId",'"');
    Buffer hashed={0}; append_bytes(&hashed,text,(size_t)(package->end-text)); append(&hashed,revision->end);
    if(!equal(revision_hash(hashed.data,hashed.length),revision->string)) bad_package("판본 지문이 내용과 일치하지 않습니다.");
    char digest[65]; memcpy(digest,revision->string,sizeof(digest));
    const char *id=validate_id(package->string);
    Json *ext=property(doc,"extensions",'{'),*array=property(doc,"nodes",'[');
#ifdef OM_GROW_DOCUMENT
    if(!array->count||array->count>OM_ORIGIN_LIMIT) bad_package("저장된 문장 수가 허용 범위를 벗어났습니다.");
#else
    if(!array->count||array->count>MAX_NODES) bad_package("저장된 문장 수가 허용 범위를 벗어났습니다.");
#endif
    Decoder d={.nodes=om_alloc(sizeof(StoredNode)*(size_t)array->count),.n=array->count};
    int i=0;
    for(Json *v=array->child;v;v=v->next,++i) {
        require_count(v,'{',4);
        const char *nid=validate_id(string_value(property(v,"id",'"')));
        if(i && strcmp(d.nodes[i-1].id,nid)>=0) bad_package("문장 번호가 중복되거나 정렬되지 않았습니다.");
        d.nodes[i]=(StoredNode){.id=nid,.attrs=property(v,"attributes",'{'),.object=v};
    }
    append(&d.source,"@package "); json_string(&d.source,id); append(&d.source," ");
    append_bytes(&d.source,ext->start,(size_t)(ext->end-ext->start)); append(&d.source,"\n");
    Json *root_list=property(doc,"roots",'['); int position=0;
    for(Json *r=root_list->child;r;r=r->next) {
        char label[20]; snprintf(label,sizeof(label),"%d",++position);
        restore_node(&d,find_stored(&d,r),om_copy(label,strlen(label)),1);
    }
    for(int j=0;j<d.n;++j) if(!d.nodes[j].visited) bad_package("루트에서 도달할 수 없는 문장이 있습니다.");
    if(d.source.length>1024*1024) om_fail("E_RESOURCE","복원한 텍스트가 씨앗 실행기 한도를 넘습니다.");
    /* stored_type interns spellings in this temporary arena. The normal
       checker rebuilds the type table from the restored document. */
    reset_document();
    char *source=retain_text(base,base_bytes,d.source.data);
    loaded_revision=om_copy(digest,64);
    return source;
}
static void reset_document(void) {
#ifdef OM_REUSE_LIBRARY
    if(has_linked_units) {
        memset(linked_units,0,sizeof(linked_units));
        has_linked_units=0;
    }
#endif
    memset(channel_state,0,sizeof(channel_state));
    node_count=0; function_count=0; roots=NULL;
    type_uses=NULL; type_count=FIRST_COMPOUND; stored_type_only=0; reading_owner=NULL;
    memset(record_decls,0,(size_t)type_capacity*sizeof(*record_decls));
    memset(traits+FIRST_COMPOUND,0,(size_t)(type_capacity-FIRST_COMPOUND)*sizeof(*traits));
#ifdef OM_GROW_DOCUMENT
    functions=NULL;
#else
    memset(functions,0,sizeof(functions));
#endif
    tool_document_location(task_run->site.file); package_id=NULL; package_extensions=NULL; loaded_revision=NULL;
}
static char *load_package(const char *original) {
#ifdef OM_REUSE_LIBRARY
    Allocation *input=allocations; size_t input_bytes=allocated;
    if(collecting_units) unit_replayable=1;
#endif
    char *source=decode_package(original);
#ifdef OM_REUSE_LIBRARY
    Allocation *checkpoint=allocations; size_t bytes=allocated;
#endif
    parse_document(source); check_document();
    Allocation *base=allocations; size_t base_bytes=allocated;
    if(!equal(serialize_package(),original)) bad_package("프로그램을 복원했을 때 정규 표현이 달라집니다.");
    release_since(base,base_bytes);
#ifdef OM_REUSE_LIBRARY
    if(collecting_units && unit_replayable) remember_unit(source,checkpoint,bytes,input,input_bytes);
#endif
    return source;
}
static char *check_text_document(char *source,int *is_package) {
    *is_package=source[0]=='{';
    if(*is_package) {
        if(source_has_bom) bad_package("정규 패키지는 UTF-8 표식 없이 저장합니다.");
        return load_package(source);
    }
    if(strlen(source)+(source_has_bom?3u:0u)>1024*1024) om_fail("E_RESOURCE","소스 파일 한도를 넘습니다.");
    parse_document(source); check_document();
    return source;
}
static char *load_checked(const char *path,int *is_package) {
    tool_document_location(path);
    return check_text_document(read_limited(path,ONS_LIMIT),is_package);
}
static void save_checked_package(const char *destination) {
    char *stored=serialize_package();
    reset_document(); tool_document_location(destination); (void)load_package(stored);
    save_new_file(destination,stored,0);
}
static int pack_sources(int argc,char **argv) {
    for(int i=3;i<argc;++i) {
        tool_document_location(argv[i]);
        char *source=read_source(task_run->site.file);
        parse_document(source);
    }
    check_document(); save_checked_package(argv[2]); puts("패키지를 저장했습니다."); return 0;
}
