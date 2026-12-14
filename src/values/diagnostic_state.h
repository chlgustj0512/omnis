/* Optional cursor on the single, read-only proposal pass. Never re-check
   words or expressions in order to infer a failure from its message. */
typedef struct {
    int item;
    unsigned at;
    const char *field,*reason,*type;
} OmDiagStep;
static OmDiagStep *om_diag;
static void diag_new_item(int item) {
    if(om_diag) *om_diag=(OmDiagStep){.item=item,.field="statement",.reason="statement"};
}
static void diag_step(const char *field,const char *reason) {
    if(om_diag) { om_diag->field=field; om_diag->reason=reason; }
}
static void diag_kind(const char *kind) {
    if(om_diag) om_diag->type=kind;
}
static void diag_ordinal(unsigned at) {
    if(om_diag) om_diag->at=at;
}
