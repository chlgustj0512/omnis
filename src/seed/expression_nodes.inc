typedef enum { EX_VALUE,EX_REF,EX_UNARY,EX_BINARY,EX_CALL,EX_VARIANT,EX_PROPAGATE,EX_STRUCTURE_EQUAL,
               EX_LIST,EX_AT,EX_LENGTH,EX_APPEND,EX_RECORD,EX_FIELD,EX_COPY,EX_FIXED,EX_START,EX_WAIT,EX_CANCEL,EX_CANCELLED,EX_SCOPE,EX_ISSUES,EX_REASON,EX_ISSUE_ID,EX_CHILD_FAILED,EX_CLEANUP,EX_IS_CLEANUP,EX_FILE_OPEN,EX_FILE_BYTE,EX_FILE_CODE,EX_FILE_OS_CODE,EX_FILE_RECEIVE,EX_FILE_MOVE,EX_FILE_CHUNK,EX_CHUNK_LENGTH,EX_CHUNK_AT,EX_CHANNEL,EX_REPLACE,EX_ARRAY_OP,EX_TEXT_LENGTH,EX_TEXT_AT,EX_TEXT_JOIN,EX_TEXT_DECODE,EX_TEXT_REPLACE,EX_TEXT_NUMBER,EX_TEXT_FIND,EX_TEXT_TAKE } ExprKind;
typedef enum { CH_OPEN,CH_DIRECT,CH_SENDER,CH_ARM,CH_SEND,CH_RECEIVE,CH_CLOSE,CH_RECOVER,CH_CODE,CH_COUNT } ChannelOp;
typedef enum { ARR_GET,ARR_AT,ARR_LENGTH,ARR_FROM,ARR_TO,ARR_COUNT } ArrayOp;
static const char *const array_words[ARR_COUNT]={"get","at","length","from_list","to_list"};
static const char *const channel_ops[]={"open","direct","sender","arm","send","receive","close","recover","error_code"};
static int channel_op(const char *name) {
    for(int i=0;i<CH_COUNT;i++) if(equal(name,channel_ops[i])) return i;
    return -1;
}
static int starts_channel(Parser p) {
    if(peek(&p)->kind!=T_NAME||!equal(read_word(&p,1),"channel")||!take(&p,".")||peek(&p)->kind!=T_NAME) return 0;
    int start=p.pos, op=channel_op(read_word(&p,1));
    if(op<0) return 0;
    if(op<=CH_DIRECT) return punctuation(peek(&p),"<");
    return punctuation(peek(&p),"(")||(p.pos>start+1&&punctuation(&p.t[start+1],"("));
}
static const char *const task_names[]={
    [EX_START]="start",[EX_WAIT]="wait",[EX_CANCEL]="cancel",[EX_CANCELLED]="cancelled",
    [EX_SCOPE]="scope",[EX_ISSUES]="issues",[EX_REASON]="reason",[EX_ISSUE_ID]="issue_id",
    [EX_CHILD_FAILED]="child_failed",[EX_CLEANUP]="cleanup",[EX_IS_CLEANUP]="is_cleanup"
};
static const char *const file_operations[]={"open_read","byte_at","error_code","os_code","receive_here","move_read","read_chunk","chunk_length","chunk_at"};
static int file_two_operands(ExprKind op) {
    return op==EX_FILE_BYTE||op==EX_FILE_MOVE||op==EX_FILE_CHUNK||op==EX_CHUNK_AT;
}
static ExprKind file_kind(const char *name) {
    for(int k=EX_FILE_OPEN;k<=EX_CHUNK_AT;++k)
        if(equal(name,file_operations[k-EX_FILE_OPEN])) return (ExprKind)k;
    return EX_VALUE;
}
static ExprKind task_kind(const char *name) {
    for(int k=EX_START;k<=EX_IS_CLEANUP;++k) if(equal(name,task_names[k])) return (ExprKind)k;
    return EX_VALUE;
}
typedef struct Expr Expr;
typedef struct { Expr *value; const char *name; Reference site; int slot; } Argument;
struct Expr {
    ExprKind kind; Type type; int line,grouped; const char *name;
    const char *number_literal,*qualifier;
    Token *literal_head;
    Variant tag; Type annotation; int keyword_candidate,no_parentheses;
    Value value; Expr *left,*right; int slot,fn,argc;
    Expr *elements,*next_element; unsigned length;
    Argument *arguments; int capacity;
    Reference ref;
#ifdef OMNIS_BOOTSTRAP_BIND
    const char *context_basis;
    Type context_expected;
#endif
};
static Expr *expression(Parser *p,int min,int depth);
#ifdef OMNIS_BOOTSTRAP_NATIVE
typedef struct { Type *steps; Type type; } InlineType;
typedef struct InlineTypes { const OmScan *scan; InlineType *items; int used; } InlineTypes;
static Type read_expression_type(Parser *p);
#elif defined(OMNIS_TYPE_ORACLE)
static Type read_expression_type(Parser *p);
#else
static Type read_expression_type(Parser *p) { return read_type(p,0); }
#endif
static Expr *new_expr(ExprKind kind,int line) { Expr *e=om_alloc(sizeof(*e)); e->kind=kind; e->line=line; return e; }
