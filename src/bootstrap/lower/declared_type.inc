/* The generator decides the structure of the type. The host checks each
   instruction against the source and interns the result in this document.
   Names are bound here, never in a cached scan shared between declarations. */
static unsigned type_plans,type_parts,type_bindings;
static unsigned annotation_plans,annotation_parts,annotation_bindings;
static void require_type_plan(int valid) {
    if(!valid) om_fail("E_TYPE_PROFILE","옴니스가 읽은 선언 자료형과 원문의 구조가 다릅니다.");
}
typedef struct {
    Parser *parser;
    const OmField *slot;
    Type *resolved;
    int visited;
    unsigned *bindings;
} TypePlan;

static void type_delimiter(Parser *p,const char *symbol) {
    require_type_plan(take(p,symbol));
}
static unsigned type_size(TypePlan *plan,int index,int width) {
    Parser *p=plan->parser;
    const OmTypePart *part=plan->slot->parts+index;
    require_type_plan(plan->visited==index && equal(part->op,"size") && !part->arity &&
                      part->first==p->pos && part->after==p->pos+1 && part->mark==part->first);
    Token *t=peek(p);
    size_t len=strlen(t->s);
    require_type_plan(t->kind==T_NUMBER && len>0 && len<=(width?2u:7u) &&
                      (len==1 || *t->s!='0') && strspn(t->s,"0123456789")==len);
    unsigned n=(unsigned)atoi(t->s);
    require_type_plan(width?(n>0 && n<=64):n<=ARRAY_LIMIT);
    ++p->pos; ++plan->visited;
    return n;
}
static Type planned_type(TypePlan *plan,int index,int depth) {
    Parser *p=plan->parser;
    const OmTypePart *step=plan->slot->parts+index;
    const char *op=step->op;
    int start=p->pos;
    require_type_plan(depth<=32 && step->first==start && index>=plan->visited);
    Type result=TY_NONE;
    if(equal(op,"record")) {
        /* The existing name service records every use for subsequent renames,
           performs scope/visibility checks, and gives a pinned UUID priority. */
        int mark=start+(qualified(p)?2:0);
        require_type_plan(!step->arity && step->mark==mark);
#ifdef OMNIS_APP_INPUTS
        result=instance_type(p);
        if(result) require_type_plan(step->id==-1);
        else
#endif
        {
            result=read_type(p,depth);
            require_type_plan(types[result].family==F_RECORD &&
                              step->id==(p->pos==mark+3?mark+2:-1));
        }
        ++*plan->bindings;
    } else {
        const char *dot=strchr(op,'.');
        int contextual=dot && (strncmp(op,"file.",5)==0 || strncmp(op,"channel.",8)==0);
        const char *head=read_word(p,contextual);
        mark_word(p,start);
        if(dot) {
            require_type_plan(strlen(head)==(size_t)(dot-op) && !memcmp(op,head,(size_t)(dot-op)));
            type_delimiter(p,".");
            require_type_plan(step->mark==p->pos && equal(dot+1,read_word(p,1)));
            mark_word(p,step->mark);
        } else require_type_plan(step->mark==start && equal(head,op));
        if(fixed_head(op) || equal(op,"bits")) {
            require_type_plan(step->arity==1);
            type_delimiter(p,"<");
            int width=(int)type_size(plan,step->child[0],1);
            type_delimiter(p,">");
            result=equal(op,"bits")?bits_type(width):machine_type(equal(op,"signed")?-width:width);
        } else {
            for(Type t=TY_INTEGER;t<FIRST_COMPOUND;++t)
                if(equal(op,types[t].spelling)) { result=t; break; }
            if(result!=TY_NONE) require_type_plan(!step->arity);
            else {
                int code=F_OPTION;
                while(code<=F_ARRAY && !equal(op,family_words[code])) ++code;
                require_type_plan(code<=F_ARRAY && code!=F_RECORD);
                Family family=(Family)code;
                int pair=family==F_RESULT || family==F_TASK || family==F_ARRAY;
                int single=family==F_OPTION || family==F_OBSERVATION || family==F_LIST ||
                           family==F_TASK_REASON || channel_end(family);
                require_type_plan(step->arity==(pair?2:single?1:0));
                Type a=TY_NONE,b=TY_NONE;
                unsigned length=0;
                if(step->arity) {
                    type_delimiter(p,"<");
                    a=planned_type(plan,step->child[0],depth+1);
                    if(pair) {
                        type_delimiter(p,",");
                        if(family==F_ARRAY) length=type_size(plan,step->child[1],0);
                        else b=planned_type(plan,step->child[1],depth+1);
                    }
                    type_delimiter(p,">");
                }
                if(channel_end(family) && !channel_shape(a))
                    om_fail("E_CHANNEL_TYPE","연결 항목은 크기가 정해진 값 또는 묶음이어야 합니다.");
                result=family==F_ARRAY?array_type(a,length):compound_type(family,a,b);
            }
        }
    }
    require_type_plan(plan->visited==index && step->after==p->pos);
    plan->resolved[plan->visited++]=result;
    return result;
}
static Type assemble_type(Parser *p,const OmField *slot,Type **steps,unsigned *bindings) {
    require_type_plan(slot && slot->part_count>0 && slot->first==p->pos);
    *steps=om_alloc((size_t)slot->part_count*sizeof(Type));
    TypePlan plan={p,slot,*steps,0,bindings};
    Type root=planned_type(&plan,slot->part_count-1,0);
    require_type_plan(plan.visited==slot->part_count && p->pos==slot->after);
    return root;
}
static Type read_declared_type(Node *n,Parser *p,const OmField *slot) {
    Type root=assemble_type(p,slot,&n->type_steps,&type_bindings);
    ++type_plans;
    type_parts+=(unsigned)slot->part_count;
    return root;
}
static Type read_expression_type(Parser *p) {
    InlineTypes *view=p->inline_types;
    if(!view) return read_type(p,0);
    require_type_plan(view->used<view->scan->annotation_count);
    const OmField *slot=view->scan->annotations+view->used;
    InlineType *use=view->items+view->used++;
    use->type=assemble_type(p,slot,&use->steps,&annotation_bindings);
    ++annotation_plans;
    annotation_parts+=(unsigned)slot->part_count;
    return use->type;
}
