/* Shared by the command line and its private generator. Only the latter
   defines OMNIS_GENERATOR_EXPORT. Keep their state in separate units. */
#include "front/host.inc"
#include "front/words.inc"
#include "front/values.inc"
#include "front/expressions.inc"
#include "front/statements.inc"
#include "front/check_expression.inc"
#include "front/check_body.inc"
#define OMNIS_FOLD_BUDGET
#include "front/fold_usage.inc"
#include "front/evaluate.inc"
#include "document_edit.inc"
#include "../seed/ons_json.inc"
#include "package.inc"
#include "structure_tools.inc"
#include "value_flow.inc"
#include "tree_edit.inc"
#include "core_ir.inc"
#include "core_execute.inc"
#include "core_dump.inc"
#ifdef OMNIS_GENERATOR_EXPORT
#include "imports.inc"
#else
#include "readback_imports.inc"
#include "front/upgrade_contracts.inc"
#include "front/type_origins.inc"
#endif
#include "upgrade_review.inc"
#include "bytecode.inc"
#include "front/entry.inc"
#ifdef OMNIS_TASK_REVIEW
#include "front/task_review.inc"
#endif
#include "ticket_flow.inc"
#include "fold_file.inc"
#undef OMNIS_FOLD_BUDGET
/* The standalone shell forwards row jobs to the image runtime. Do not
   compile a second and third CSV adapter into the shell and checker. */
#if !defined(OMNIS_BOOTSTRAP_NATIVE) && !defined(OMNIS_LOCAL_VM_EXPORT)
#define OMNIS_ROWS_DRIVER
#ifdef OMNIS_ROW_REVIEW
#include "front/row_review.inc"
#endif
#include "fold_rows.inc"
#include "fold_files.inc"
#endif
#ifdef OMNIS_GENERATOR_EXPORT
#include "seed/rv64.inc"
#include "seed/rv_board.inc"
#else
#include "rv64.inc"
#include "rv_board.inc"
#endif
#include "seed/circuit.inc"
#include "clock.inc"
static int run_revisions(int argc,char **argv,int reuse) {
    if(reuse && argc>4) {
        revision_cache=om_alloc(sizeof(*revision_cache)); atexit(release_core_memos);
    }
    Allocation *base=allocations; size_t base_bytes=allocated;
    for(int arg=3;arg<argc;++arg) {
        reset_document(); tool_document_location(argv[arg]); steps=0;
        core_machines=NULL;
        int packed=0; const char *source=load_checked(argv[arg],&packed);
        int entry=find_entry(argv[2]);
        if(revision_cache) start_core_revision(revision_cache,source,arg+1<argc);
        compile_core(entry);
        steps=0; /* Compilation and cache hits do not change the run budget. */
        Value result=execute_entry(entry,1);
        Buffer value={0},row={0}; render_value(&value,result,0);
        append(&row,"{\"file\":"); json_string(&row,argv[arg]);
        append(&row,",\"value\":"); json_string(&row,value.data);
        int hits=revision_cache?revision_cache->hits:0;
        printf("%s,\"lowered\":%d,\"reused\":%d}\n",row.data,core_function_count-hits,hits);
        if(revision_cache) for(int j=0;j<revision_cache->count;++j) {
            CoreMemo *memo=revision_cache->items[j];
            if(memo) memo->in_use=0;
        }
        release_since(base,base_bytes);
    }
    return 0;
}
static Node *locate_instruction(const char *selector,const char *pc) {
    unsigned long position=strtoul(pc,NULL,10);
    if(!*pc||strspn(pc,"0123456789")!=strlen(pc)||position>INT_MAX)
        om_fail("E_VIEW","명령 위치에는 0부터 세는 정수를 지정하세요.");
    Node *n=read_site_statement(selector),*owner=n;
    while(owner->parent) owner=owner->parent;
    int f=0; while(f<function_count&&functions[f].node!=owner) ++f;
    if(f==function_count) om_fail("E_VIEW","함수 안에서 읽은 문장을 선택하세요.");
    read_location.statement=n; read_location.pc=(int)position;
    compile_core(f);
    return n;
}
#include "front/call_sites.inc"
#include "front/commands.inc"
