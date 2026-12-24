#include "seed/gc.inc"
typedef struct { Value *slots; int depth; Type result_type; int propagating; Value failure; Node *jump; } Frame;
static Value eval(Expr *e,Frame *frame,int depth);
static Value run_function(int index,Value *arguments,int depth);
static int run_body(Node *n,Frame *frame,Value *result) {
    for(;n;n=n->next) {
        location(n); om_tick();
        gc_safe();
        switch(n->kind) {
            case K_CONST: case K_VAR: case K_SET: {
                Value next=eval(n->expr,frame,0);
                if(frame->propagating) return 1;
                frame->slots[n->slot]=next; break;
            }
            case K_RETURN:
                *result=eval(n->expr,frame,0);
                if(!frame->propagating) current_line=n->expr->line;
                return 1;
            case K_CALL: (void)eval(n->expr,frame,0); if(frame->propagating) return 1; break;
            case K_BREAK: case K_CONTINUE: frame->jump=n; return 1;
            case K_LOOP: {
                Value header={0}; unsigned remaining=0;
                if(n->mode==LOOP_EACH||n->mode==LOOP_TIMES) {
                    header=eval(n->expr,frame,0); if(frame->propagating) return 1;
                    if(n->mode==LOOP_EACH) remaining=header.length;
                    else {
                        if(header.number.sign<0) om_fail("E_DOMAIN","반복 횟수는 0 이상이어야 합니다.");
                        if(!num_bounded_unsigned(header.number,UINT_MAX,&remaining)) remaining=UINT_MAX;
                    }
                }
                GcRoot loop;
                gc_push(&loop,&header,1);
                for(unsigned index=0;;++index) {
                    location(n); om_tick(); gc_safe();
                    if(n->mode==LOOP_EACH||n->mode==LOOP_TIMES) {
                        if(index==remaining) break;
                        if(n->mode==LOOP_EACH) frame->slots[n->slot]=list_item(header,index);
                    } else if(n->mode==LOOP_WHILE) {
                        Value test=eval(n->expr,frame,0);
                        if(frame->propagating) { gc_pop(&loop); return 1; }
                        if(!test.boolean) break;
                    }
                    if(run_body(n->child,frame,result)) {
                        Node *jump=frame->jump;
                        if(!jump||jump->target_site.declaration!=n) { gc_pop(&loop); return 1; }
                        frame->jump=NULL;
                        if(jump->kind==K_BREAK) break;
                    }
                }
                gc_pop(&loop);
                break;
            }
            case K_MATCH: {
                Value subject=eval(n->expr,frame,0);
                if(frame->propagating) return 1;
                Value *part=&subject;
                CaseTree *tree=n->cases;
                while(!tree->branch) {
                    if(!part||!part->tag) om_fail("E_INTERNAL","대조 대상의 갈래가 없습니다.");
                    tree=tree->side[variants[part->tag].side];
                    if(part->inline_type) { subject=unwrap(*part); part=&subject; }
                    else part=part->payload;
                }
                if(tree->branch->name) {
                    if(!part) om_fail("E_INTERNAL","경우에 연결할 값이 없습니다.");
                    frame->slots[tree->branch->slot]=*part;
                }
                if(run_body(tree->branch->child,frame,result)) return 1;
                break;
            }
            case K_IF: {
                Value condition=eval(n->expr,frame,0);
                if(frame->propagating) return 1;
                Kind selected=condition.boolean==LOGIC_UNKNOWN?K_UNKNOWN:condition.boolean?K_THEN:K_ELSE;
                for(Node *b=n->child;b;b=b->next) if(b->kind==selected)
                    if(run_body(b->child,frame,result)) return 1;
                break;
            }
            default: om_fail("E_INTERNAL","검사되지 않은 본문입니다.");
        }
    }
    return 0;
}
static Value run_function(int index,Value *arguments,int depth) {
    if(depth>MAX_DEPTH) om_fail("E_RESOURCE","함수 호출 깊이 한도(64)를 넘었습니다.");
    Function *f=&functions[index];
    Frame frame={.slots=om_alloc((size_t)(f->slots?f->slots:1)*sizeof(Value)),.depth=depth,.result_type=f->result};
    for(int i=0;i<f->params;++i) frame.slots[f->inputs[i]->slot]=arguments[i];
    GcRoot locals;
    gc_push(&locals,frame.slots,f->slots);
    Value result={0};
    if(!run_body(body_start(f),&frame,&result)) om_fail("E_INTERNAL","반환 경로 검사에 실패했습니다.");
    gc_pop(&locals);
    if(frame.propagating) return frame.failure;
    result.type=f->result; return result;
}
enum { VALUE_COMPARE_DEPTH=128 };
static int compare_values(Value a,Value b,int depth) {
    if(depth>VALUE_COMPARE_DEPTH) om_fail("E_RESOURCE","값 비교의 중첩 한도를 넘었습니다.");
    if(sequence_type(a.type)||types[a.type].family==F_RECORD) {
        if(a.length!=b.length) return 1;
        for(unsigned i=0;i<a.length;++i) { om_tick(); if(compare_values(list_item(a,i),list_item(b,i),depth+1)) return 1; }
        return 0;
    }
    if(types[a.type].family) {
        if(types[a.type].family==F_FILE_CHUNK) return a.length!=b.length||memcmp(a.text,b.text,a.length)!=0;
        if(channel_end(types[a.type].family)) return a.payload!=b.payload;
        if(file_family(types[a.type].family)||types[a.type].family==F_CHANNEL_ERROR) return a.boolean!=b.boolean||a.length!=b.length;
        if(types[a.type].family==F_TASK||types[a.type].family==F_ISSUE) return a.payload!=b.payload;
        if(types[a.type].family==F_START_ERROR||types[a.type].family==F_STOP_REASON) return a.boolean-b.boolean;
        if(a.tag!=b.tag) return 1;
        if(a.tag==V_NONE) return 0;
        return compare_values(unwrap(a),unwrap(b),depth+1);
    }
    if(numeric(a.type)||machine_scalar(a.type)) return num_compare(a.number,b.number);
    if(a.type==TY_TEXT) {
        if(!a.text||!b.text) om_fail("E_INTERNAL","글자 값의 내부 상태가 올바르지 않습니다.");
        ROW_TOUCH(a,'L'); ROW_TOUCH(b,'R');
        return strcmp(a.text,b.text);
    }
    return a.boolean-b.boolean;
}
static int target_equality(Value a,Value b,int depth) {
    if(depth>VALUE_COMPARE_DEPTH) om_fail("E_RESOURCE","값 비교의 중첩 한도를 넘었습니다.");
    if(sequence_type(a.type)||types[a.type].family==F_RECORD) {
        if(a.length!=b.length) return LOGIC_FALSE;
        int result=LOGIC_TRUE;
        for(unsigned i=0;i<a.length;++i) {
            om_tick(); int same=target_equality(list_item(a,i),list_item(b,i),depth+1);
            if(same==LOGIC_FALSE) return LOGIC_FALSE;
            if(same==LOGIC_UNKNOWN) result=LOGIC_UNKNOWN;
        }
        return result;
    }
    if(types[a.type].family==F_OBSERVATION && (a.tag==V_UNCONFIRMED||b.tag==V_UNCONFIRMED))
        return LOGIC_UNKNOWN;
    if(types[a.type].family) {
        if(types[a.type].family>=F_CHANNEL_RX||file_family(types[a.type].family)||types[a.type].family==F_TASK||types[a.type].family==F_ISSUE||types[a.type].family==F_START_ERROR||types[a.type].family==F_STOP_REASON)
            return compare_values(a,b,depth)==0;
        if(a.tag!=b.tag) return LOGIC_FALSE;
        if(a.tag==V_NONE) return LOGIC_TRUE;
        return target_equality(unwrap(a),unwrap(b),depth+1);
    }
    if(truth_type(a.type) && (a.boolean==LOGIC_UNKNOWN||b.boolean==LOGIC_UNKNOWN)) return LOGIC_UNKNOWN;
    return compare_values(a,b,depth)==0;
}
/* Callers root all operands across allocation. Copy precisely the visible
   prefix: another list may have subsequently appended to the same storage. */
static Value replace_list(Type option,Value list,unsigned position,Value item) {
    if(!position) return (Value){.type=option,.tag=V_NONE};
    if(uses_pages(list)) {
        if(page_reserve(list)>available_bytes()) {
            GcRoot keep,add;
            gc_push(&keep,&list,1); gc_push(&add,&item,1);
            gc_collect(); gc_pop(&add); gc_pop(&keep);
        }
        Value next=page_change(list,position-1,item);
        return (Value){.type=option,.inline_type=list.type,.tag=V_SOME,
                       .storage=next.storage,.length=next.length};
    }
    item.type=types[list.type].first;
    int pack=list.storage->packed&&packed_fits(item);
    size_t bytes=(size_t)list.length*(pack?dense_cell_bytes(item.type):sizeof(Value));
    bytes+=sizeof(Allocation)+sizeof(ListStorage);
    if(bytes>available_bytes()) gc_room(bytes);
    ListStorage *copy=list_clone(list,list.length,list.length,pack);
    flat_assign(copy,position-1,item);
    return (Value){.type=option,.inline_type=list.type,.tag=V_SOME,.storage=copy,.length=list.length};
}
static unsigned list_position(Value list,Value index) {
    unsigned position=0;
    return num_bounded_unsigned(index.number,list.length,&position)?position:0;
}
static Value some_item(Type option,Value item) {
    /* Never borrow an interior pointer into storage that can later be freed. */
    if(!item.tag) {
        item.inline_type=item.type; item.type=option; item.tag=V_SOME; return item;
    }
    Value result={.type=option,.tag=V_SOME,.payload=om_alloc(sizeof(Value))};
    *result.payload=item; return result;
}
static Value array_value(ArrayOp op,Type t,Value a,unsigned offset) {
    if(op==ARR_LENGTH) return (Value){.type=t,.number={.word=1,.sign=a.length!=0,.n=a.length,.d=1}};
    if(op==ARR_GET||(op==ARR_AT&&offset<a.length)) {
        Value item=list_item(a,offset);
        ROW_TOUCH(item,'A');
        return op==ARR_GET?item:some_item(t,item);
    }
    if(op==ARR_TO) { a.type=t; return a; }
    if(op==ARR_FROM&&a.length==array_lengths[types[t].first]) {
        a.type=types[t].first; return some_item(t,a);
    }
    return (Value){.type=t,.tag=V_NONE};
}
static unsigned array_offset(Value source,Value index) {
    unsigned offset;
    return source.length&&num_bounded_unsigned(index.number,source.length-1,&offset)?offset:source.length;
}
/* Text has no embedded NUL. Literals, input rows and OBC constants cache
   their byte size; small host-created messages can omit the cache. */
static unsigned text_bytes(Value text) {
    ROW_TOUCH(text,'B');
    return text.length?text.length:(unsigned)strlen(text.text);
}
/* Join immutable values once. The sum cannot silently wrap or be truncated.
   A decoded byte list must meet the same NUL-free UTF-8 invariant as literals. */
static Value text_join(Value list) {
    size_t total=0;
    for(unsigned i=0;i<list.length;++i) {
        unsigned n=text_bytes(list_item(list,i));
        if(n>=MEMORY_LIMIT-total) om_fail("E_RESOURCE","합친 글자가 실행기 메모리 한도를 넘습니다.");
        total+=n;
    }
    if(!total) return (Value){.type=TY_TEXT,.text=""};
    if(list.length==1) return list_item(list,0);
    char *s=om_alloc(total+1),*dst=s;
    for(unsigned i=0;i<list.length;++i) {
        Value v=list_item(list,i); unsigned n=text_bytes(v);
        memcpy(dst,v.text,n); dst+=n;
    }
    return (Value){.type=TY_TEXT,.text=s,.length=(unsigned)total};
}
static Value text_decode(Type result,Value list) {
    char *s=om_alloc((size_t)list.length+1);
    for(unsigned i=0;i<list.length;++i) {
        unsigned part;
        if(!num_bounded_unsigned(list_item(list,i).number,255,&part))
            return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_BYTE_RANGE"};
        if(!part) return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_TEXT_NUL"};
        s[i]=(char)part;
    }
    if(list.length&&!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,(int)list.length,NULL,0))
        return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_UTF8"};
    return (Value){.type=result,.tag=V_OK,.inline_type=TY_TEXT,.text=s,.length=list.length};
}
#include "seed/text_replace.inc"
static Value binary_value(ExprKind kind,const char *op,Type type,Value a,Value b) {
    if(kind==EX_TEXT_AT) {
        unsigned size=text_bytes(a),offset;
        if(!size||!num_bounded_unsigned(b.number,size-1,&offset))
            return (Value){.type=type,.tag=V_NONE};
        unsigned byte=(unsigned char)a.text[offset];
        return some_item(type,(Value){.type=TY_INTEGER,.number={.word=1,.sign=byte!=0,.n=byte,.d=1}});
    }
    Value result={.type=type};
    if(kind==EX_FIXED&&bit_width(a.type)) return bit_binary(op,type,a,b);
    if(kind==EX_FIXED||(kind==EX_BINARY&&fixed(a.type)&&fixed_math(op)))
        return fixed_binary(op,type,a.number,b.number);
    if(kind==EX_STRUCTURE_EQUAL) { result.boolean=compare_values(a,b,0)==0; return result; }
    if(kind==EX_AT) {
        unsigned index=list_position(a,b);
        if(!index) return (Value){.type=type,.tag=V_NONE};
        Value item=list_item(a,index-1);
        ROW_TOUCH(item,'I');
        return some_item(type,item);
    }
    if(kind==EX_APPEND) {
        /* A large copy may exhaust headroom before the next scheduled
           collection. Both operands, including a freshly computed element,
           must survive the retry. No other primitive collects mid-step. */
        Type t=types[a.type].first;
        int packed=a.storage&&a.storage->packed;
        int fits=packed_scalar(t)||(packed&&packed_fits(b));
        size_t need=sizeof(Allocation)+sizeof(ListStorage)+((size_t)a.length+1)*(fits?dense_cell_bytes(t):sizeof(Value));
        if(uses_pages(a)?page_reserve(a)>available_bytes():(need>available_bytes()&&(!a.storage||a.storage->used!=a.length||a.storage->capacity==a.length||(packed&&!fits)))) {
            GcRoot list,item;
            gc_push(&list,&a,1); gc_push(&item,&b,1);
            if(uses_pages(a)) gc_collect();
            else gc_room(need);
            gc_pop(&item); gc_pop(&list);
        }
        return append_list(a,b);
    }
    int prec=precedence(op);
    if(prec==10||prec==20) {
        int decisive=prec==10?LOGIC_TRUE:LOGIC_FALSE;
        if(b.boolean==decisive) result.boolean=decisive;
        else result.boolean=a.boolean==LOGIC_UNKNOWN?LOGIC_UNKNOWN:b.boolean;
    }
    else if(prec==30) {
        if(equal(op,"=")||equal(op,"!=")) {
            int same=target_equality(a,b,0);
            result.boolean=equal(op,"=")||same==LOGIC_UNKNOWN?same:!same;
        } else {
            int c=compare_values(a,b,0);
            result.boolean=equal(op,"<")?c<0:equal(op,">")?c>0:equal(op,"<=")?c<=0:c>=0;
        }
    } else result.number=num_binary(op,a.number,b.number);
    return result;
}
static Value unary_value(ExprKind kind,const char *op,Type type,Value a) {
    if(kind==EX_FIXED&&(bit_width(type)||bit_width(a.type))) return bit_unary(op,type,a);
    if(kind==EX_FIXED) return fixed_convert(op,type,a.number);
    if(fixed(a.type)&&equal(op,"-")) return fixed_convert(op,type,num_neg(a.number));
    Value result={.type=type};
    if(kind==EX_TEXT_JOIN) return text_join(a);
    if(kind==EX_TEXT_DECODE) return text_decode(type,a);
    if(kind==EX_TEXT_LENGTH) {
        unsigned n=text_bytes(a);
        return (Value){.type=type,.number={.word=1,.sign=n!=0,.n=n,.d=1}};
    }
    if(kind==EX_LENGTH) {
        char length[24]; snprintf(length,sizeof(length),"%u",a.length);
        result.number=num_literal(length); return result;
    }
    if(kind==EX_UNARY) {
        if(equal(op,"not")) result.boolean=a.boolean==LOGIC_UNKNOWN?LOGIC_UNKNOWN:!a.boolean;
        else result.number=equal(op,"-")?num_neg(a.number):a.number;
        return result;
    }
    om_fail("E_INTERNAL","검사되지 않은 단항 연산입니다.");
}
static Value eval(Expr *e,Frame *frame,int depth) {
    if(depth>128) om_fail("E_RESOURCE","식 실행 깊이 한도를 넘었습니다.");
    current_line=e->line; om_tick(); gc_safe();
    if(e->kind==EX_VALUE) return e->value;
    if(e->kind==EX_RECORD||e->kind==EX_COPY) {
        Node *record=record_decls[e->type];
        Value value={.type=e->type,.length=(unsigned)record->slot};
        Value base={0};
        if(e->kind==EX_COPY) {
            base=eval(e->left,frame,depth+1);
            if(frame->propagating) return (Value){0};
            if(!e->argc) return base;
        }
        if(value.length) {
            value.storage=list_storage(value.length,value.length); value.storage->used=value.length;
            if(e->kind==EX_COPY) memcpy(value.storage->items,base.storage->items,value.length*sizeof(Value));
            else for(Node *f=record->child;f;f=f->next) if(types[f->declared].family==F_OPTION)
                value.storage->items[f->slot]=(Value){.type=f->declared,.tag=V_NONE};
            GcRoot building;
            gc_push(&building,&value,1);
            for(int i=0;i<e->argc;++i) {
                Value item=eval(e->arguments[i].value,frame,depth+1);
                if(frame->propagating) { gc_pop(&building); return (Value){0}; }
                item.type=e->arguments[i].site.declaration->declared; value.storage->items[e->arguments[i].slot]=item;
            }
            gc_pop(&building);
        }
        return value;
    }
    if(e->kind==EX_LIST) {
        Value list={.type=e->type,.length=e->length};
        if(list.length) {
            list.storage=list_storage(list.length,list.length);
            list.storage->used=list.length;
        }
        GcRoot building;
        gc_push(&building,&list,1);
        Expr *item=e->elements;
        for(unsigned index=0;index<list.length;++index) {
            if(!item) om_fail("E_INTERNAL","목록의 항목 수가 선언과 다릅니다.");
            Value value=eval(item,frame,depth+1);
            if(frame->propagating) { gc_pop(&building); return (Value){0}; }
            value.type=types[e->type].first; list.storage->items[index]=value;
            item=item->next_element;
        }
        if(item) om_fail("E_INTERNAL","목록의 항목 수가 선언과 다릅니다.");
        gc_pop(&building);
        return list;
    }
    if(e->kind==EX_PROPAGATE) {
        Value result=eval(e->left,frame,depth+1);
        if(frame->propagating) return (Value){0};
        if(!result.inline_type&&!result.payload) om_fail("E_INTERNAL","성공이나 실패에 담긴 값이 없습니다.");
        if(result.tag==V_OK) return unwrap(result);
        if(result.tag!=V_ERR) om_fail("E_INTERNAL","전파할 결과 갈래가 잘못됐습니다.");
        result.type=frame->result_type; frame->failure=result; frame->propagating=1;
        return (Value){0};
    }
    if(e->kind==EX_REPLACE||e->kind==EX_TEXT_REPLACE) {
        Value args[3]={0};
        GcRoot root;
        gc_push(&root,args,3);
        args[0]=eval(e->left,frame,depth+1);
        if(!frame->propagating) args[1]=eval(e->right,frame,depth+1);
        if(!frame->propagating) args[2]=eval(e->elements,frame,depth+1);
        current_line=e->line;
        Value value=frame->propagating?(Value){0}:e->kind==EX_TEXT_REPLACE?
            text_replace(e->type,args[0],args[1],args[2]):
            replace_list(e->type,args[0],list_position(args[0],args[1]),args[2]);
        gc_pop(&root);
        return value;
    }
    if(e->kind==EX_VARIANT) {
        Value value={.type=e->type,.tag=e->tag};
        if(e->left) {
            value.payload=om_alloc(sizeof(*value.payload));
            GcRoot building;
            gc_push(&building,&value,1);
            *value.payload=eval(e->left,frame,depth+1);
            gc_pop(&building);
            if(frame->propagating) return (Value){0};
            value.payload->type=payload_type(e->type,e->tag);
        }
        return value;
    }
    if(e->kind==EX_REF) { Value r=frame->slots[e->slot]; r.type=e->type; return r; }
    if(e->kind==EX_CALL) {
        Value args[MAX_PARAMS];
        memset(args,0,(size_t)e->argc*sizeof(Value));
        GcRoot pending;
        gc_push(&pending,args,e->argc);
        const char *caller_path=current_path;
        const char *caller_file=source_name,*caller_id=located_id,*caller_id_path=located_path,*caller_id_file=located_file;
        for(int i=0;i<e->argc;++i) {
            args[e->arguments[i].slot]=eval(e->arguments[i].value,frame,depth+1);
            if(frame->propagating) { gc_pop(&pending); return (Value){0}; }
            current_path=caller_path;
        }
        current_line=e->line;
        gc_pop(&pending);
        Value result=run_function(e->fn,args,frame->depth+1);
        current_path=caller_path; current_line=e->line; source_name=caller_file;
        located_id=caller_id; located_path=caller_id_path; located_file=caller_id_file;
        return result;
    }
    Value a=eval(e->left,frame,depth+1),result={0}; result.type=e->type; current_line=e->line;
    if(frame->propagating) return (Value){0};
    if(e->kind==EX_ARRAY_OP) {
        unsigned offset=e->length;
        if(e->right) {
            GcRoot root; gc_push(&root,&a,1);
            Value index=eval(e->right,frame,depth+1); gc_pop(&root);
            if(frame->propagating) return (Value){0};
            if(e->slot==ARR_AT) offset=array_offset(a,index);
        }
        return array_value((ArrayOp)e->slot,e->type,a,offset);
    }
    if(e->kind==EX_FIELD) return a.storage->items[e->slot];
    if(e->kind==EX_TEXT_JOIN||e->kind==EX_TEXT_DECODE||e->kind==EX_TEXT_LENGTH||e->kind==EX_LENGTH||e->kind==EX_UNARY||(e->kind==EX_FIXED&&!e->right))
        return unary_value(e->kind,e->name,e->type,a);
    if(e->kind==EX_BINARY && equal(e->name,"and")&&a.boolean==LOGIC_FALSE) { result.boolean=0; return result; }
    if(e->kind==EX_BINARY && equal(e->name,"or")&&a.boolean==LOGIC_TRUE) { result.boolean=1; return result; }
    GcRoot left;
    gc_push(&left,&a,1);
    Value b=eval(e->right,frame,depth+1); current_line=e->line;
    gc_pop(&left);
    if(frame->propagating) return (Value){0};
    return binary_value(e->kind,e->name,e->type,a,b);
}
static int source_has_bom;
#ifdef OMNIS_APP_INPUTS
/* Only source, lock and package reads made by a listed build are scoped.
   Check the actual opened file before reading any bytes, never a path probe. */
static const wchar_t *app_read_root;
static void check_app_input_file(FILE *file);
#endif
static char *read_file_bytes(const char *path,long limit,size_t *size) {
    FILE *file=_wfopen(wide(path),L"rb");
    if(!file) om_fail("E_IO","소스 파일을 열 수 없습니다.");
#ifdef OMNIS_APP_INPUTS
    if(app_read_root) check_app_input_file(file);
#endif
    if(fseek(file,0,SEEK_END)) { fclose(file); om_fail("E_IO","파일 크기를 읽을 수 없습니다."); }
    long length=ftell(file);
    if(length<0) { fclose(file); om_fail("E_IO","파일 크기를 읽을 수 없습니다."); }
    if(length>limit) { fclose(file); om_fail("E_RESOURCE","파일 크기 한도를 넘었습니다."); }
    if(fseek(file,0,SEEK_SET)) { fclose(file); om_fail("E_IO","파일 시작으로 이동할 수 없습니다."); }
    char *s=om_alloc((size_t)length+1);
    size_t got=fread(s,1,(size_t)length,file); int failed=ferror(file); fclose(file);
#ifdef OMNIS_TEST_FILE_READS
    /* Only the fault runner reports opens of the named fixture files. */
    if(strstr(path,".input-probe.")) fprintf(stderr,"input-read %s\n",path);
#endif
    if(got!=(size_t)length||failed) om_fail("E_IO","소스 파일을 끝까지 읽지 못했습니다.");
    *size=got; return s;
}
static char *source_text(char *s,size_t got) {
    if(memchr(s,0,got)) om_fail("E_UTF8","소스 파일에 NUL 문자가 있습니다.");
    source_has_bom=got>=3 && (unsigned char)s[0]==0xef && (unsigned char)s[1]==0xbb && (unsigned char)s[2]==0xbf;
    if(source_has_bom) s+=3;
    (void)wide(s); return s;
}
static char *read_limited(const char *path,long limit) {
    size_t bytes; char *data=read_file_bytes(path,limit,&bytes);
    return source_text(data,bytes);
}
static char *read_source(const char *path) { return read_limited(path,1024*1024); }
static char *load_checked(const char *path,int *is_package);
static void reset_document(void);
static void save_checked_package(const char *destination);
