/* Bind relocatable instructions from the Omnis statement compiler to checked
   sites. A label number is private to this occurrence of a statement. */
typedef struct { Node *leaf; Type type; int right; } FlowCase;
typedef struct {
    FlowCase *cases;
    int count;
} FlowTree;
typedef struct FlowScope FlowScope;
struct FlowScope {
    Node *node;
    int *labels,label_count,iterator;
    FlowTree tree;
    FlowScope *outer;
};
#ifdef OMNIS_SOURCE_COMPILER
typedef PlanCommand FlowProgram;
static FlowProgram **flow_programs[PLAN_PAGES];
#else
typedef Json FlowProgram;
static FlowProgram *flow_programs[MAX_NODES];
#define OM_PLAN_AT(table,index) ((table)[index])
#endif

static int case_size(CaseTree *tree) {
    return tree->branch?1:1+case_size(tree->side[0])+case_size(tree->side[1]);
}
static void index_cases(FlowTree *index,CaseTree *tree,Type type) {
    FlowCase *here=&index->cases[++index->count];
    here->type=type; here->leaf=tree->branch;
    if(tree->branch) { here->right=tree->branch->name?-1:0; return; }
    index_cases(index,tree->side[0],types[type].first);
    here->right=index->count+1;
    index_cases(index,tree->side[1],types[type].second);
}
static FlowTree checked_cases(Node *n) {
    FlowTree tree={0};
    if(n->kind==K_MATCH) {
        tree.cases=om_alloc((size_t)(1+case_size(n->cases))*sizeof(FlowCase));
        index_cases(&tree,n->cases,n->expr->type);
    }
    return tree;
}
static int arm_index(Node *b) {
    return b->kind==K_ELSE?1:b->kind==K_THEN?2:3;
}
static const char *flow_form(Node *n) {
    switch(n->kind) {
        case K_VAR: case K_CONST: case K_SET: return "store";
        case K_CALL: return "drop";
        case K_RETURN: return "return";
        case K_BREAK: return "break";
        case K_CONTINUE: return "continue";
        case K_LOOP: return loop_modes[n->mode];
        case K_MATCH: return "match";
        case K_IF: return "if";
        default: return NULL;
    }
}
#ifndef OMNIS_SOURCE_COMPILER
static int print_flow_sites(void) {
    for(int k=0;k<node_count;++k) {
        Node *n=nodes[k];
        const char *form=flow_form(n);
        if(!form) continue;
        printf("[%d,\"%s\",[",n->document_index,form);
        if(n->kind==K_IF) {
            for(Node *b=n->child;b;b=b->next)
                printf("%s%d",b!=n->child?",":"",arm_index(b));
        } else if(n->kind==K_MATCH) {
            FlowTree tree=checked_cases(n);
            for(int i=1;i<=tree.count;++i) printf("%s%d",i>1?",":"",tree.cases[i].right);
        }
        puts("]]");
    }
    return fflush(stdout)==EOF;
}
static int flow_index(Json *v,int limit) {
    require_plan(v && v->kind=='i');
    long i=strtol(v->start,NULL,10);
    require_plan(i>=0 && i<limit);
    return (int)i;
}
static void read_flow_programs(Json *templates,Json *bindings) {
    require_plan(templates->kind=='[' && templates->count<=node_count && bindings->kind=='[');
    FlowProgram **by_index=om_alloc((size_t)(1+templates->count)*sizeof(*by_index));
    int i=0;
    for(Json *t=templates->child;t;t=t->next) {
        require_plan(t->kind=='[' && t->count>0);
        by_index[i++]=t;
    }
    for(Json *b=bindings->child;b;b=b->next) {
        require_plan(b->kind=='[' && b->count==2);
        int site=flow_index(b->child,node_count);
        require_plan(!OM_PLAN_AT(flow_programs,site));
        OM_PLAN_AT(flow_programs,site)=by_index[flow_index(b->child->next,templates->count)];
    }
}
#endif
static int local_label(CoreFunction *f,FlowScope *s,int number) {
    require_plan(number>=0 && number<s->label_count);
    if(s->labels[number]<0) s->labels[number]=core_label(f);
    return s->labels[number];
}
static void bind_body(CoreFunction *f,Node *n,FlowScope *outer);
static void bind_flow(CoreFunction *f,FlowScope *s,const char *op,const int *args,int count) {
    Node *n=s->node;
    if(equal(op,"tick") && !count) core_emit(f,n,n->line,IR_TICK,0,0,0,0);
    else if(equal(op,"expr") && !count && n->expr) lower_expr(f,n,n->expr);
    else if(equal(op,"store") && !count && (n->kind==K_CONST||n->kind==K_VAR||n->kind==K_SET))
        core_emit(f,n,n->line,IR_STORE,f->locals[n->slot],n->slot,0,0);
    else if(equal(op,"return") && !count && n->kind==K_RETURN)
        core_emit(f,n,n->expr->line,IR_RETURN,f->result,0,0,0);
    else if(equal(op,"drop") && !count && n->kind==K_CALL) core_emit(f,n,n->line,IR_DROP,0,0,0,0);
    else if(equal(op,"mark") && count==1) core_mark(f,local_label(f,s,args[0]));
    else if(equal(op,"jump") && count==1) core_emit(f,n,n->line,IR_JUMP,0,local_label(f,s,args[0]),0,0);
    else if(equal(op,"outer.jump") && count==1 && (n->kind==K_BREAK||n->kind==K_CONTINUE)) {
        FlowScope *loop=s->outer;
        while(loop && loop->node!=n->target_site.declaration) loop=loop->outer;
        require_plan(loop && args[0]<=1);
        core_emit(f,n,n->line,IR_JUMP,0,local_label(f,loop,args[0]),0,0);
    } else if(equal(op,"branch") && count==3 && (n->kind==K_IF||(n->kind==K_LOOP && n->mode==LOOP_WHILE))) {
        int no=local_label(f,s,args[0]),yes=local_label(f,s,args[1]),unknown=local_label(f,s,args[2]);
        core_emit(f,n,n->line,IR_BRANCH,n->expr->type,no,yes,unknown);
    } else if(equal(op,"arm.body") && count==1 && n->kind==K_IF) {
        Node *arm=n->child;
        while(arm && arm_index(arm)!=args[0]) arm=arm->next;
        require_plan(arm!=NULL); bind_body(f,arm->child,s);
    } else if(equal(op,"body") && !count && n->kind==K_LOOP) bind_body(f,n->child,s);
    else if(equal(op,"iter.init") && !count && n->kind==K_LOOP && (n->mode==LOOP_EACH||n->mode==LOOP_TIMES)) {
        require_plan(s->iterator<0); s->iterator=f->iterators++;
        core_emit(f,n,n->expr->line,IR_ITER_INIT,n->expr->type,s->iterator,0,0);
    } else if((equal(op,"iter.bind")||equal(op,"iter.next")) && count==1 && s->iterator>=0) {
        int bind=equal(op,"iter.bind");
        require_plan(bind==(n->mode==LOOP_EACH));
        core_emit(f,n,n->line,IR_ITER_NEXT,n->expr->type,s->iterator,bind?n->slot:-1,local_label(f,s,args[0]));
    } else if(n->kind==K_MATCH && count>=1 && args[0]>0 && args[0]<=s->tree.count) {
        FlowCase part=s->tree.cases[args[0]];
        Node *b=part.leaf;
        if(equal(op,"tag.branch") && count==3 && !b) {
            int left=local_label(f,s,args[1]),right=local_label(f,s,args[2]);
            core_emit(f,n,n->line,IR_TAG_BRANCH,part.type,left,right,0);
        } else if(equal(op,"case.store") && count==1 && b && b->name) {
            f->locals[b->slot]=b->binding_type;
            core_emit(f,b,b->line,IR_STORE,b->binding_type,b->slot,0,0);
        } else if(equal(op,"case.drop") && count==1 && b && !b->name) core_emit(f,b,b->line,IR_DROP,0,0,0,0);
        else if(equal(op,"case.body") && count==1 && b) bind_body(f,b->child,s);
        else require_plan(0);
    } else require_plan(0);
}
static void bind_body(CoreFunction *f,Node *n,FlowScope *outer) {
    for(;n;n=n->next) {
        location(n);
        FlowProgram *program=OM_PLAN_AT(flow_programs,n->document_index);
        require_plan(program!=NULL);
        FlowScope s={.node=n,.outer=outer,.iterator=-1,.tree=checked_cases(n)};
        s.label_count=s.tree.count?s.tree.count+1:4;
        s.labels=om_alloc((size_t)s.label_count*sizeof(int));
        for(int i=0;i<s.label_count;++i) s.labels[i]=-1;
        if(n->binding_type) f->locals[n->slot]=n->binding_type;
#ifdef OMNIS_SOURCE_COMPILER
        for(const PlanCommand *row=program;row;row=row->next) {
            location(n);
            require_plan(!row->word && row->count<=3);
            for(int i=0;i<row->count;++i)
                require_plan(row->indices[i]>=0 && row->indices[i]<2*MAX_NODES+4);
            bind_flow(f,&s,row->op,row->indices,row->count);
        }
#else
        for(Json *row=program->child;row;row=row->next) {
            location(n);
            require_plan(row->kind=='[' && row->count>=1 && row->count<=4);
            int args[3]={0},count=0;
            for(Json *v=row->child->next;v;v=v->next) args[count++]=flow_index(v,2*MAX_NODES+4);
            bind_flow(f,&s,string_value(row->child),args,count);
        }
#endif
    }
}
static void lower_omnis_body(CoreFunction *f,Node *n) { bind_body(f,n,NULL); }
