/* Ordinary type visibility and permission to manufacture a value are
   separate. The module belongs to a unit, not to an import alias. */
static int can_construct(const Node *owner,const Node *record) {
    return !record->module_construct ||
           (owner && record->unit==owner->unit && same_module(record->module,owner->module));
}
static void require_construct(const Node *owner,const Node *record) {
    if(!can_construct(owner,record))
        om_fail("E_CONSTRUCT","'%s' 묶음은 소속 모듈 안에서만 만들거나 칸을 바꿀 수 있습니다.",record->name);
}
/* Preserve 0..2 for ordinary declarations. OBC adds one for the
   module marker, making protected records 5..7. */
enum { MODULE_CONSTRUCT=4 };
static int declaration_scope(const Node *n) {
    return n->visibility+(n->module_construct?MODULE_CONSTRUCT:0);
}
static const char *primary_attribute(Kind kind) {
    switch(kind) {
        case K_FUNCTION: case K_RECORD: case K_INPUT: case K_FIELD:
        case K_CONST: case K_VAR: return "name";
        case K_OUTPUT: return "type";
        case K_RETURN: case K_IF: case K_CALL: case K_MATCH: return "value";
        case K_CASE: return "pattern";
        default: return NULL;
    }
}
static const char *field_key(Parser *p,const char *primary) {
    int start=p->pos;
    const char *key=NULL;
    if(!primary||peek(p)->kind==T_NAME) key=read_word(p,1);
    if(primary&&(!key||!punctuation(peek(p),":"))) {
        p->pos=start;
        peek(p)->implicit=1;
        return primary;
    }
    mark_word(p,start); expect(p,":");
    p->t[start].primary_label=primary&&equal(primary,key);
    return key;
}
static void parse_fields(Node *n) {
    location(n);
#ifdef OM_REUSE_LIBRARY
    if(unit_fields(n)) return;
    unsigned long before=steps;
#endif
    Parser p=n->fields; unsigned fields=0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
    const OmScan *scan=n->scan && n->scan->has_fields?n->scan:NULL;
    InlineTypes annotations={.scan=scan};
    if(scan && om_annotations_available()) {
        if(scan->annotation_count)
            n->annotations=om_alloc((size_t)scan->annotation_count*sizeof(*n->annotations));
        annotations.items=n->annotations;
        p.inline_types=&annotations;
    }
    int index=0,mismatch=0;
#endif
    while(p.pos<p.n) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
        const OmField *slot=scan && index<scan->field_count?scan->fields+index++:NULL;
        if(scan && (!slot || slot->label!=p.pos)) mismatch=1;
#endif
        if(take(&p,"@")) {
            n->tag_start=p.t[p.pos-1].start;
            if(peek(&p)->kind!=T_NAME || !equal(peek(&p)->s,"id"))
                om_fail("E_UNSUPPORTED","문장에는 @id 자리만 쓸 수 있습니다.");
            ++p.pos; expect(&p,":");
            if(n->id) om_fail("E_ID","한 문장에 고정 번호가 두 개입니다.");
            n->id=read_id(&p); n->tag_end=p.t[p.pos-1].end;
#ifdef OMNIS_BOOTSTRAP_NATIVE
            if(slot && (!equal(slot->key,"id") || slot->first!=p.pos-1 || slot->after!=p.pos)) mismatch=1;
#endif
            continue;
        }
        const char *field=field_key(&p,fields?NULL:primary_attribute(n->kind)); unsigned bit=0;
#ifdef OMNIS_BOOTSTRAP_NATIVE
        /* Keep the original spelling marks and diagnostics. Consume the
           Omnis key only after the independent source check agrees. */
        if(slot) {
            if(slot->first!=p.pos || !equal(slot->key,field)) mismatch=1;
            else {
                field=slot->key;
                if(slot->part_count && !equal(field,"type")) mismatch=1;
            }
        }
#endif
        size_t start=peek(&p)->start;
        if(equal(field,"name")) bit=1;
        else if(equal(field,"type")) bit=2;
        else if(equal(field,"value")) bit=4;
        else if(equal(field,"target")) bit=8;
        else if(equal(field,"pattern")) bit=16;
        else if(equal(field,"mode")) bit=32;
        else if(equal(field,"items")) bit=64;
        else if(equal(field,"count")) bit=128;
        else if(equal(field,"test")) bit=256;
        else if(equal(field,"module")) bit=512;
        else if(equal(field,"visibility")) bit=1024;
        else if(equal(field,"construct")) bit=2048;
        else om_fail("E_FIELD","알 수 없는 자리입니다: %s",field);
        if(fields&bit) om_fail("E_FIELD","같은 자리를 두 번 썼습니다: %s",field);
        fields|=bit;
        if(bit==1) {
            n->name_site.start=peek(&p)->start; n->name_site.end=peek(&p)->end;
            n->name=name_field(&p);
        }
        else if(bit==2) {
#ifdef OMNIS_BOOTSTRAP_NATIVE
            if(scan && om_types_available() && !mismatch) n->declared=read_declared_type(n,&p,slot);
            else
#endif
                n->declared=read_type(&p,0);
        }
        else if(bit==512) {
            n->module=name_field(&p);
            if(strchr(n->module,':')) om_fail("E_NAME","모듈 이름에는 콜론을 사용할 수 없습니다.");
        } else if(bit==1024) {
            const char *v=syntax_word(&p);
            int i=0;
            while(i<=S_PUBLIC&&!equal(v,visibility_names[i])) ++i;
            if(i>S_PUBLIC) om_fail("E_VISIBILITY","범위는 모듈·패키지·공개 중 하나입니다.");
            n->visibility=i;
        } else if(bit==2048) {
            if(!equal(syntax_word(&p),"module"))
                om_fail("E_CONSTRUCT","묶음 생성 범위에는 모듈을 지정하세요.");
            n->module_construct=1;
        }
        else if(bit==16) n->pattern=read_pattern(&p,n,0);
        else if(bit==32) {
            const char *mode=syntax_word(&p); int i=0;
            while(i<=LOOP_FOREVER&&!equal(mode,loop_modes[i])) ++i;
            if(i>LOOP_FOREVER) om_fail("E_FIELD","반복 방식은 각각·정해진횟수·동안·계속 중 하나입니다.");
            n->mode=(LoopMode)i;
        }
        else if(bit==8 && (n->kind==K_BREAK||n->kind==K_CONTINUE)) {
            n->target_site.start=peek(&p)->start;
            if(take(&p,"@")) n->target_site.id=read_id(&p);
            else {
                if(peek(&p)->kind!=T_STRING) om_fail("E_PATH","대상 반복의 구조번호를 따옴표로 감싸 주세요.");
                n->target=p.t[p.pos++].s;
            }
            n->target_site.end=p.t[p.pos-1].end;
        } else if(bit==8) {
            Token target=*peek(&p); n->target=name_field(&p);
            n->target_site=reference(&p,target);
            if(n->kind==K_SET&&punctuation(peek(&p),"."))
                om_fail("E_IMMUTABLE","묶음의 칸은 직접 바꿀 수 없습니다. 묶음.복사로 바뀐 값을 만드세요.");
        }
        else n->expr=expression(&p,1,0);
#ifdef OMNIS_BOOTSTRAP_NATIVE
        if(slot && p.pos!=slot->after) mismatch=1;
#endif
        int keep_field=track_edit_fields;
#ifdef OM_LINKED_VALUE
        /* Linked value queries need only the consumer's value offsets.
           In particular they do not need spans in retained libraries. */
        if(value_span_source) keep_field=task_run->site.file==value_span_source && bit==4;
#endif
        if(keep_field) {
            SourceField *span=om_alloc(sizeof(*span));
            *span=(SourceField){field,start,p.t[p.pos-1].end,n->source_fields};
            n->source_fields=span;
        }
    }
    unsigned required=0,allowed=0;
    switch(n->kind) {
        case K_FUNCTION: required=1; allowed=1|512|1024; break;
        case K_RECORD: required=1; allowed=1|512|1024|2048; break;
        case K_INPUT: case K_FIELD: required=allowed=3; break;
        case K_OUTPUT: required=allowed=2; break;
        case K_CONST: required=5; allowed=7; break;
        case K_VAR: required=allowed=7; break;
        case K_SET: required=allowed=12; break;
        case K_RETURN: case K_IF: case K_CALL: case K_MATCH: required=allowed=4; break;
        case K_CASE: required=allowed=16; break;
        case K_BREAK: case K_CONTINUE: allowed=8; break;
        case K_LOOP:
            required=allowed=32u|(n->mode==LOOP_EACH?65u:n->mode==LOOP_TIMES?128u:n->mode==LOOP_WHILE?256u:0u);
            break;
        case K_THEN: case K_ELSE: case K_UNKNOWN: break;
    }
    if((fields&required)!=required || (fields&~allowed)) om_fail("E_FIELD","문장 종류에 필요한 자리가 없거나 허용되지 않은 자리가 있습니다.");
#ifdef OMNIS_APP_INPUTS
    if(!n->parent) bind_app_module(n,fields&1024);
#endif
    if(n->module_construct&&!n->module) om_fail("E_CONSTRUCT","생성을 제한할 묶음에는 소속 모듈이 필요합니다.");
    if((fields&1024)&&!n->module) om_fail("E_VISIBILITY","공개 범위를 정할 때는 소속 모듈도 적어 주세요.");
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(scan && (mismatch || index!=scan->field_count))
        om_fail("E_FIELD_PROFILE","문장 속성의 이름 또는 범위가 원문과 일치하지 않습니다.");
    if(p.inline_types) require_type_plan(annotations.used==scan->annotation_count);
    if(n->scan) apply_declared_name(n);
#ifdef OM_REUSE_LIBRARY
    if(collecting_units) {
        if(task_run->site.line!=n->line && steps!=before) unit_replayable=0;
        else n->field_steps=(unsigned)(steps-before);
    }
#endif
#endif
}
