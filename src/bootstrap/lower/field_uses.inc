/* Routes are attached to individual read ordinals. A statement can
   overwrite the base field and read it explicitly on the same line. */
enum { FIELD_CARRY, FIELD_READ, FIELD_REPLACED, FIELD_OTHER };
enum { LINK_SAME, LINK_COMPUTE, LINK_FIELD, LINK_BASE, LINK_ASSIGN };
static const char *const field_routes[]={"carry","read","replaced","other"};
typedef struct {
    Node *field;
    unsigned char links[4][5][2];
} UseField;
static int field_link(UseField *focus,int outer,int link,int selected) {
    static const char *const names[]={"same","compute","field","base","assign"};
    unsigned char *cached=&focus->links[outer][link][selected];
    if(*cached) return *cached-1;
    int expected=outer;
    if(link==LINK_COMPUTE || (link==LINK_ASSIGN && !selected)) expected=FIELD_READ;
    if(link==LINK_FIELD && !selected) expected=FIELD_OTHER;
    if(link==LINK_BASE && selected) expected=FIELD_REPLACED;
    int decision=om_field_link(field_routes[outer],names[link],selected);
    if(decision!=expected) om_fail("E_BIND_PROFILE","사본의 칸 전달 경로가 기준 규칙과 다릅니다.");
    *cached=(unsigned char)(decision+1);
    return decision;
}
static int field_left(UseField *focus,Expr *e,int outer) {
    Node *key=focus->field;
    if(e->kind==EX_FIELD && e->ref.declaration->parent==key->parent)
        return field_link(focus,outer,LINK_FIELD,e->ref.declaration==key);
    if(e->kind==EX_COPY) {
        if(!e->argc) return field_link(focus,outer,LINK_SAME,0);
        if(e->type==key->parent->record_type) {
            int replaced=0;
            for(int j=0;j<e->argc;++j) if(e->arguments[j].site.declaration==key) replaced=1;
            return field_link(focus,outer,LINK_BASE,replaced);
        }
    }
    return field_link(focus,outer,LINK_COMPUTE,0);
}
static int field_argument(UseField *focus,Expr *e,int i,int outer) {
    if(e->kind==EX_RECORD || e->kind==EX_COPY)
        return field_link(focus,outer,LINK_ASSIGN,e->arguments[i].site.declaration==focus->field);
    return field_link(focus,outer,LINK_COMPUTE,0);
}
