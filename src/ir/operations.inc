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
static int channel_instruction_types(int op,Type a,Type output) {
    if(op<0||op>=CH_COUNT||a<=0||a>=type_count||output<=0||output>=type_count) return 0;
    Family family=types[a].family;
    if(op==CH_CODE) return family==F_CHANNEL_ERROR&&output==TY_TEXT;
    if(op==CH_SENDER) return family==F_CHANNEL_RX&&types[output].family==F_CHANNEL_TX&&types[output].first==types[a].first;
    if(types[output].family!=F_RESULT||types[types[output].second].family!=F_CHANNEL_ERROR) return 0;
    Type value=types[output].first;
    if(op<=CH_DIRECT) return channel_element(a)&&types[value].family==F_CHANNEL_RX&&types[value].first==a;
    if(op==CH_CLOSE) return channel_end(family)&&value==TY_BOOLEAN;
    return family==(op==CH_SEND?F_CHANNEL_TX:F_CHANNEL_RX)&&value==(op==CH_RECEIVE||op==CH_RECOVER?types[a].first:TY_BOOLEAN);
}
static int file_handoff_types(CoreOp op,Type reader,Type receiver,Type output) {
    if(types[output].family!=F_RESULT||types[types[output].second].family!=F_FILE_ERROR) return 0;
    Family value=types[types[output].first].family;
    if(op==IR_FILE_RECEIVE) return value==F_FILE_RECEIVER;
    return op==IR_FILE_MOVE&&value==F_FILE_READER&&types[reader].family==F_FILE_READER&&types[receiver].family==F_FILE_RECEIVER;
}
static int file_instruction_types(CoreOp op,Type input,Type output) {
    if(input<=0||input>=type_count||output<=0||output>=type_count) return 0;
    if(op==IR_CHUNK_LENGTH) return types[input].family==F_FILE_CHUNK&&output==TY_INTEGER;
    if(op==IR_CHUNK_AT) return types[input].family==F_FILE_CHUNK&&types[output].family==F_OPTION&&types[output].first==TY_INTEGER;
    if(op==IR_FILE_CODE||op==IR_FILE_OS_CODE)
        return types[input].family==F_FILE_ERROR&&(op==IR_FILE_CODE?output==TY_TEXT:
               types[output].family==F_OPTION&&types[output].first==TY_INTEGER);
    Type value=types[output].first,error=types[output].second;
    if(types[output].family!=F_RESULT||types[error].family!=F_FILE_ERROR) return 0;
    if(op==IR_FILE_OPEN)
        return types[input].family==F_FILE_SOURCE&&types[value].family==F_FILE_READER&&file_close_wait_type(error);
    if(types[input].family!=F_FILE_READER||types[value].family!=F_OPTION) return 0;
    return (op==IR_FILE_BYTE&&types[value].first==TY_INTEGER)||((op==IR_FILE_CHUNK||op==IR_FILE_CHUNK_MAX)&&types[types[value].first].family==F_FILE_CHUNK);
}
static int array_instruction_types(Type input,int op,int offset,Type output) {
    if(op==ARR_FROM) {
        Type a=types[output].first;
        return types[input].family==F_LIST&&types[output].family==F_OPTION&&types[a].family==F_ARRAY&&types[a].first==types[input].first;
    }
    if(op==ARR_TO) {
        Type item=to_list_element(input);
        return item&&types[output].family==F_LIST&&types[output].first==item;
    }
    if(types[input].family!=F_ARRAY) return 0;
    Type item=types[input].first;
    if(op==ARR_GET) return (unsigned)offset<types[input].array_length&&output==item;
    if(op==ARR_AT) return types[output].family==F_OPTION&&types[output].first==item;
    return op==ARR_LENGTH&&output==TY_INTEGER;
}
