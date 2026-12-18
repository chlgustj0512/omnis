/* Seed services for the Omnis expression compiler. The seed expression
   lowerer is excluded from this translation unit. Statement lowering,
   type/name contracts, OBC checks and atomic publication are shared. */
#define OMNIS_BOOTSTRAP_EXPR 1
#define wmain seed_main
#include "bootstrap/portable/gates_seed.h"
#undef wmain

/* The page directory is cleared at the existing document boundaries.
   Sparse pages belong to the build arena, not to the AST or runtime image. */
enum { PLAN_PAGE=256, PLAN_PAGES=OM_ORIGIN_LIMIT/PLAN_PAGE };
_Static_assert(PLAN_PAGES*PLAN_PAGE==OM_ORIGIN_LIMIT,"plan page range");
static Json **programs[PLAN_PAGES];
static Json **plan_slot(Json ***pages,int index) {
    if(index<0||index>=node_count||index>=OM_ORIGIN_LIMIT)
        om_fail("E_LOWER_PROFILE","계획의 원문 위치가 문서 범위를 벗어났습니다.");
    Json **page=pages[index/PLAN_PAGE];
    if(!page) pages[index/PLAN_PAGE]=page=om_alloc(PLAN_PAGE*sizeof(*page));
    return page+index%PLAN_PAGE;
}
#define OM_PLAN_AT(table,index) (*plan_slot((table),(index)))

static void require_plan(int valid) {
    if(!valid) om_fail("E_LOWER_PROFILE","식 명령과 검사된 원문의 구조가 일치하지 않습니다.");
}

static Expr *operand(Expr *e,int index) {
    if(e->kind==EX_REPLACE && index==2) return e->elements;
    if(e->kind==EX_COPY) {
        if(index==0) return e->left;
        --index;
    }
    if(e->kind==EX_CALL || e->kind==EX_RECORD || e->kind==EX_COPY) {
        require_plan(index<e->argc);
        return e->arguments[index].value;
    }
    if(e->kind==EX_LIST) {
        Expr *item=e->elements;
        while(index-- && item) item=item->next_element;
        require_plan(item!=NULL);
        return item;
    }
    require_plan(index<2 && (index?e->right:e->left)!=NULL);
    return index?e->right:e->left;
}

/* An expected fixed width introduces a checked conversion around a written
   integer literal (possibly signed). It has no separate surface child. */
static int implicit_fixed(Expr *e) {
    return e->kind==EX_FIXED && equal(e->name,"of") && !e->literal_head;
}
static Expr *at_route(Expr *root,Json *route) {
    require_plan(route->kind=='[' && route->count<=128);
    for(Json *part=route->child;part;part=part->next) {
        require_plan(part->kind=='i' && *part->start!='-');
        root=operand(implicit_fixed(root)?root->left:root,atoi(part->start));
    }
    return root;
}

static const char *primitive(Expr *e) {
    switch(e->kind) {
        case EX_LENGTH: return "length";
        case EX_AT: return "at";
        case EX_APPEND: return "append";
        case EX_STRUCTURE_EQUAL: return "structural_equal";
        case EX_TEXT_LENGTH: case EX_TEXT_AT: case EX_TEXT_JOIN: case EX_TEXT_DECODE:
        case EX_FIXED: case EX_UNARY: case EX_BINARY: return e->name;
        default: return "";
    }
}

/* A surface name may bind to a function, a nominal constructor, or a
   short variant spelling. Preserve the checker's exact binding and slots. */
static void attach_slots(CoreInst *i,Expr *call) {
    if(!call->argc) return;
    i->arg_slots=om_alloc((size_t)call->argc*sizeof(int));
    for(int k=0;k<call->argc;++k) i->arg_slots[k]=call->arguments[k].slot;
}
static void emit_bound(CoreFunction *f,Node *n,Expr *e) {
    switch(e->kind) {
        case EX_REF:
            core_emit(f,n,e->line,IR_LOAD,e->type,e->slot,0,0); return;
        case EX_VARIANT:
            if(packed_constructors)
                core_emit(f,n,e->line,IR_MAKE_VARIANT,e->type,e->tag,0,0);
            else if(e->left)
                core_emit(f,n,e->line,IR_PAYLOAD,payload_type(e->type,e->tag),e->type,0,0);
            return;
        case EX_PROPAGATE:
            core_emit(f,n,e->line,IR_PROPAGATE,e->left->type,0,0,0); return;
        case EX_COPY: if(!e->argc) return; /* The base is already on the stack. */
            break;
        case EX_RECORD: case EX_CALL: break;
        default: require_plan(0); return;
    }
    CoreOp op=e->kind==EX_CALL?IR_CALL:e->kind==EX_COPY?IR_MAKE_COPY:IR_MAKE_RECORD;
    CoreInst *i=core_emit(f,n,e->line,op,e->type,e->kind==EX_CALL?e->fn:0,e->argc,0);
    attach_slots(i,e);
}

static void emit_effect(CoreFunction *f,Node *n,Expr *e,const char *family,const char *word) {
    if(equal(family,"channel")) {
        require_plan(e->kind==EX_CHANNEL && channel_op(word)==e->slot);
        core_emit(f,n,e->line,IR_CHANNEL,e->type,e->left?e->left->type:e->annotation,0,e->slot);
    } else if(equal(family,"array")) {
        require_plan(e->kind==EX_ARRAY_OP && equal(array_words[e->slot],word));
        core_emit(f,n,e->line,IR_ARRAY_OP,e->type,e->left->type,e->slot,(int)e->length);
    } else {
        int task=equal(family,"task");
        require_plan(e->kind!=EX_VALUE && e->kind==(task?task_kind(word):file_kind(word)));
        /* Resolve the instruction's canonical spelling in the common IR table. */
        for(int k=IR_START;k<=IR_CHUNK_AT;++k) {
            const char *name=core_names[k],*dot=strchr(name,'.');
            if(!dot || (size_t)(dot-name)!=strlen(family) || strncmp(name,family,(size_t)(dot-name)) || !equal(dot+1,word)) continue;
            if(k==IR_START || k==IR_SCOPE || k==IR_CLEANUP) {
                Expr *call=e->left;
                require_plan(call && call->kind==EX_CALL);
                attach_slots(core_emit(f,n,e->line,(CoreOp)k,e->type,call->fn,call->argc,e->right!=NULL),call);
            } else {
                core_emit(f,n,e->line,(CoreOp)k,e->type,e->left?e->left->type:0,
                          k==IR_FILE_MOVE?e->right->type:0,0);
            }
            return;
        }
        require_plan(0);
    }
}

static void lower_expr(CoreFunction *f,Node *n,Expr *root) {
    location(n);
    Json *schedule=OM_PLAN_AT(programs,n->document_index);
    require_plan(schedule && schedule->kind=='[' && schedule->count>0);
    int labels[129],open=0;
    Expr *owners[129];
    for(Json *row=schedule->child;row;row=row->next) {
        require_plan(row->kind=='[' && row->count==3);
        const char *op=string_value(row->child),*word=string_value(row->child->next->next);
        Expr *bound=at_route(root,row->child->next);
        int converted=implicit_fixed(bound);
        Expr *e=converted?bound->left:bound;
        int line=e->line;
        if(equal(op,"step")) {
            if(converted) core_emit(f,n,bound->line,IR_TICK,0,0,0,0);
            core_emit(f,n,line,IR_TICK,0,0,0,0);
            /* The native ABI opens a result before evaluating its payload. */
            if(!packed_constructors && e->kind==EX_VARIANT)
                core_emit(f,n,line,IR_VARIANT,e->type,e->tag,0,0);
            continue;
        }
        else if(equal(op,"constant") ||
                (equal(op,"read.name") && e->kind==EX_VALUE && e->keyword_candidate &&
                 !e->ref.id && e->name && variant_word(canonical(e->name))==V_UNCONFIRMED &&
                 e->value.type==TY_LOGIC && e->value.boolean==LOGIC_UNKNOWN)) {
            require_plan(e->kind==EX_VALUE);
            CoreInst *i=core_emit(f,n,line,IR_CONST,e->type,0,0,0);
            i->literal=&e->value; i->primitive=e->number_literal;
        } else if(equal(op,"read.name") || equal(op,"invoke") || equal(op,"make.copy")
                  || equal(op,"make.variant") || equal(op,"propagate")) {
            if(equal(op,"read.name")) require_plan(e->kind==EX_REF||e->kind==EX_VARIANT);
            if(equal(op,"invoke")) require_plan(e->kind==EX_CALL||e->kind==EX_RECORD||
                                               e->kind==EX_VARIANT||e->kind==EX_PROPAGATE);
            if(equal(op,"make.copy")) require_plan(e->kind==EX_COPY);
            if(equal(op,"make.variant")) require_plan(e->kind==EX_VARIANT);
            if(equal(op,"propagate")) require_plan(e->kind==EX_PROPAGATE);
            emit_bound(f,n,e);
        } else if(equal(op,"unary") || equal(op,"binary")) {
            int binary=equal(op,"binary");
            require_plan(word[0] && equal(word,primitive(e)) && e->left && !!e->right==binary);
            CoreInst *i=core_emit(f,n,line,binary?IR_BINARY:IR_UNARY,e->type,e->left->type,
                                  binary?e->right->type:(int)e->kind,binary?(int)e->kind:0);
            i->primitive=word;
        } else if(equal(op,"short")) {
            require_plan(e->kind==EX_BINARY && equal(word,e->name) &&
                         (equal(word,"and")||equal(word,"or")) && open<129);
            owners[open]=e; labels[open]=core_label(f);
            core_emit(f,n,line,IR_SHORT,e->type,equal(word,"or"),labels[open++],0);
        } else if(equal(op,"mark")) {
            require_plan(open && owners[open-1]==e);
            core_mark(f,labels[--open]);
        } else if(equal(op,"file") || equal(op,"task") || equal(op,"channel") || equal(op,"array")) {
            emit_effect(f,n,e,op,word);
        } else if(equal(op,"list.replace")) {
            require_plan(e->kind==EX_REPLACE);
            core_emit(f,n,line,IR_LIST_REPLACE,e->type,0,0,0);
        } else if(equal(op,"make.list")) {
            require_plan(e->kind==EX_LIST);
            core_emit(f,n,line,IR_MAKE_LIST,e->type,(int)e->length,0,0);
        } else if(equal(op,"field.get")) {
            require_plan(e->kind==EX_FIELD);
            core_emit(f,n,line,IR_FIELD,e->type,e->left->type,e->slot,0);
        } else require_plan(0);
        if(converted) {
            require_plan(equal(op,"constant") || equal(op,"unary"));
            core_emit(f,n,bound->line,IR_UNARY,bound->type,e->type,EX_FIXED,0)->primitive="of";
        }
    }
    require_plan(!open);
}

#ifdef OMNIS_BOOTSTRAP_FLOW
#include "flow_link.inc"
#endif
#ifdef OMNIS_BOOTSTRAP_BIND
/* Buffer observations until the whole input and, for ONS, the canonical
   round trip have passed. The source check itself supplies every answer. */
typedef struct LocalUse LocalUse;
struct LocalUse {
    LocalUse *next;
    const char *site,*site_id;
    int line,write;
    Node *decl;
    size_t begin,end;
};
static int observe_locals;
static LocalUse *local_uses,**local_tail=&local_uses;
static void report_local_use(Reference *ref,const Binding *binding,int writing) {
    if(!observe_locals) return;
    LocalUse *u=om_alloc(sizeof(*u));
    *u=(LocalUse){.site=current_path,.site_id=located_id,.line=current_line,.write=writing,
                  .decl=binding->node,.begin=ref->start,.end=ref->suffix_end?ref->suffix_end:ref->end};
    *local_tail=u; local_tail=&u->next;
}
static void nullable_text(const char *s) { if(s) print_core_string(s); else fputs("null",stdout); }
static int print_local_uses(int packed) {
    fputs("{\"revision\":",stdout); nullable_text(loaded_revision);
    fputs(",\"uses\":[",stdout);
    for(LocalUse *u=local_uses;u;u=u->next) {
        Node *d=u->decl;
        if(u!=local_uses) putchar(',');
        fputs("{\"statement\":",stdout); print_core_string(u->site);
        fputs(",\"statementId\":",stdout); nullable_text(u->site_id);
        printf(",\"role\":\"%s\"",u->write?"write":"read");
        if(!packed) {
            size_t bom=source_has_bom?3u:0u;
            printf(",\"line\":%d,\"begin\":%zu,\"end\":%zu",u->line,u->begin+bom,u->end+bom);
        }
        fputs(",\"declaration\":",stdout);
        print_core_string(d->path_text);
        fputs(",\"id\":",stdout); nullable_text(d->id);
        fputs(",\"name\":",stdout); print_core_string(d->name);
        fputs(",\"type\":",stdout); print_core_string(types[d->binding_type].spelling);
        printf(",\"slot\":%d}",d->slot);
    }
    puts("]}"); return fflush(stdout)==EOF;
}
typedef struct { Node *statement; int index,emitted; } CallView;

static int identified_type(Type t) {
    if(types[t].family==F_RECORD) return record_decls[t]->id!=NULL;
    if(types[t].family==F_PLAIN) return 1;
    return identified_type(types[t].first) && identified_type(types[t].second);
}
static void call_type(Buffer *out,Type t) {
    json_string(out,types[t].spelling);
    if(has_record_type(t) && identified_type(t)) {
        append(out,",\"canonicalType\":"); write_type(out,t);
    }
}
static void print_call(Expr *e,void *context) {
    CallView *view=context;
    const char *kind;
    Node *target=e->ref.declaration;
    switch(e->kind) {
        case EX_CALL: kind="call"; break;
        case EX_RECORD: kind="construct"; break;
        case EX_COPY: kind="copy"; target=record_decls[e->type]; break;
        case EX_FIELD: kind="field"; break;
        default: return;
    }
    Allocation *before=allocations; size_t bytes=allocated;
    Buffer row={0};
    append(&row,"{\"statement\":"); write_location(&row,view->statement,1);
    write_flow_index(&row,"index",view->index++);
    append(&row,",\"kind\":"); json_string(&row,kind);
    append(&row,",\"target\":"); write_location(&row,target,1);
    append(&row,",\"type\":"); call_type(&row,e->type);
    append(&row,",\"arguments\":[");
    for(int k=0;k<e->argc;++k) {
        Argument *a=e->arguments+k;
        if(k) append(&row,",");
        append(&row,"{\"target\":"); write_location(&row,a->site.declaration,1);
        write_flow_index(&row,"slot",a->slot);
        append(&row,",\"type\":"); call_type(&row,a->site.declaration->declared);
        append(&row,"}");
    }
    append(&row,"]}");
    if(view->emitted++) putchar(',');
    fputs(row.data,stdout);
    release_since(before,bytes);
}
static void print_context(Expr *e,void *context) {
    if(!e->context_basis) return;
    CallView *view=context;
    Allocation *before=allocations; size_t bytes=allocated;
    Buffer row={0};
    append(&row,"{\"statement\":"); write_location(&row,view->statement,1);
    write_flow_index(&row,"index",view->index++);
    append(&row,",\"form\":"); json_string(&row,context_form(e));
    if(e->kind==EX_VARIANT) { append(&row,",\"tag\":"); json_string(&row,context_tag(e)); }
    append(&row,",\"basis\":"); json_string(&row,e->context_basis);
    append(&row,",\"type\":"); call_type(&row,e->type);
    if(e->context_expected) { append(&row,",\"expected\":"); json_string(&row,types[e->context_expected].spelling); }
    append(&row,"}");
    if(view->emitted++) putchar(',');
    fputs(row.data,stdout); release_since(before,bytes);
}
static const char *wanted_operator;
static void print_operator(Expr *e,void *context) {
    if(e->kind!=EX_BINARY && e->kind!=EX_UNARY && e->kind!=EX_STRUCTURE_EQUAL &&
       !(width_contracts && e->kind==EX_FIXED)) return;
    CallView *view=context;
    int index=view->index++;
    if(wanted_operator && !equal(wanted_operator,operator_word(e))) return;
    Allocation *before=allocations; size_t bytes=allocated;
    Buffer row={0};
    Node *owner=view->statement;
    while(owner->parent) owner=owner->parent;
    append(&row,"{\"function\":"); write_location(&row,owner,1);
    append(&row,",\"statement\":"); write_location(&row,view->statement,1);
    write_flow_index(&row,"index",index);
    append(&row,",\"op\":"); json_string(&row,operator_word(e));
    append(&row,",\"operands\":[{\"type\":"); call_type(&row,e->left->type);
    if(e->right) { append(&row,"},{\"type\":"); call_type(&row,e->right->type); }
    append(&row,"}],\"type\":"); call_type(&row,e->type); append(&row,"}");
    if(view->emitted++) putchar(',');
    fputs(row.data,stdout); release_since(before,bytes);
}
static int print_checked_view(int packed,const char *selector,const char *source,const char *field,
                              void (*visit)(Expr *,void *)) {
    Node *selected=NULL;
    if(selector) {
        for(int i=0;i<node_count;++i) {
            Node *n=nodes[i];
            if((!packed && !n->unit && equal(n->path_text,selector)) ||
               ((packed||active_lock) && n->id && equal(n->id,selector))) { selected=n; break; }
        }
        if(!selected) om_fail("E_VIEW",packed?"이 판본에 문장 고정 주소가 없습니다.":"원문에 문장 번호가 없습니다.");
    }
    fputs("{\"revision\":",stdout); nullable_text(loaded_revision);
    if(active_lock) {
        Buffer origins={0};
        append(&origins,",\"lockSha256\":"); json_string(&origins,revision_hash(active_lock->text,strlen(active_lock->text)));
        write_link_units(&origins,active_lock,source); fputs(origins.data,stdout);
    }
    putchar(','); print_core_string(field); fputs(":[",stdout);
    CallView view={0};
    for(int i=0;i<node_count;++i) if(!selected||nodes[i]==selected) {
        view.statement=nodes[i]; view.index=0;
        visit_expressions(nodes[i]->expr,visit,&view);
    }
    puts("]}"); return fflush(stdout)==EOF;
}
#endif

#ifdef OMNIS_BOOTSTRAP_BIND
static Buffer build_output(const char *input,const char *output,int circuit,int rv64,const char *entry,Net **net) {
    if(circuit) {
        int fn=find_callable(entry);
        *net=compile_net(fn);
        return net_hdl(*net,&core_functions[fn]);
    }
    if(rv64) {
        unsigned prefix=!output||rv_elf_name(output)?RV_ELF:0;
        RvEmit machine=rv_emit_entry(find_entry(*entry?entry:NULL),prefix,rv64-1);
        return (Buffer){.data=(char *)machine.file,.length=machine.file_size};
    }
    return encode_obc(input);
}
#endif
#ifdef OMNIS_BOOTSTRAP_NATIVE
#include "standalone.inc"
#endif

int wmain(int argc,wchar_t **argv) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    SetConsoleOutputCP(CP_UTF8);
    if(argc<2 || (argc==2 && !wcscmp(argv[1],L"--help"))) {
        puts("omnis-build build 원본 새파일 [--circuit 함수 | --rv64 [함수] [--exact | --exact-small | --exact-opt]] [--lock 잠금 --library 패키지 [--recheck-libraries] [--expect-inputs candidateInputKey]]\n"
             "                  [--generator 생성기.obc] [--checker 검사기.obc] [--stats] [--explain-results] [--review-tasks | --reject-dropped] [--task-entry 함수]\n"
             "omnis-build run 원본.omni|꾸러미.ons|실행파일.obc [함수] [--task-quantum 차례당명령수] [--arg 값 ...]\n"
             "omnis-build trace-tasks 원본.omni|꾸러미.ons|실행파일.obc [--turns] [함수] [--task-quantum 차례당명령수] [실행 옵션]\n"
             "omnis-build fold-file 프로그램 시작 누적 완료 --read-file 파일 [--require-ok] [--usage] [--pace-bytes 초당바이트] [--gc-growth-bytes 바이트] [--yield-every 조각수] [--lower-priority] [--trace-progress]\n"
             "omnis-build fold-files 실행파일.obc 시작 누적 완료 --read-file 파일 ... --write-text 새파일\n"
             "omnis-build fold-rows 실행파일.obc 시작 누적 완료 --read-file 표 [--arg 값 ...] [--tsv] [--row-bytes 수] [--require-ok] [--usage | --review-rows]\n"
             "omnis-build check-tasks 실행파일.obc [시작 함수]\n"
             "omnis-build audit-tasks 실행파일.obc [--events] [--responsibility] [--require-read] [함수] [실행 옵션]\n"
             "omnis-build audit-tasks 실행파일.obc (--review [--stream] | --usage) 함수 [--arg 값 ...] [--task-quantum 수] [--channel-bytes 수]\n"
             "omnis-build audit-tasks 실행파일.obc (--review-files [--stream] | --usage-files) 함수 [--arg 값 | --read-file 파일]... [--chunk-bytes 예산] [실행 옵션]\n"
             "omnis-build review-upgrade 후보.ons [선언ID] --consumer 이름 잠금 원본 라이브러리... [--consumer ...]\n"
             "  build와 check-target에서 --expect-inputs에 해당 앱의 candidateInputKey를 지정하면 원문과 후보 잠금 정보를 확인합니다.\n"
             "omnis-build review-readers 원본 [함수 구조번호 또는 고정ID]\n"
             "omnis-build review-readers-linked 함수 잠금 소비자 라이브러리...\n"
             "omnis-build trace-files 실행파일.obc [--effects] [함수] [--read-file 파일 | --arg 값]...\n"
             "omnis-build effects 원본 함수 [--summary | --route 연산 맥락 | --sites 연산 맥락]\n"
             "omnis-build effects-linked 함수 잠금 소비자 라이브러리... [효과 조회 옵션]\n"
               "omnis-build check 실행파일.obc\nomnis-build inspect-rv64 파일.elf\nomnis-build run-rv64 파일.elf|파일.bin [--stats]\n"
               "omnis-build map-rv64 원본 [시작함수] [--exact | --exact-small | --exact-opt] [--lock 잠금 --library 패키지]\n"
               "omnis-build profile-rv64 파일.elf|파일.bin 원본 [시작함수] [연산 옵션] [--lock 잠금 --library 패키지]\nomnis-build verify-rv64 파일.elf|파일.bin 원본 [시작함수] [--exact | --exact-small | --exact-opt] [--lock 잠금 --library 패키지] [--stats]\n"
               "omnis-build pack 새패키지 원본 [원본 ...]\nomnis-build show 패키지 [문장] [--lang ko|en|both]\n"
               "omnis-build locate 원본 [--declaration | --tokens | --type | --expr-types | --fields | --field 속성] [문장번호|고정ID ...] [--expect-sha256 파일지문]\n"
               "omnis-build inputs 패키지 함수 [--module 소속] [--input 입력] [--via 경로] [--paths] [--expect-revision 판본]\n"
               "omnis-build operators 원본\nomnis-build referrers 패키지 판본 고정ID [고정ID ...]\n"
               "omnis-build impact 패키지 판본 고정ID [[--summary] [--read 순번] | --why 도착ID]\n"
               "omnis-build read-refs 패키지 문장\n"
               "omnis-build review-results 패키지 판본\n"
               "omnis-build uses-of 패키지 판본 [--copies | --field 칸ID] 대입문장ID [대입문장ID ...]\n"
               "omnis-build find-reads 패키지 판본 호출자 field|input 소유자 이름 [--module 호출자소속] [--owner-module 소유자소속] [--list] [--choice 0부터]\n"
               "  같은 판본에서 더 찾으려면 --and 뒤에 호출자부터 반복");
        puts("omnis-build edit-members|verify-members 원본 판본 후보 호출자 field|input 소유자 이름 기존값이름 ref|int 새ID또는정수\n"
               "  [--module 호출자소속] [--owner-module 소유자소속] [--from-id 기존ID] [--and 호출자 ...] (검증만 --stats)\n"
               "  칸을 찾거나 바꿀 때 생성과 복사를 구별하려면 --form record 또는 --form copy\n"
               "  생성·복사·호출 결과를 직접 받는 상수 또는 변수를 지정하려면 --into 이름\n"
               "  --into와 함께 조회 전용 --writes, --branches, --history 또는 --uses, 조회·수정용 [--write init|set] [--site-id 문장ID]\n"
               "omnis-build verify-read 원본 판본 후보 문장ID 순번 기존ID ref|int 새ID또는정수\n"
               "omnis-build edit-reads 원본 판본 새후보 문장ID 순번 기존ID ref|int 새ID또는정수 [...]\n"
               "omnis-build verify-reads 원본 판본 후보 문장ID 순번 기존ID ref|int 새ID또는정수 [...] [--stats]\n"
               "  여러 변경은 모두 원본 순번 기준. 직전 문장ID나 기존ID를 반복하려면 = 사용\n"
               "omnis-build diff-args 이전 이전판본 현재 현재판본\n"
               "omnis-build plan-undo 이전 이전판본 현재 현재판본 목록확인값 번호 [번호 ...]\n"
               "omnis-build undo-args|verify-undo 이전 이전판본 현재 현재판본 목록확인값 후보 복구확인값 번호 [번호 ...]\n"
               "omnis-build arg-sites 패키지 판본 문장\n"
               "omnis-build plan-args 패키지 판본 문장 왼쪽|오른쪽 순번 입력 종류 기존값 새값 [...]\n"
               "omnis-build edit-args|verify-args 패키지 판본 후보 확인값 문장 방향 순번 입력 종류 기존값 새값 [...]\n"
               "  호출은 바깥부터 1번, 입력은 이름 또는 @고정ID. 종류는 정수, 글자, 판정. 해당 위치의 모든 실행에 적용\n"
               "omnis-build replace-task-int 패키지 판본 새후보 문장ID 명령위치 함수ID 입력ID 기존정수 새정수\n"
               "omnis-build replace-read-int 패키지 판본 새패키지 문장 순번 기존선언 정수\n"
               "omnis-build replace-ref 패키지 판본 새패키지 문장 순번 기존선언 새선언\n"
               "omnis-build edit 패키지 판본 새패키지 (move 문장 위치 기준 | insert 조각 위치 기준 | remove 문장 | wrap 시작 끝 반복머리) ... [--dense]\n"
               "omnis-build run-revisions 함수 원본 [다음판본 ...] (각 판본의 결과와 재사용 함수 수)\n"
               "omnis-build patch 패키지 판본 새패키지 고정ID 속성 값 [고정ID 속성 값 ...]");
        return 0;
    }
    if(argc>1 && !wcscmp(argv[1],L"check-target")) return target_check_command(argc,argv);
    if(argc>1 && (!wcscmp(argv[1],L"build")||!wcscmp(argv[1],L"map-rv64")||
                  !wcscmp(argv[1],L"verify-rv64"))) return standalone_build(argc,argv);
    int image_review=argc>=3 && (!wcscmp(argv[1],L"audit-tasks")||!wcscmp(argv[1],L"check-tasks")||
                                  !wcscmp(argv[1],L"trace-files"));
    if(image_review || (argc>=4 && !wcscmp(argv[1],L"effects")) || (argc>=5 && !wcscmp(argv[1],L"effects-linked")) ||
       (argc>=4 && !wcscmp(argv[1],L"review-upgrade")) ||
       ((argc==3||argc==4) && !wcscmp(argv[1],L"review-readers")) ||
       (argc>=6 && !wcscmp(argv[1],L"review-readers-linked"))) {
        if(image_review) {
            const wchar_t *ext=wcsrchr(argv[2],L'.');
            if(!ext || _wcsicmp(ext,L".obc")) om_fail("E_ARGUMENT","작업 검토와 파일 추적에는 빌드한 .obc 파일을 지정하세요.");
            /* OBC is already compiled. Keep the verified binding contracts;
               the source generator is unused on this route. */
            om_source_open(sibling_image(L"contracts.obc"),0);
            return seed_main(argc,argv);
        }
        open_standalone_checker(NULL,NULL);
        return seed_main(argc,argv);
    }
      if(argc>=3 && !wcscmp(argv[1],L"locate")) return standalone_locate(argc,argv);
      if(argc>=4 && !wcscmp(argv[1],L"inputs")) return standalone_inputs(argc,argv);
      if(argc==3 && !wcscmp(argv[1],L"operators")) return standalone_operators(utf8(argv[2]));
      if(argc>=5 && !wcscmp(argv[1],L"referrers")) return standalone_referrers(argc,argv);
      if(argc>=5 && !wcscmp(argv[1],L"impact")) return standalone_impact(argc,argv);
      if(argc==4 && !wcscmp(argv[1],L"read-refs")) return om_run_image(argc,argv);
      if(!wcscmp(argv[1],L"find-reads")) return standalone_find_reads(argc,argv);
      if(!wcscmp(argv[1],L"review-results")) return standalone_review_results(argc,argv);
      if(!wcscmp(argv[1],L"uses-of")) return standalone_uses(argc,argv);
      if(argc==10 && !wcscmp(argv[1],L"verify-read")) return standalone_read_changes(argc,argv,0,1,0);
      if(!wcscmp(argv[1],L"verify-reads")) return standalone_read_changes(argc,argv,0,0,0);
      if(!wcscmp(argv[1],L"edit-reads")) return standalone_read_changes(argc,argv,1,0,0);
      if(!wcscmp(argv[1],L"verify-members")) return standalone_read_changes(argc,argv,0,0,1);
      if(!wcscmp(argv[1],L"edit-members")) return standalone_read_changes(argc,argv,1,0,1);
      if(!wcscmp(argv[1],L"diff-args")) return standalone_restore(argc,argv,RESTORE_LIST);
      if(!wcscmp(argv[1],L"plan-undo")) return standalone_restore(argc,argv,RESTORE_PLAN);
      if(!wcscmp(argv[1],L"undo-args")) return standalone_restore(argc,argv,RESTORE_EDIT);
      if(!wcscmp(argv[1],L"verify-undo")) return standalone_restore(argc,argv,RESTORE_VERIFY);
      if(!wcscmp(argv[1],L"arg-sites")) return standalone_arguments(argc,argv,ARG_LIST);
      if(!wcscmp(argv[1],L"plan-args")) return standalone_arguments(argc,argv,ARG_PLAN);
      if(!wcscmp(argv[1],L"edit-args")) return standalone_arguments(argc,argv,ARG_EDIT);
      if(!wcscmp(argv[1],L"verify-args")) return standalone_arguments(argc,argv,ARG_VERIFY);
      if(argc==11 && !wcscmp(argv[1],L"replace-task-int")) return om_run_image(argc,argv);
      if(argc==9 && (!wcscmp(argv[1],L"replace-ref") || !wcscmp(argv[1],L"replace-read-int"))) return om_run_image(argc,argv);
      if(argc>=7 && !wcscmp(argv[1],L"edit")) return om_run_image(argc,argv);
      if(argc>=4 && !wcscmp(argv[1],L"run-revisions")) return om_run_image(argc,argv);
      if(argc>=4 && !wcscmp(argv[1],L"pack")) return om_run_image(argc,argv);
      if(argc>=3 && !wcscmp(argv[1],L"show")) return om_run_image(argc,argv);
      if(argc>=8 && (argc-5)%3==0 && !wcscmp(argv[1],L"patch")) return om_run_image(argc,argv);
    if(argc==2 && !wcscmp(argv[1],L"--version")) { puts("omnis-build/1"); return 0; }
    if(argc>=2 && !wcscmp(argv[1],L"fold-file")) return om_run_image(argc,argv);
    if(argc>=3 && (!wcscmp(argv[1],L"run") || !wcscmp(argv[1],L"trace-tasks") || !wcscmp(argv[1],L"check") || !wcscmp(argv[1],L"fold-rows") || !wcscmp(argv[1],L"fold-files"))) {
        const wchar_t *extension=wcsrchr(argv[2],L'.');
        if(!extension || _wcsicmp(extension,L".obc"))
            om_fail("E_ARGUMENT","실행이나 검사에는 빌드한 .obc 파일을 지정하세요.");
        return om_run_image(argc,argv);
    }
    if(argc==3 && !wcscmp(argv[1],L"run-rv64")) return om_run_image(argc,argv);
    if(argc==4 && !wcscmp(argv[1],L"run-rv64") && !wcscmp(argv[3],L"--stats")) return om_run_image(argc,argv);
    om_fail("E_ARGUMENT","사용 가능한 명령은 omnis-build --help 로 확인하세요.");
#endif
#ifdef OMNIS_BOOTSTRAP_BIND
    if(argc==2 && !wcscmp(argv[1],L"--version")) { puts("omnis-local-contract/1"); return 0; }
    width_contracts=argc>1 && !wcscmp(argv[1],L"--width-contracts");
    operator_contracts=width_contracts || (argc>1 && !wcscmp(argv[1],L"--operator-contracts"));
    context_contracts=operator_contracts || (argc>1 && !wcscmp(argv[1],L"--context-contracts"));
    call_contracts=context_contracts || (argc>1 && !wcscmp(argv[1],L"--call-contracts"));
    if(call_contracts) { --argc; ++argv; }
    const char *lock_path=NULL;
    char **libraries=NULL;
    int library_count=0;
    if(call_contracts && argc>2 && !wcscmp(argv[1],L"--lock")) {
        lock_path=utf8(argv[2]); argc-=2; argv+=2;
        libraries=om_alloc((size_t)argc*sizeof(*libraries));
        while(argc>2 && !wcscmp(argv[1],L"--library")) {
            libraries[library_count++]=utf8(argv[2]); argc-=2; argv+=2;
        }
    }
    const char *target_entry=NULL;
    int circuit=0,rv64=0;
    if(width_contracts && argc==8 && !wcscmp(argv[3],L"--link")) {
        circuit=!wcscmp(argv[1],L"--circuit"); rv64=!wcscmp(argv[1],L"--rv64");
        if(circuit||rv64) { target_entry=utf8(argv[2]); argc-=2; argv+=2; }
    }
    int call_view=call_contracts && (argc==4||argc==5) && !wcscmp(argv[1],L"--call-view");
    if(operator_contracts && argc>3 && !wcscmp(argv[1],L"--operator") && !wcscmp(argv[3],L"--operator-view")) {
        wanted_operator=canonical(utf8(argv[2])); argc-=2; argv+=2;
        if(!precedence(wanted_operator) && !equal(wanted_operator,"not") && !equal(wanted_operator,"structural_equal") &&
           !(width_contracts && (bit_arity(wanted_operator)||fixed_arity(wanted_operator))))
            om_fail("E_VIEW","지원하는 연산 기호나 이름을 지정하세요.");
    }
    int context_view=context_contracts && (argc==4||argc==5) && !wcscmp(argv[1],L"--context-view");
    int operator_view=operator_contracts && (argc==4||argc==5) && !wcscmp(argv[1],L"--operator-view");
    if(argc!=4 && argc!=6 && !call_view && !context_view && !operator_view) return 2;
    const char *checker=utf8(argv[--argc]);
    if(width_contracts) om_width_open(checker);
    else if(operator_contracts) om_operator_open(checker);
    else if(context_contracts) om_context_open(checker);
    else if(call_contracts) om_call_open(checker); else om_local_open(checker);
#endif
    int sites=argc==3 && !wcscmp(argv[1],L"--sites");
#ifdef OMNIS_BOOTSTRAP_BIND
    observe_locals=argc==3 && !wcscmp(argv[1],L"--local-view");
    sites=sites || observe_locals || call_view || context_view || operator_view;
#endif
#ifdef OMNIS_BOOTSTRAP_FLOW
    int flow_sites=argc==3 && !wcscmp(argv[1],L"--flow-sites");
    sites=sites || flow_sites;
#endif
    if(!sites && (argc!=5 || wcscmp(argv[1],L"--link"))) return 2;
    atexit(cleanup);
    const char *input=utf8(argv[2]);
    tool_document_location(input);
    int packed=0;
    char *source;
#ifdef OMNIS_BOOTSTRAP_BIND
    if(lock_path) {
        ImportLock *lock=read_lock(lock_path);
        read_libraries(lock,library_count,libraries);
        tool_document_location(input);
        source=read_source(input); check_link(lock,source,input);
    } else
#endif
    source=load_checked(input,&packed);
#ifdef OMNIS_BOOTSTRAP_BIND
    if(observe_locals) return print_local_uses(packed);
    if(call_view||context_view||operator_view) {
        const char *selector=argc==4?utf8(argv[3]):NULL;
        if(operator_view) return print_checked_view(packed,selector,source,"operators",print_operator);
        if(context_view) return print_checked_view(packed,selector,source,"contexts",print_context);
        return print_checked_view(packed,selector,source,"calls",print_call);
    }
#endif
#ifdef OMNIS_BOOTSTRAP_FLOW
    if(flow_sites) return print_flow_sites();
#endif
    if(sites) {
        for(int k=0;k<node_count;++k) {
            Node *n=nodes[k];
            if(!n->expr) continue;
            size_t start=n->fields.t[0].start;
            printf("[%d,",n->document_index);
            print_core_string(n->path_text);
            printf(",%d,",n->line);
            const char *unit_source=n->unit?active_lock->libs[n->unit].source:source;
            print_core_string(om_copy(unit_source+start,n->source_end-start));
            if(n->unit) { putchar(','); print_core_string(n->filename); }
            puts("]");
        }
        return fflush(stdout)==EOF;
    }
    unsigned long source_steps=steps;
    steps=0;
    const char *cursor=read_limited(utf8(argv[3]),ONS_LIMIT);
    Json *all=read_json(&cursor,1);
    require_plan(!*cursor && all->kind=='[');
#ifdef OMNIS_BOOTSTRAP_FLOW
    require_plan(all->count==3 && all->child->kind=='[');
    read_flow_programs(all->child->next,all->child->next->next);
    all=all->child;
#endif
    for(Json *entry=all->child;entry;entry=entry->next) {
        require_plan(entry->kind=='[' && entry->count==2 && entry->child->kind=='i');
        int index=atoi(entry->child->start);
        require_plan(index>=0 && index<node_count && !OM_PLAN_AT(programs,index));
        OM_PLAN_AT(programs,index)=entry->child->next;
    }
    steps=source_steps;
    Buffer image;
#ifdef OMNIS_BOOTSTRAP_BIND
    Net *net=NULL;
    image=build_output(input,utf8(argv[4]),circuit,rv64,target_entry,&net);
#else
    image=encode_obc(input);
#endif
    publish_bytes(utf8(argv[4]),image.data,(DWORD)image.length,0,0);
#ifdef OMNIS_BOOTSTRAP_BIND
    printf("{\"lookups\":%u,\"writes\":%u,\"layouts\":%u,\"typeChecks\":%u",
           local_queries,local_writes,local_layouts,local_types);
    if(call_contracts) printf(",\"scopedCandidates\":%u,\"accessChecks\":%u,\"memberPositions\":%u",
                              call_candidates,call_accesses,call_positions);
    if(context_contracts) printf(",\"contextSearches\":%u,\"contextSources\":%u,\"elementJoins\":%u",
                                 context_searches,context_sources,element_joins);
    if(operator_contracts) printf(",\"operatorChecks\":%u,\"operatorWidthChecks\":%u",operator_checks,operator_width_checks);
    if(width_contracts) printf(",\"bitChecks\":%u,\"conversionChecks\":%u,\"literalChecks\":%u",bit_checks,conversion_checks,literal_checks);
    if(net) printf(",\"circuit\":{\"gates\":%d,\"depth\":%d}",net->live,net->depth);
    if(rv64) printf(",\"rv64\":{\"profile\":\"OM-RV1\",\"bytes\":%zu}",image.length);
    puts("}");
#endif
    return 0;
}
