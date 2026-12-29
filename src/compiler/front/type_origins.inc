/* Failure-only projection. Walk the live checker frames, never parse a
   printed type or resolve a name again. Keep no frame past om_fail. */
typedef struct { Buffer text,json; } TypeReport;
typedef struct OutputOrigin {
    const Node *output;
    struct OutputOrigin *next;
} OutputOrigin;

/* Retain only resolved declarations in this failed document. The successful
   checker and the stored syntax need no new table. Never re-resolve names. */
static void remember_output(const Node *n) {
    if(!task_run->failure || !task_run->failure->keep_contract || !n->unit ||
       n->kind!=K_OUTPUT || !n->id || !n->parent || !n->parent->id) return;
    for(OutputOrigin *v=task_run->failure->outputs;v;v=v->next)
        if(v->output==n) return;
    OutputOrigin *v=om_alloc(sizeof(*v));
    v->output=n; v->next=task_run->failure->outputs;
    task_run->failure->outputs=v;
}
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
    remember_output(n);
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
static const Node *origin_alias(const Node *at) {
    /* A mutable value's initializer cannot identify its current source.
       An annotation supplies its own type even if the value is immutable. */
    while(at && at->kind==K_CONST && !at->declared && at->expr) {
        const Node *next=origin_declaration(at->expr);
        if(!next) break;
        at=next;
    }
    return at;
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
        while(part->type!=leaf) {
            if(part->kind==EX_VARIANT && part->left &&
               (part->tag==V_SOME || part->tag==V_CONFIRMED)) part=part->left;
            else if(part->kind==EX_LIST && !part->annotation && part->elements &&
                    !part->elements->next_element) part=part->elements;
            else break; /* Never pick an arbitrary element from a finished list. */
        }
        if(part->type==leaf) origin_site(r,"partSource",origin_declaration(part));
    }
    const Node *at=origin_alias(source);
    if(at!=source) origin_site(r,"inferredFrom",at);
    /* Only the success value continues past propagate. Its supplier
       declares a result, not the projected value's own type. */
    const Expr *projected=value;
    if(at && at->kind==K_CONST && !at->declared) projected=at->expr;
    if(projected && projected->kind==EX_PROPAGATE)
        origin_site(r,"successOf",origin_declaration(projected->left));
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
    } else if(parent->kind==EX_PROPAGATE && parent->left==frame->value) {
        origin_context(r,frame->outer);
        if(r->json.length) append(&r->json,",");
        json_string(&r->json,"propagate");
        append(&r->text," → 전파");
    } else if(parent->kind==EX_APPEND || parent->kind==EX_REPLACE || parent->kind==EX_AT) {
        const char *op=parent->kind==EX_APPEND?"append":parent->kind==EX_REPLACE?"replace":"at";
        int collection=parent->left==frame->value;
        int index=parent->kind!=EX_APPEND && parent->right==frame->value;
        origin_context(r,frame->outer);
        if(r->json.length) append(&r->json,",");
        json_string(&r->json,op); append(&r->json,",");
        json_string(&r->json,collection?"collection":index?"index":"item");
        append(&r->text,parent->kind==EX_APPEND?" → 덧붙이기":parent->kind==EX_REPLACE?" → 바꾸기":" → 조회");
        append(&r->text,collection?"의 목록":index?"의 위치":"의 새 항목");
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
        else if(x.family==F_ARRAY && x.array_length==y.array_length) { word="item"; label="원소"; }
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
/* Trace only edges that actually convey an expected item type. A failed
   argument, an annotation, a failure arm or a key is a different constraint. */
static void origin_basis(TypeReport *r,const TypeFrame *f,Type expected_part) {
    const TypeFrame *item=f;
    for(;f->outer;f=f->outer) {
        const TypeFrame *outer=f->outer;
        const Expr *e=outer->value;
        if(e->kind==EX_LIST && outer->sibling) {
            const Expr *v=outer->sibling;
            if(v==f->value) return;
            unsigned pos=1;
            for(const Expr *it=e->elements;it && it!=v;it=it->next_element) ++pos;
            char index[24]; snprintf(index,sizeof(index),"%u",pos);
            append(&r->json,",\"basisItem\":"); append(&r->json,index);
            append(&r->text," · 종류를 정한 "); append(&r->text,index); append(&r->text,"번째 항목 ");
            append(&r->text,type_name(v->type));
            Type part=f==item && v->type==f->expected?expected_part:v->type;
            origin_side(r,"basis",v->type,part,v);
            return;
        }
        if(e->annotation) return;
        if(e->kind==EX_APPEND || e->kind==EX_REPLACE) {
            const Expr *item=e->kind==EX_APPEND?e->right:e->elements;
            if(item!=f->value || !e->left->type) return;
            append(&r->text," · 기준 목록 "); append(&r->text,type_name(e->left->type));
            origin_side(r,"collection",e->left->type,types[e->left->type].first,e->left);
            return;
        }
        if(e->kind==EX_VARIANT && e->tag==V_ERR && outer->outer && outer->outer->propagation_owner) {
            /* In propagate(err(...)) the item type constrains success only. */
            append(&r->text," · 실패 종류를 정한 함수");
            origin_site(r,"failureOf",output_declaration(outer->outer->propagation_owner));
            return;
        }
        if(e->kind==EX_VARIANT && e->tag==V_UNCONFIRMED) return;
        if(e->kind!=EX_VARIANT && e->kind!=EX_PROPAGATE && e->kind!=EX_LIST) return;
    }
}
static void propagation_detail(TypeReport *r,const TypeFrame *f) {
    const Node *output=output_declaration(f->propagation_owner);
    const Expr *operand=f->value->left;
    Type enclosing=output->declared;
    json_string(&r->json,"propagation");
    append(&r->text," · 바깥 함수 출력 "); append(&r->text,type_name(enclosing));
    origin_site(r,"enclosing",output);
    if(types[enclosing].family!=F_RESULT) {
        optional_property(&r->json,"reason","return-type");
        return; /* The operand has not been checked. */
    }
    Type given=operand->type;
    if(types[given].family!=F_RESULT) {
        optional_property(&r->json,"reason","not-result");
        append(&r->text," · 전달한 값 "); append(&r->text,type_name(given));
        origin_side(r,"actual",given,given,operand);
        return;
    }
    optional_property(&r->json,"reason","failure-type");
    /* The enclosing success type can legitimately be different. */
    Type want=types[enclosing].second,got=types[given].second;
    Type a=want,b=got;
    origin_difference(r,&a,&b);
    append(&r->text," · 필요한 실패 "); append(&r->text,type_name(want));
    origin_side(r,"expected",want,a,NULL);
    append(&r->text," · 전달한 실패 "); append(&r->text,type_name(got));
    origin_side(r,"actual",got,b,NULL);
    const Node *source=origin_declaration(operand),*n=origin_alias(source);
    origin_site(r,"operandSource",source);
    if(n!=source) origin_site(r,"inferredFrom",n);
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
    if(!frame->propagation_owner && !mismatch && !pair && e->kind!=EX_LIST && e->kind!=EX_VARIANT) return (TypeDetail){0};
    TypeReport r={0},context={0};
    origin_context(&context,frame);
    if(context.text.length) append(&r.text,context.text.data);
    append(&r.json,"{\"kind\":");
    if(frame->propagation_owner) {
        propagation_detail(&r,frame);
    } else if(!mismatch && (!pair || (!e->left->type && !e->right->type))) {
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
        if(mismatch) origin_basis(&r,frame,x);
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

/* A candidate can fail before the ordinary two-surface comparison. Only
   join recorded outputs from that package to the same function ID. The
   ranges are all direct references in the old locked source, not a claim
   that every caller has an error in the new (as yet unchecked) tree. */
static void write_changed_outputs(Buffer *out,const OutputOrigin *origins,int unit,
                                  UpgradeSurface old,Editor sites,const char *focus) {
    int count=0;
    if(!old.count || !unit) return;
    /* Parent/child resolution sorts nodes by structural number. Restore
       physical order before interpreting byte offsets in each file. */
    int statements=0;
    while(statements<node_count&&!nodes[statements]->unit) ++statements;
    Node **physical=om_alloc((size_t)statements*sizeof(*physical));
    for(int k=0;k<statements;k++) physical[nodes[k]->document_index]=nodes[k];
    int documents=1;
#ifdef OMNIS_APP_INPUTS
    documents=app_document_count();
#endif
    for(;origins;origins=origins->next) {
        const Node *n=origins->output;
        if(n->unit!=unit) continue;
        const char *owner=n->parent->id;
        const UpgradeMember *prior=NULL;
        for(size_t i=0;i<old.count;i++) {
            const UpgradeMember *m=old.items+i;
            if(m->kind==K_OUTPUT && equal(m->owner_id,owner)) { prior=m; break; }
        }
        if(!prior) continue;
        Buffer type={0};
        write_type(&type,n->declared);
        int replaced=!equal(prior->id,n->id);
        if(!replaced && equal(prior->key,type.data)) continue;
        append(out,count++?",":",\"changedOutputs\":[");
        append(out,"{\"change\":"); json_string(out,replaced?"replaced":"type");
        append(out,",\"before\":"); append(out,prior->site);
        append(out,",\"after\":"); write_contract_site(out,n);
        append(out,",\"beforeType\":"); append(out,prior->key);
        append(out,",\"afterType\":"); append(out,type.data);
        append(out,",\"previousCalls\":[");
        /* The consumer text is identical on both sides. Match spans to
           statements in the already parsed candidate, even after its first
           type refusal. Do not resolve the later expressions a second time. */
        /* An explicit request for either output or its owner expands all
           references. Avoid sending the whole document on first refusal. */
        int expand=focus && (equal(focus,n->id) || equal(focus,prior->id) || equal(focus,owner));
        enum { preview=2 };
        int calls=0,at=0;
        for(int file=0;file<documents;file++) {
          Editor local=sites;
          const char *label=NULL;
#ifdef OMNIS_APP_INPUTS
          if(sites.documents) {
              local=sites.documents[file];
              label=app_label(file);
              while(at<statements&&app_document(at)<file) ++at;
          }
#endif
          for(size_t i=0;i<local.count;i++) {
            const Edit *ref=local.items+i;
            if(!equal(ref->replacement,owner)) continue;
            ++calls;
            if(!expand && calls>preview) continue;
            char pair[96];
            snprintf(pair,sizeof(pair),"%s{\"startByte\":%zu,\"endByte\":%zu",
                     calls>1?",":"",ref->start,ref->end);
            append(out,pair);
            optional_property(out,"appFile",label);
            while(at<statements && physical[at]->source_end<=ref->start) ++at;
            if(at<statements && physical[at]->source_start<=ref->start && physical[at]->source_end>=ref->end &&
               (!label||equal(obc_basename(physical[at]->filename),label))) {
                snprintf(pair,sizeof(pair),",\"line\":%d",physical[at]->line); append(out,pair);
                optional_property(out,"path",physical[at]->path_text);
                optional_property(out,"id",physical[at]->id);
            }
            append(out,"}");
          }
        }
        char summary[96];
        snprintf(summary,sizeof(summary),"],\"previousCallCount\":%d,\"previousCallsComplete\":%s}",
                 calls,expand||calls<=preview?"true":"false");
        append(out,summary);
    }
    if(count) append(out,"]");
}
