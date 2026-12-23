#ifndef OMNIS_LOCAL_VM_H
#define OMNIS_LOCAL_VM_H
#include <stdint.h>
/* Aggregate source positions across linked inputs. Not a type or function limit.
   Kept in sync with the source reader and both OBC header readers. */
#define OM_ORIGIN_LIMIT 1048576
/* Only C strings and bounded scalars cross the isolated compiler VM. Source
   type handles never enter its type table. Both binaries use the same ABI. */
typedef struct { int slot,flow,next_slot,next_flow; } OmLocalLayout;
enum { OM_LOCAL_MISSING=-1, OM_LOCAL_IMMUTABLE=-2 };
enum { OM_LAYOUT_OK, OM_LAYOUT_LOCALS, OM_LAYOUT_FLOW };
#ifdef OMNIS_PORTABLE
#define OM_LOCAL_API
enum { OM_WIRE_UINT, OM_WIRE_OP, OM_WIRE_BITS, OM_WIRE_BATCH=256 };
typedef struct { int form; uint64_t value; int width,same; } OmWireCell;
/* One-based declaration indices. Zero is reserved for omitted entries. */
typedef struct { int unit,imported,exposed; } OmEntry;
typedef struct { int original,owner; } OmSite;
typedef struct {
    const char *shape;
    int family,first,second,origin,scoped,visibility;
    const int *locals;
    int slots,iterators,commands;
} OmDecl;
enum { OM_DECL_GROUP=64, OM_DECL_PREFIX=12 };
typedef struct { int count,capacity,*words; } OmFields;
/* One descriptor per wire opcode. These tags name local operands only. */
enum OmOperand { OM_A,OM_B,OM_C,OM_CALLEE,OM_ARGS,OM_LITERAL,OM_PRIMITIVE,OM_ITERATOR,OM_OFFSET };
enum { OM_EDGE_BATCH=64, OM_OPERANDS=3 };
typedef struct { int opcode,count; enum OmOperand operands[OM_OPERANDS]; } OmOperation;
typedef struct { int target,queued; } OmEdge;
/* No live checker strings cross the boundary. Codes are the rows in
   the compiler's checked operator plan. Tags select a typed source field. */
enum OmValueForm { OM_INTEGER,OM_RATIONAL,OM_BOOLEAN,OM_TEXT,OM_LOGIC,OM_BITS };
enum { OM_VALUE_PLANS=5+64 };
typedef struct { int code,arity; } OmPrimitive;
typedef struct { enum OmValueForm form; int limit; } OmValuePlan;
typedef struct { int used,version,machine,tasks,scope,replaceable,arrays,text; } OmWireProfile;
typedef struct { int is_type,width; const char *name,*detail; } OmBodyFact;
enum { OM_FACT_LIMIT=1024 };
enum { OM_REQ_FIXED, OM_REQ_BITS, OM_REQ_TASKS, OM_REQ_SCOPE, OM_REQ_REPLACE,
       OM_REQ_ARRAY, OM_REQ_READ, OM_REQ_BUILD, OM_REQ_TOTAL };
typedef struct { int scope,at[OM_REQ_TOTAL]; } OmBodyReasons;
enum { OM_TYPE_WINDOW=128, OM_TYPE_LOOKAHEAD=2, OM_TYPE_END=12 };
typedef struct { int offset,size,number,step; } OmTypeCell;
typedef struct {
    int version,machine,tasks,level,arrays,origins;
    int phase,total,index,family,first,left,declarations;
    int headers,type_limit,params;
    int used,count;
    OmTypeCell cells[OM_TYPE_WINDOW];
} OmTypeTable;
enum { OM_ITEM_LIMIT=128 };
typedef struct { unsigned site,want,size,hits,chosen; int same; } OmItemFact;
const char *om_item_plan(const OmItemFact *rows,int count,unsigned *positions,int *failed);
enum { OM_FIND_LIMIT=128 };
typedef struct { int pc,result,first,second; const char *token; } OmFindRow;
int om_find_rows(const OmFindRow *q,const OmFindRow *rows,int n,int *pc);
int om_types_ready(void);
int om_headers_ready(void);
int om_type_chunk(OmTypeTable *t,const unsigned char *bytes,int n);
int om_body_ready(void);
int om_body_requirements(const OmBodyFact *facts,int count,OmBodyReasons *out);
int om_profile_ready(void);
void om_profile_open(void);
int om_profile_read(const unsigned char *bytes,int count,OmWireProfile *out);
int om_operands_ready(void);
void om_operand_plans(const char *const *names,int count,OmPrimitive *ops,OmValuePlan *values);
int om_instructions_ready(void);
void om_instructions(const char *const *names,int count,OmOperation *out);
int om_next_calls(int size,const OmEdge *edges,int count,int *selected);
int om_layout_ready(void);
int om_layout_starts(const OmEntry *entries,int count,int *order);
void om_layout_indices(const int *used,int functions,const OmSite *sites,int count,int *calls,int *origins);
void om_layout_declare(int version,const OmDecl *rows,int count,OmFields *out);
int om_wire_ready(void);
int om_wire_header(int version,int machine,int tasks,int scope,int replaceable,int arrays,int text,
                   unsigned char *bytes,int capacity);
int om_wire_write(const OmWireCell *cells,int count,unsigned char *bytes,int capacity);
#elif defined(OMNIS_LOCAL_VM_EXPORT)
#define OM_LOCAL_API __declspec(dllexport)
#else
#define OM_LOCAL_API __declspec(dllimport)
#endif
OM_LOCAL_API void om_local_open(const char *image);
OM_LOCAL_API void om_call_open(const char *image);
OM_LOCAL_API void om_context_open(const char *image);
OM_LOCAL_API void om_operator_open(const char *image);
OM_LOCAL_API void om_width_open(const char *image);
/* A negative parent denotes a root. Byte zero is a valid parent. */
enum { OM_ROW_DEPTH=16 };
typedef struct {
    int begin,number_at,end,line,parent_at,depth,path[OM_ROW_DEPTH];
} OmSourceRow;
typedef struct { char code[32]; int line,offset; } OmSourceError;
OM_LOCAL_API int om_source_open(const char *image,int allow_legacy);
#ifdef OMNIS_SOURCE_COMPILER
OM_LOCAL_API void om_open_raw_source(void);
#endif
/* Word and identity keys are scoped to one function. Zero means absent. */
typedef struct {
    int node,word,identity,depth;
    const int *path;
    const char *kind;
} OmLocalName;
OM_LOCAL_API int om_names_available(void);
typedef struct {
    const char *word,*identity,*module,*alias;
    int unit;
} OmRootName;
OM_LOCAL_API int om_roots_available(void);
OM_LOCAL_API int om_members_available(void);
enum { OM_FILL_ALLOW, OM_FILL_LABEL, OM_FILL_DUPLICATE };
OM_LOCAL_API int om_fills_available(void);
OM_LOCAL_API int om_arity_ok(int expected,int supplied);
OM_LOCAL_API int om_fill_decision(int input,int named,int used);
OM_LOCAL_API int om_required_fields(int copying,const unsigned char *optional,int count,int *slots);
enum { OM_PATH_NEXT, OM_PATH_STOP, OM_PATH_UNREACHABLE, OM_PATH_INVALID };
OM_LOCAL_API int om_paths_available(void);
OM_LOCAL_API int om_path_arms(int three,const char *const *names,int count);
OM_LOCAL_API int om_path_loop(const char *mode,const char *evidence,int stops,int leaves,int skips);
OM_LOCAL_API int om_path_statement(int ended,const char *action,int open);
enum { OM_CASE_FIRST, OM_CASE_SECOND, OM_CASE_EARLIER, OM_CASE_WRONG_TYPE, OM_CASE_BIND, OM_CASE_OVERLAP };
OM_LOCAL_API int om_cases_available(void);
OM_LOCAL_API int om_results_available(void);
OM_LOCAL_API int om_collections_available(void);
OM_LOCAL_API int om_split_available(void);
OM_LOCAL_API int om_stages_available(void);
OM_LOCAL_API int om_truth_row(int left,int right,unsigned char out[5]);
OM_LOCAL_API int om_truth_read(unsigned mask);
OM_LOCAL_API int om_ticket_class(unsigned mask);
OM_LOCAL_API int om_repeat_shifts(const int *links,const int64_t *shifts,int width,int rounds,int64_t *out);
OM_LOCAL_API int om_repeat_links(const int *links,int width,int rounds,int limit,int *out);
OM_LOCAL_API int om_exit_cause(const char *outcome,const char *origin);
OM_LOCAL_API int om_wait_action(int ready,int seen,int owes,int member);
OM_LOCAL_API int om_effect_context(const char *outer,const char *action);
OM_LOCAL_API int om_stage_decision(const char *mode,int waiting,int pending,int stored);
OM_LOCAL_API int om_field_link(const char *outer,const char *link,int selected);
OM_LOCAL_API void om_split_results(const char *mode,uint64_t pending,unsigned start,unsigned width,uint64_t out[3]);
OM_LOCAL_API int om_collection_extent(const char *operation,unsigned size,int fixed,unsigned number);
OM_LOCAL_API int om_replace_plan(unsigned size,int fixed,unsigned position);
OM_LOCAL_API int om_kept_result(int extent,int pending,int stored);
OM_LOCAL_API uint64_t om_result_change(uint64_t pending,uint64_t slots,int retain);
OM_LOCAL_API int om_result_leave(const char *action,int tails,int outer,int own,int staged,uint64_t pending,uint64_t leaving);
OM_LOCAL_API int om_case_step(const char *family,const char *arm,int covered,int divided);
OM_LOCAL_API int om_case_gap(const unsigned char *cells,int count,unsigned char *gap);
enum OmArgumentCheck { OM_ARG_ALLOWED,OM_ARG_DUPLICATE,OM_ARG_EXPRESSION,OM_ARG_TYPE,OM_ARG_STALE,OM_ARG_SAME };
OM_LOCAL_API int om_argument_position(int count,const char *side,int ordinal);
OM_LOCAL_API enum OmArgumentCheck om_argument_check(const char *kind,const char *expected,int matches,int same,int repeated);
OM_LOCAL_API int om_pick_member(const char *const *words,const char *const *ids,int count,
                                const char *word,const char *id,int is_input);
OM_LOCAL_API int om_pick_root(const OmRootName *query,int local_only,const OmRootName *rows,int count);
OM_LOCAL_API int om_resolve_name(const OmLocalName *uses,const OmLocalName *candidates,int count);
OM_LOCAL_API int om_source_rows(const char *text,int bytes,int header_bytes,
                                OmSourceRow *rows,int limit,OmSourceError *error);
/* Zero-based offsets/vertices. Only the origin has no predecessor (-1). */
typedef struct { int item,previous,distance; } OmImpactStep;
OM_LOCAL_API int om_impact_steps(int count,const int *offsets,const int *edges,int origin,OmImpactStep *out);
enum OmConversion { OM_CONVERT_INVALID, OM_CONVERT_LITERAL, OM_CONVERT_CHECKED, OM_CONVERT_TARGET };
enum OmBitCheck { OM_BIT_OK, OM_BIT_MISSING_WIDTH, OM_BIT_CONCAT_WIDTH, OM_BIT_INVALID };
OM_LOCAL_API enum OmConversion om_fixed_conversion(const char *op,const char *family);
OM_LOCAL_API int om_literal_fits(const char *family,int width,int sign,uint64_t magnitude,int beyond_word);
OM_LOCAL_API enum OmBitCheck om_bit_check(const char *op,const char *a,int aw,const char *b,int bw,
                                          const char *dst,int dw,int *width,int *checked);
enum OmOperatorType { OM_OP_LEFT, OM_OP_CHECKED_LEFT, OM_OP_INTEGER, OM_OP_RATIONAL, OM_OP_BOOLEAN, OM_OP_LOGIC,
                      OM_OP_BAD_SIGN, OM_OP_FIXED_MISMATCH, OM_OP_FIXED_OPERATION, OM_OP_OBSERVATION_PAIR,
                      OM_OP_COMPARISON, OM_OP_ARITHMETIC, OM_OP_LEFT_LOGIC, OM_OP_RIGHT_LOGIC,
                      OM_OP_LEFT_INTEGER, OM_OP_RIGHT_INTEGER };
OM_LOCAL_API int om_operator_width(const char *source,const char *target);
OM_LOCAL_API enum OmOperatorType om_operator_type(const char *op,const char *left,const char *right,
                                                  int same,int unknown,int natural_literal);
#include "../../seed/context_rules.h"
OM_LOCAL_API enum OmContextSearch om_context_search(const char *form,const char *tag,int annotated);
OM_LOCAL_API enum OmContextSource om_context_source(const char *form,const char *tag,int annotated,
                                                    const char *expected,const char *inner,const char *family);
OM_LOCAL_API enum OmContextJoin om_context_join(int empty,int same,const char *prior,const char *next);
enum { OM_ACCESS_OK, OM_ACCESS_IMPORT, OM_ACCESS_MODULE };
OM_LOCAL_API int om_call_candidate(int pinned,int from,int to,const char *scope,const char *module,const char *alias);
OM_LOCAL_API int om_call_access(int from,int to,const char *scope,const char *module,const char *alias,const char *visibility);
OM_LOCAL_API int om_call_slot(const char *const *keys,int count,const char *key);
OM_LOCAL_API int om_local_find(const char *const *keys,const int *writable,int count,const char *key,int writing);
OM_LOCAL_API int om_local_layout(int active,int next_slot,int next_flow,int width,int limit,OmLocalLayout *out);
OM_LOCAL_API int om_local_compatible(int same,const char *expected,const char *actual);
#endif
