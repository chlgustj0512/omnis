/* Both front ends attach the source file, statement path and stable ID at
   declaration time. Reading a location does not parse statement fields. */
typedef enum { LOOP_EACH, LOOP_TIMES, LOOP_WHILE, LOOP_FOREVER } LoopMode;
static const char *const loop_modes[]={"each","times","while","forever"};
typedef struct CaseTree CaseTree;
struct CaseTree { Node *branch; CaseTree *side[2]; };
typedef struct Pattern Pattern;
struct Pattern { Variant tag; Pattern *inner; };
typedef struct SourceField SourceField;
struct SourceField { const char *key; size_t start,end; SourceField *next; };
static int track_edit_fields;
enum { S_MODULE, S_PACKAGE, S_PUBLIC };
static const char *const visibility_names[]={"module","package","public"};
static Node *reading_owner;
static int same_module(const char *a,const char *b) { return a==b || (a&&b&&equal(a,b)); }
struct Node {
#ifdef OMNIS_BOOTSTRAP_NATIVE
    OmScan *scan;
    Type *type_steps;
    InlineType *annotations;
#endif
    size_t source_start,source_end;
    int document_index;
    unsigned module_construct:1;
#ifdef OM_GROW_DOCUMENT
    unsigned site_reported:1,field_steps:20;
#endif
    Parser fields;
    SourceField *source_fields;
    Type record_type;
#ifndef OM_WIDE_LOCALS
    int flow_slot;
#endif
    int field_offset;
    int path[OM_PATH_DEPTH],depth,line; const char *path_text; Kind kind;
    const char *name,*target; Type declared; Expr *expr; int slot;
    const char *module,*alias;
    int visibility,unit;
    Node *parent,*child,*next;
    const char *id;
    const char *filename;
    size_t kind_end;
    size_t tag_start,tag_end;
    Reference name_site,target_site;
    Pattern *pattern; CaseTree *cases; Type binding_type; LoopMode mode;
    int has_break,has_continue,first_iteration;
};
static SourceLocation node_site(const Node *n,int line) {
    return (SourceLocation){n->filename,n->path_text,n->id,line};
}
static void location(const Node *n) { task_run->site=node_site(n,n->line); }

/* The bootstrap stores a bounded set of functions and tracks result slots
   in each declaration. Both readers agree on parameter order and identity. */
typedef struct Function {
    Node *node;
    const char *name;
    int params,slots;
#ifndef OM_GROW_DOCUMENT
    int flow_slots;
#endif
    Node *inputs[MAX_PARAMS];
    Type result;
} Function;
#ifdef OM_GROW_DOCUMENT
static Function *functions;
#else
static Function functions[MAX_NODES];
#endif
static int function_count;
static inline Function *run_decls(void) {
    const VerifiedProgram *p=run_program();
    return p?p->decls:functions;
}
static inline int run_function_count(void) {
    const VerifiedProgram *p=run_program();
    return p?p->functions:function_count;
}
