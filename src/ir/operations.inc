/* Shared stack instructions. An internal-only operation never has an
   OBC1 number. Expanding the same rows keeps opcode names aligned. */
typedef enum {
#define OM_CODE(op, id, name, feature, fields) op,
#define OM_LOCAL(op, name) op,
#include "instructions.inc"
#undef OM_LOCAL
#undef OM_CODE
} CoreOp;

/* Runtime requirements are properties, never comparisons of instruction
   numbers. The raw order of CoreOp can change without changing a file. */
enum CoreFeature {
    IRF_BASE, IRF_TASK, IRF_SCOPE, IRF_CLEANUP, IRF_FILE, IRF_HANDOFF, IRF_CHANNEL, IRF_CHUNK
};
static const unsigned char core_features[]={
#define OM_CODE(op, id, name, feature, fields) [op]=feature,
#define OM_LOCAL(op, name) [op]=IRF_BASE,
#include "instructions.inc"
#undef OM_LOCAL
#undef OM_CODE
};
/* OBC feature levels describe the encoding. Inspecting a supplied error
   or byte chunk does not open a file or transfer a reader. */
enum { IMAGE_DATA=0, IMAGE_TASKS=1, IMAGE_NEEDS_GRANT=2, IMAGE_SUPPLIED=4, IMAGE_UNSUPPORTED=8 };
static inline unsigned core_effect(CoreOp op) {
    switch(core_features[op]) {
        case IRF_BASE: return IMAGE_DATA;
        case IRF_TASK: case IRF_SCOPE: case IRF_CLEANUP: case IRF_CHANNEL: return IMAGE_TASKS;
        case IRF_FILE: case IRF_CHUNK:
            if(op==IR_FILE_CODE||op==IR_FILE_OS_CODE||op==IR_CHUNK_LENGTH||op==IR_CHUNK_AT)
                return IMAGE_DATA;
            return IMAGE_NEEDS_GRANT;
        case IRF_HANDOFF: return IMAGE_NEEDS_GRANT;
        default: return IMAGE_UNSUPPORTED;
    }
}
/* Higher levels for handoff, channels and chunks are identified by the
   declared types. Here we need only the scope implied by an instruction. */
static int core_scope_level(CoreOp op) {
    switch(core_features[op]) {
        case IRF_BASE: case IRF_TASK: return 0;
        case IRF_SCOPE: return 1;
        case IRF_CLEANUP: return 2;
        default: return 3;
    }
}

static const char *const core_names[]={
#define OM_CODE(op, id, name, feature, fields) [op]=name,
#define OM_LOCAL(op, name) [op]=name,
#include "instructions.inc"
#undef OM_LOCAL
#undef OM_CODE
};

typedef struct {
    CoreOp op; Type type; int a,b,c,line; Node *source;
    const char *primitive; const Value *literal; int *arg_slots;
} CoreInst;

/* The compiler fills the document tables. Execution only needs to look up
   a verified instruction body or record layout, never to lower a source. */
typedef struct CoreFunction CoreFunction;
typedef struct CoreRecord { int count; Type *fields; } CoreRecord;
static CoreFunction *core_functions;
static CoreRecord *core_records;
static inline CoreFunction *run_code(void) {
    const VerifiedProgram *p=run_program();
    return p?p->code:core_functions;
}
static inline const CoreRecord *run_records(void) {
    const VerifiedProgram *p=run_program();
    return p?p->records:core_records;
}

/* The physical line of an operation can differ from the first line
   of its statement. Its ID and path still refer to that statement. */
static inline SourceLocation instruction_site(const CoreInst *i) {
    return node_site(i->source,i->line);
}
static void instruction_location(const CoreInst *i) {
    task_run->site=instruction_site(i);
}

/* Values supplied by a file operation's caller. In particular the
   optional maximum is an integer on the stack, not a new wire field. */
static int file_input_count(CoreOp op) {
    switch(op) {
        case IR_FILE_RECEIVE: return 0;
        case IR_FILE_OPEN: case IR_FILE_CODE: case IR_FILE_OS_CODE:
        case IR_CHUNK_LENGTH: return 1;
        case IR_FILE_BYTE: case IR_FILE_CHUNK: case IR_CHUNK_AT:
        case IR_FILE_MOVE: return 2;
        case IR_FILE_CHUNK_MAX: return 3;
        default: om_fail("E_INTERNAL","파일 명령의 입력 개수를 확인하세요.");
    }
}
static int core_calls_function(CoreOp op) {
    return op==IR_CALL||op==IR_START||op==IR_SCOPE||op==IR_CLEANUP;
}
static inline int channel_instruction_types_in(const VerifiedProgram *p,int checked_endpoints,int op,Type a,Type output) {
    const TypeInfo *info=program_types(p);
    int count=program_type_count(p);
    if(op<0||op>=CH_COUNT||a<=0||a>=count||output<=0||output>=count) return 0;
    Family family=info[a].family;
    if(op==CH_CODE) return family==F_CHANNEL_ERROR&&output==TY_TEXT;
    if(op==CH_SENDER) return family==F_CHANNEL_RX&&info[output].family==F_CHANNEL_TX&&info[output].first==info[a].first;
    if(info[output].family!=F_RESULT||info[info[output].second].family!=F_CHANNEL_ERROR) return 0;
    Type value=info[output].first;
    /* Loading verifies every endpoint's item layout. Replaying that proof
       must not rebuild layout caches in a different, mutable document. */
    if(op<=CH_DIRECT) return (checked_endpoints||channel_element(a))&&info[value].family==F_CHANNEL_RX&&info[value].first==a;
    if(op==CH_CLOSE) return channel_end(family)&&value==TY_BOOLEAN;
    return family==(op==CH_SEND?F_CHANNEL_TX:F_CHANNEL_RX)&&value==(op==CH_RECEIVE||op==CH_RECOVER?info[a].first:TY_BOOLEAN);
}
static inline int channel_instruction_types(int op,Type a,Type output) {
    return channel_instruction_types_in(NULL,0,op,a,output);
}
static inline int file_handoff_types_in(const TypeInfo *info,CoreOp op,Type reader,Type receiver,Type output) {
    if(info[output].family!=F_RESULT||info[info[output].second].family!=F_FILE_ERROR) return 0;
    Family value=info[info[output].first].family;
    if(op==IR_FILE_RECEIVE) return value==F_FILE_RECEIVER;
    return op==IR_FILE_MOVE&&value==F_FILE_READER&&info[reader].family==F_FILE_READER&&info[receiver].family==F_FILE_RECEIVER;
}
static inline int file_handoff_types(CoreOp op,Type reader,Type receiver,Type output) {
    return file_handoff_types_in(types,op,reader,receiver,output);
}
static inline int file_instruction_types_in(const VerifiedProgram *p,CoreOp op,Type input,Type output) {
    const TypeInfo *info=program_types(p);
    int count=program_type_count(p);
    if(input<=0||input>=count||output<=0||output>=count) return 0;
    if(op==IR_CHUNK_LENGTH) return info[input].family==F_FILE_CHUNK&&output==TY_INTEGER;
    if(op==IR_CHUNK_AT) return info[input].family==F_FILE_CHUNK&&info[output].family==F_OPTION&&info[output].first==TY_INTEGER;
    if(op==IR_FILE_CODE||op==IR_FILE_OS_CODE)
        return info[input].family==F_FILE_ERROR&&(op==IR_FILE_CODE?output==TY_TEXT:
               info[output].family==F_OPTION&&info[output].first==TY_INTEGER);
    Type value=info[output].first,error=info[output].second;
    if(info[output].family!=F_RESULT||info[error].family!=F_FILE_ERROR) return 0;
    if(op==IR_FILE_OPEN)
        return info[input].family==F_FILE_SOURCE&&info[value].family==F_FILE_READER&&file_close_wait_type_in(p,error);
    if(info[input].family!=F_FILE_READER||info[value].family!=F_OPTION) return 0;
    return (op==IR_FILE_BYTE&&info[value].first==TY_INTEGER)||((op==IR_FILE_CHUNK||op==IR_FILE_CHUNK_MAX)&&info[info[value].first].family==F_FILE_CHUNK);
}
static inline int file_instruction_types(CoreOp op,Type input,Type output) {
    return file_instruction_types_in(NULL,op,input,output);
}
static inline int array_instruction_types_in(const TypeInfo *info,Type input,int op,int offset,Type output) {
    if(op==ARR_FROM) {
        Type a=info[output].first;
        return info[input].family==F_LIST&&info[output].family==F_OPTION&&info[a].family==F_ARRAY&&info[a].first==info[input].first;
    }
    if(op==ARR_TO) {
        Type item=to_list_element_in(info,input);
        return item&&info[output].family==F_LIST&&info[output].first==item;
    }
    if(info[input].family!=F_ARRAY) return 0;
    Type item=info[input].first;
    if(op==ARR_GET) return (unsigned)offset<info[input].array_length&&output==item;
    if(op==ARR_AT) return info[output].family==F_OPTION&&info[output].first==item;
    return op==ARR_LENGTH&&output==TY_INTEGER;
}
static inline int array_instruction_types(Type input,int op,int offset,Type output) {
    return array_instruction_types_in(types,input,op,offset,output);
}
