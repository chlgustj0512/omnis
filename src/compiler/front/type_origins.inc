/* Failure-only projection. Walk the live checker frames, never parse a
   printed type or resolve a name again. Keep no frame past om_fail. */
typedef struct { Buffer text,json; } TypeReport;
static const Node *origin_declaration(const Expr *value) {
    if(!value) return NULL;
    const Node *n=value->ref.declaration;
    if(value->kind==EX_CALL && n && n->kind==K_FUNCTION) {
        /* A call has been checked, including any imported signature. */
        n=n->child;
        while(n && n->kind==K_INPUT) n=n->next;
        return n && n->kind==K_OUTPUT ? n : NULL;
    }
    if(value->kind==EX_REF || value->kind==EX_FIELD) return n;
    return NULL;
}
static void origin_site(TypeReport *r,const char *key,const Node *n) {
    if(!n || !n->path_text) return; /* No source site for bytecode-only data. */
    append(&r->json,","); json_string(&r->json,key); append(&r->json,":");
    write_contract_site(&r->json,n);
    if(n->kind==K_RECORD) return; /* The qualified type is already visible. */
    const Node *root=n;
    while(root->parent) root=root->parent;
    const char *scope=root->alias?root->alias:root->module;
    append(&r->text," ← ");
    if(scope) { append(&r->text,scope); append(&r->text,"::"); }
    if(root->name) append(&r->text,root->name);
    if(n->kind==K_OUTPUT) append(&r->text," 출력");
    if(n->name) { append(&r->text," "); append(&r->text,n->name); }
    append(&r->text," ["); append(&r->text,n->path_text); append(&r->text,"]");
}
static void origin_side(TypeReport *r,const char *key,Type type,Type leaf,const Expr *value) {
    append(&r->json,","); json_string(&r->json,key); append(&r->json,":{\"type\":");
    json_string(&r->json,type_name(type));
    if(leaf!=type) optional_property(&r->json,"partType",type_name(leaf));
    if(types[leaf].family==F_RECORD) origin_site(r,"record",record_decls[leaf]);
    const Node *source=origin_declaration(value);
    origin_site(r,"source",source);
    if(!source && value && leaf!=type) {
        /* An expression such as some(make()) has no declaration of its
           own. Attribute the inner value only if it is the differing part. */
        const Expr *part=value;
        while(part->type!=leaf && part->kind==EX_VARIANT && part->left &&
              (part->tag==V_SOME || part->tag==V_CONFIRMED)) part=part->left;
        if(part->type==leaf) origin_site(r,"partSource",origin_declaration(part));
    }
    /* Follow only immutable, unannotated aliases. A mutable value's
       initializer is not evidence of the value reaching this use. */
    const Node *at=source;
    while(at && at->kind==K_CONST && !at->declared && at->expr) {
        const Node *next=origin_declaration(at->expr);
        if(!next) break;
        at=next;
    }
    if(at!=source) origin_site(r,"inferredFrom",at);
    append(&r->json,"}");
}
/* Report an actual constructor or list item. Stop at the first unrelated
   expression (e.g. a call), so an inner slot never inherits the outer path. */
static void origin_context(TypeReport *r,const TypeFrame *frame) {
    if(!frame->outer) return;
    const Expr *parent=frame->outer->value;
    if(parent->kind==EX_VARIANT && parent->left==frame->value) {
        origin_context(r,frame->outer);
        if(r->json.length) append(&r->json,",");
        json_string(&r->json,variants[parent->tag].word);
        append(&r->text," → "); append(&r->text,variants[parent->tag].korean);
    } else if(parent->kind==EX_LIST) {
        unsigned pos=1;
        for(const Expr *item=parent->elements;item;item=item->next_element,++pos) if(item==frame->value) {
            origin_context(r,frame->outer);
            char index[24]; snprintf(index,sizeof(index),"%u",pos);
            if(r->json.length) append(&r->json,",");
            append(&r->json,index);
            append(&r->text," → "); append(&r->text,index); append(&r->text,"번째 항목");
            break;
        }
    }
}
/* A type has a unique differing component only while exactly one arm
   differs. In particular, do not silently choose success over failure. */
static void origin_difference(TypeReport *r,Type *a,Type *b) {
    int parts=0;
    while(*a!=*b && types[*a].family==types[*b].family) {
        TypeInfo x=types[*a],y=types[*b];
        const char *word,*label;
        if(x.family==F_RESULT && x.first==y.first) { word="err"; label="실패"; }
        else if(x.second!=y.second || x.first==y.first) break;
        else if(x.family==F_RESULT) { word="ok"; label="성공"; }
        else if(x.family==F_OPTION) { word="some"; label="있음"; }
        else if(x.family==F_OBSERVATION) { word="confirmed"; label="확인"; }
        else if(x.family==F_LIST) { word="item"; label="항목"; }
        else if(x.family==F_ARRAY && array_lengths[*a]==array_lengths[*b]) { word="item"; label="원소"; }
        else break;
        append(&r->json,parts?",":",\"difference\":["); json_string(&r->json,word);
        append(&r->text,parts?" → ":" · 자료형 차이 "); append(&r->text,label);
        ++parts;
        if(x.first==y.first) { *a=x.second; *b=y.second; }
        else { *a=x.first; *b=y.first; }
    }
    if(parts) {
        append(&r->json,"]");
        append(&r->text," ("); append(&r->text,type_name(*a)); append(&r->text," ↔ ");
        append(&r->text,type_name(*b)); append(&r->text,")");
    }
}
static const char *missing_form(const Expr *e,int korean) {
    if(e->kind==EX_VARIANT) return korean?variants[e->tag].korean:variants[e->tag].word;
    if(e->kind==EX_LIST) return korean?"목록":"list";
    if(e->kind==EX_PROPAGATE) return korean?"전파":"propagate";
    return korean?"식":"expression";
}
static TypeDetail take_type_detail(int explain,int json) {
    const TypeFrame *frame=active_type_frame;
    active_type_frame=NULL;
    if(!explain || !frame) return (TypeDetail){0};
    const Expr *e=frame->value;
    int pair=peer_comparison(e);
    int mismatch=frame->actual!=TY_NONE;
    if(!mismatch && !pair && e->kind!=EX_LIST && e->kind!=EX_VARIANT) return (TypeDetail){0};
    TypeReport r={0},context={0};
    origin_context(&context,frame);
    if(context.text.length) append(&r.text,context.text.data);
    append(&r.json,"{\"kind\":");
    if(!mismatch && (!pair || (!e->left->type && !e->right->type))) {
        json_string(&r.json,"missing");
        if(pair) {
            optional_property(&r.json,"leftForm",missing_form(e->left,0));
            optional_property(&r.json,"rightForm",missing_form(e->right,0));
            append(&r.text," · 왼쪽 "); append(&r.text,missing_form(e->left,1));
            append(&r.text," · 오른쪽 "); append(&r.text,missing_form(e->right,1));
        } else {
            optional_property(&r.json,"form",missing_form(e,0));
            append(&r.text," · "); append(&r.text,missing_form(e,1));
        }
    } else {
        Type a=mismatch?frame->expected:e->left->type,b=mismatch?frame->actual:e->right->type;
        if(!a||!b) return (TypeDetail){0};
        json_string(&r.json,mismatch?"mismatch":"comparison");
        Type x=a,y=b;
        origin_difference(&r,&x,&y);
        if(!mismatch) { append(&r.text," · 왼쪽 "); append(&r.text,type_name(a)); }
        origin_side(&r,mismatch?"expected":"left",a,x,mismatch?NULL:e->left);
        if(!mismatch) { append(&r.text," · 오른쪽 "); append(&r.text,type_name(b)); }
        origin_side(&r,mismatch?"actual":"right",b,y,mismatch?e:e->right);
    }
    const TypeFrame *outer=frame->outer;
    if(outer && peer_comparison(outer->value)) {
        int left=outer->value->left==e;
        optional_property(&r.json,"operand",left?"left":"right");
        append(&r.text,left?" · 비교의 왼쪽":" · 비교의 오른쪽");
    }
    if(context.json.length) {
        append(&r.json,",\"context\":["); append(&r.json,context.json.data); append(&r.json,"]");
    }
    append(&r.json,"}");
    return (TypeDetail){r.text.data,json?r.json.data:NULL};
}
