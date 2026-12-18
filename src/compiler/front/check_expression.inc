#include "seed/binding_types.inc"
#ifdef OMNIS_TYPE_ORIGINS
typedef struct TypeFrame {
    struct TypeFrame *outer;
    const Expr *value;
    Type expected,actual;
    const Expr *sibling;
    const Function *propagation_owner;
} TypeFrame;
static TypeFrame *active_type_frame;
#endif
static void require_value(Type want,Type got,const Expr *value);

/* Bind the additional location to the resolved slot, never the spelling
   or argument order. The primary location stays on the user's expression. */
static void check_contract(Node *declaration,Expr *value,Environment *env,int depth) {
    const Node *outer=checking_contract;
    /* Entry data checked against a bytecode record has field types and
       names, but no field declaration site. Never invent or follow one. */
    checking_contract=declaration->parent?declaration:NULL;
    Type expected=declaration->declared;
    require_value(expected,check_expr_as(value,env,depth,expected),value);
    checking_contract=outer;
}
#include "seed/expression_types.inc"
