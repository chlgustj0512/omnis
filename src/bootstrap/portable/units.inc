/* Optional dimension contracts for one canonical ONS package. No execution,
   rewriting, or assignment of meaning to a naked literal by its value. */
enum { U_SITES=512, U_BASES=32, U_VARS=256, U_POWER=1024 };
typedef struct {
    Node *node;
    Expr *atom;
    const char *path;
    int powers[U_BASES],seen,variable;
} UnitSite;
typedef Number *Dimension;
typedef struct {
    UnitSite sites[U_SITES],*unknown[U_VARS];
    const char *base[U_BASES];
    Dimension pivot[U_VARS];
    int count,bases,vars,width;
    Number one,zero;
} UnitCheck;
static void unit_limit(void) {
    om_fail("E_UNIT_LIMIT","단위표는 숫자 자리 512개, 추론 256개, 기본 단위 32개, 지수 절댓값 1024까지 지원합니다.");
}
static void unit_unsupported(void) {
    om_fail("E_UNIT_UNSUPPORTED","현재 단위 검사는 정수·분수와 판정·논리, 함수 호출, 조건, 일반 반복을 지원합니다.");
}
static UnitSite *unit_find(UnitCheck *u,const char *id,const char *path) {
    for(int i=0;i<u->count;i++) {
        UnitSite *s=u->sites+i;
        if(equal(s->node->id,id)&&equal(s->path,path)) return s;
    }
    om_fail("E_UNIT_SITE","이 판본에 없는 숫자 자리입니다. %s %s",id,path);
}
static void unit_add(UnitCheck *u,Node *n,Expr *atom,const char *path) {
    if(u->count==U_SITES) unit_limit();
    if(!n->id) om_fail("E_UNIT_SITE","고정 식별자가 필요합니다.");
    u->sites[u->count++]=(UnitSite){.node=n,.atom=atom,.path=path,.variable=-1};
}
static Node *unit_owner(Node *n) {
    while(n && n->parent) n=n->parent;
    if(!n || n->kind!=K_FUNCTION) unit_unsupported();
    return n;
}
static Node *unit_result(Node *fn) {
    if(fn && fn->kind==K_FUNCTION)
        for(Node *p=fn->child;p;p=p->next) if(p->kind==K_OUTPUT) return p;
    unit_unsupported();return NULL;
}
static const char *unit_value(Expr *e) {
    return num_text(integer_atom(e)?item_literal(e):e->value.number);
}
static void unit_syntax(void) {
    om_fail("E_UNIT_SYNTAX","단위표의 각 줄에 식별자, 식 경로, 단위를 적으세요. 예: 원/상자, m*s^-2, 1 또는 ?");
}
/* NFC names with an explicit alphabet. No case folding, implicit conversion
   or dictionary of synonyms. Products and divisions associate to the left. */
static void unit_parse(UnitCheck *u,const char *p,int *powers) {
    if(equal(p,"1")) return;
    int sign=1;
    for(;;) {
        const char *start=p;
        while(*p && *p!='^' && *p!='*' && *p!='/') p++;
        if(p==start || p-start>96) unit_syntax();
        char *name=identifier(om_copy(start,(size_t)(p-start)));
        wchar_t *w=wide(name);
        for(int k=0;w[k];k++) {
            wchar_t c=w[k];
            if(!(('a'<=c&&c<='z')||('A'<=c&&c<='Z')||(0xac00<=c&&c<=0xd7a3)||
                 (k && (c=='_' || ('0'<=c&&c<='9'))))) unit_syntax();
        }
        int i=0;
        while(i<u->bases && !equal(u->base[i],name)) i++;
        if(i==u->bases) {
            if(i==U_BASES) unit_limit();
            u->base[u->bases++]=name;
        }
        int power=1;
        if(*p=='^') {
            p++;
            int negative=*p=='-';
            if(negative) p++;
            if(*p<'1'||*p>'9') unit_syntax();
            power=0;
            while(*p>='0' && *p<='9') {
                power=power*10+(*p++-'0');
                if(power>U_POWER) unit_limit();
            }
            if(negative) power=-power;
        }
        powers[i]+=sign*power;
        if(powers[i]<-U_POWER || powers[i]>U_POWER) unit_limit();
        if(!*p) return;
        if(*p!='*' && *p!='/') unit_syntax();
        sign=*p++=='*'?1:-1;
    }
}
static char *unit_field(char **p) {
    while(space(**p)) (*p)++;
    if(!**p || **p=='#') return NULL;
    char *start=*p;
    while(**p && !space(**p)) (*p)++;
    if(**p) *(*p)++=0;
    return start;
}
static void unit_read(UnitCheck *u,char *p) {
    int header=0;
    while(*p) {
        char *line=p;
        while(*p && *p!='\n') p++;
        if(*p) *p++=0;
        char *a=unit_field(&line);
        if(!a) continue;
        char *b=unit_field(&line);
        char *c=unit_field(&line);
        if(!b || !c || unit_field(&line)) unit_syntax();
        if(!header) {
            if(!equal(a,"omnis-units/1")) unit_syntax();
            if(!equal(b,package_id)||!equal(c,loaded_revision))
                om_fail("E_UNIT_STALE","꾸러미 식별자나 판본이 다릅니다. 현재 원본에서 단위표를 다시 확인하세요.");
            header=1;continue;
        }
        UnitSite *s=unit_find(u,a,b);
        location(s->node);
        if(s->seen++) om_fail("E_UNIT_DUPLICATE","중복된 단위 자리입니다. %s %s",a,b);
        if(equal(c,"?")) {
            if(u->vars==U_VARS) unit_limit();
            s->variable=u->vars;
            u->unknown[u->vars++]=s;
        } else unit_parse(u,c,s->powers);
    }
    if(!header) unit_syntax();
    for(int i=0;i<u->count;i++) if(!u->sites[i].seen) {
        UnitSite *s=u->sites+i;
        location(s->node);
        om_fail("E_UNIT_MISSING","단위표에서 빠진 자리입니다. %s %s",s->node->id,s->path);
    }
    u->width=u->vars+u->bases;
}

/* Dimension vectors have one coefficient per unknown site, followed by
   constant exponents for the named units. Every row is solved over Q with
   Omnis' exact arithmetic. A free variable is never set to zero by default. */
static Dimension unit_blank(UnitCheck *u) {
    Dimension d=om_alloc(sizeof(*d)*(size_t)u->width);
    for(int i=0;i<u->width;i++) d[i]=u->zero;
    return d;
}
static Dimension unit_dimension(UnitCheck *u,Node *n,Expr *e) {
    for(int j=0;j<u->count;j++) {
        UnitSite *s=u->sites+j;
        if(s->node!=n || s->atom!=e) continue;
        Dimension d=unit_blank(u);
        if(s->variable>=0) d[s->variable]=u->one;
        else for(int k=0;k<u->bases;k++) if(s->powers[k]) {
            char v[16];snprintf(v,sizeof(v),"%d",abs(s->powers[k]));
            Number x=num_literal(v);
            d[u->vars+k]=s->powers[k]>0?x:num_neg(x);
        }
        return d;
    }
    om_fail("E_UNIT_SITE","참조한 수의 단위 자리를 찾지 못했습니다.");
}
static void unit_accumulate(UnitCheck *u,Dimension a,Dimension b,Number scale) {
    for(int i=0;i<u->width;i++) if(b[i].sign)
        a[i]=num_binary("+",a[i],num_binary("*",scale,b[i]));
}
static void unit_equal(UnitCheck *u,Dimension a,Dimension b,const char *where) {
    Dimension row=unit_blank(u);
    memcpy(row,a,(size_t)u->width*sizeof(*row));
    unit_accumulate(u,row,b,num_neg(u->one));
    for(int i=0;i<u->vars;i++) if(row[i].sign) {
        Number scale=row[i];
        if(u->pivot[i]) unit_accumulate(u,row,u->pivot[i],num_neg(scale));
        else {
            for(int k=i;k<u->width;k++) if(row[k].sign)
                row[k]=num_binary("/",row[k],scale);
            u->pivot[i]=row;
            return;
        }
    }
    for(int i=u->vars;i<u->width;i++) if(row[i].sign)
        om_fail("E_UNIT_MISMATCH","%s에서 단위가 맞지 않습니다. %s의 지수 차이 %s",where,u->base[i-u->vars],num_text(row[i]));
}
static void unit_solve(UnitCheck *u) {
    for(int i=u->vars-1;i>=0;i--) {
        UnitSite *s=u->unknown[i];
        location(s->node);
        Dimension row=u->pivot[i];
        if(!row) om_fail("E_UNIT_AMBIGUOUS","단위를 하나로 정할 수 없습니다. %s %s의 ? 자리에 단위를 적으세요.",s->node->id,s->path);
        for(int j=i+1;j<u->vars;j++) if(row[j].sign)
            unit_accumulate(u,row,u->pivot[j],num_neg(row[j]));
        for(int k=0;k<u->bases;k++) {
            Number p=num_neg(row[u->vars+k]);
            if(!num_is_integer(p)) om_fail("E_UNIT_FRACTION","%s 자리에서 %s의 지수가 정수가 아닙니다. %s",s->path,u->base[k],num_text(p));
            unsigned v;
            if(!num_bounded_unsigned(p.sign<0?num_neg(p):p,U_POWER,&v)) unit_limit();
            s->powers[k]=p.sign*(int)v;
        }
    }
}
/* The first pass records sites. The second uses resolved declaration
   pointers, including the formal parameter of a reordered named argument. */
static Dimension unit_expression(UnitCheck *u,Node *n,Expr *e,const char *path,int collect) {
    if(!e || (!numeric(e->type)&&!truth_type(e->type))) unit_unsupported();
    if(integer_atom(e) || (e->kind==EX_VALUE && numeric(e->type))) {
        if(collect) {unit_add(u,n,e,path);return NULL;}
        return unit_dimension(u,n,e);
    }
    if(e->kind==EX_VALUE) return NULL;
    if(e->kind==EX_REF) return !collect&&numeric(e->type)?unit_dimension(u,e->ref.declaration,NULL):NULL;
    if(e->kind==EX_CALL) {
        for(int i=0;i<e->argc;i++) {
            Argument *arg=e->arguments+i;
            char label[24];snprintf(label,sizeof(label),".A%d",i+1);
            const char *sub=join_text(path,label,"");
            Dimension a=unit_expression(u,n,arg->value,sub,collect);
            if(a) unit_equal(u,a,unit_dimension(u,arg->site.declaration,NULL),sub);
        }
        return !collect&&numeric(e->type)?unit_dimension(u,unit_result(e->ref.declaration),NULL):NULL;
    }
    if(e->kind!=EX_UNARY && e->kind!=EX_BINARY) unit_unsupported();
    Dimension a=unit_expression(u,n,e->left,join_text(path,".L",""),collect);
    if(e->kind==EX_UNARY) return a;
    Dimension b=unit_expression(u,n,e->right,join_text(path,".R",""),collect);
    if(collect || !a) return NULL;
    if(!b) unit_unsupported();
    if(equal(e->name,"*")||equal(e->name,"/"))
        unit_accumulate(u,a,b,equal(e->name,"*")?u->one:num_neg(u->one));
    else if(equal(e->name,"^")) {
        if(!integer_atom(e->right)) om_fail("E_UNIT_POWER","지수는 식에 직접 적은 정수여야 합니다.");
        Number scale=item_literal(e->right);
        unsigned mag;
        if(!num_bounded_unsigned(scale.sign<0?num_neg(scale):scale,U_POWER,&mag)) unit_limit();
        unit_equal(u,b,unit_blank(u),path);
        Dimension d=unit_blank(u);
        unit_accumulate(u,d,a,scale);
        return d;
    } else {
        unit_equal(u,a,b,path);
        if(!numeric(e->type)) return NULL;
    }
    return a;
}
static void unit_walk(UnitCheck *u,int collect) {
    for(int i=0;i<node_count;i++) {
        Node *n=nodes[i];
        location(n);
        switch(n->kind) {
        case K_INPUT: case K_OUTPUT: case K_VAR: case K_CONST: {
            Type t=n->declared?n->declared:n->expr->type;
            if(!numeric(t)&&!truth_type(t)) unit_unsupported();
            if(collect&&numeric(t)) unit_add(u,n,NULL,"-");
            break;
        }
        case K_LOOP: if(n->mode==LOOP_EACH) unit_unsupported();break;
        case K_FUNCTION: case K_SET: case K_RETURN: case K_IF: case K_THEN:
        case K_ELSE: case K_CALL: case K_BREAK: case K_CONTINUE: break;
        default: unit_unsupported();
        }
        if(!n->expr) continue;
        Dimension v=unit_expression(u,n,n->expr,"$",collect);
        if(!v || n->kind==K_CALL) continue;
        if(n->kind==K_LOOP && n->mode==LOOP_TIMES) unit_equal(u,v,unit_blank(u),"반복 횟수");
        else {
            Node *to=n;
            if(n->kind==K_SET) to=n->target_site.declaration;
            else if(n->kind==K_RETURN) to=unit_result(unit_owner(n));
            else if(n->kind!=K_CONST&&n->kind!=K_VAR) unit_unsupported();
            unit_equal(u,v,unit_dimension(u,to,NULL),kind_names[n->kind]);
        }
    }
}

static void unit_template(UnitCheck *u,const char *file) {
    Buffer b={0};
    append(&b,"omnis-units/1 ");append(&b,package_id);append(&b," ");append(&b,loaded_revision);
    append(&b,"\n# ? = 추론, 1 = 무차원. 예: 상자, 원, 원/상자, m*s^-2\n");
    for(int i=0;i<u->count;i++) {
        UnitSite *s=u->sites+i;
        Node *n=s->node;
        append(&b,n->id);append(&b," ");append(&b,s->path);append(&b," ? # ");
        json_string(&b,unit_owner(n)->name);append(&b," ");append(&b,n->path_text);
        append(&b," ");append(&b,kind_names[n->kind]);
        if(s->atom) {append(&b," = ");append(&b,unit_value(s->atom));}
        else if(n->name) {append(&b," ");json_string(&b,n->name);}
        append(&b,"\n");
    }
    if(b.length>1024*1024) unit_limit();
    save_new_file(file,b.data,0);
}
static Buffer unit_report(UnitCheck *u,const char *digest) {
    Buffer b={0};
    append(&b,"{\"format\":\"omnis-units/1\",\"package\":");json_string(&b,package_id);
    append(&b,",\"revision\":");json_string(&b,loaded_revision);
    append(&b,",\"contract\":");json_string(&b,digest);
    append(&b,",\"inferred\":");integer_text(&b,u->vars);
    append(&b,",\"sites\":[");
    for(int i=0;i<u->count;i++) {
        UnitSite *s=u->sites+i;
        Node *n=s->node;
        if(i) append(&b,",");
        append(&b,"{\"node\":");json_string(&b,n->id);
        append(&b,",\"path\":");json_string(&b,s->path);
        append(&b,",\"function\":");json_string(&b,unit_owner(n)->name);
        append(&b,",\"kind\":");json_string(&b,kind_names[n->kind]);
        if(s->atom) {append(&b,",\"value\":");json_string(&b,unit_value(s->atom));}
        else if(n->name) {append(&b,",\"name\":");json_string(&b,n->name);}
        append(&b,",\"inferred\":");append(&b,s->variable>=0?"true":"false");
        append(&b,",\"powers\":{");
        int any=0;
        for(int k=0;k<u->bases;k++) if(s->powers[k]) {
            if(any++) append(&b,",");
            json_string(&b,u->base[k]);append(&b,":");integer_text(&b,s->powers[k]);
        }
        append(&b,"}}");
    }
    append(&b,"]}");
    return b;
}
static int portable_units(int argc,wchar_t **argv) {
    int make=argc==5 && !wcscmp(argv[3],L"--template");
    if(argc<5 || (!make && wcscmp(argv[3],L"--check")))
        om_fail("E_ARGUMENT","omnis units 원본.ons --template 새단위표 | --check 단위표 [--expect-unit 문장ID 식경로 단위] [--out 새파일.obc]");
    const char *path=utf8(argv[2]),*file=utf8(argv[4]),*out=NULL;
    int expect=0;
    for(int i=5;i<argc;i++) {
        if(!wcscmp(argv[i],L"--out")&&!out&&i+1<argc) out=utf8(argv[++i]);
        else if(!wcscmp(argv[i],L"--expect-unit")&&!expect&&i+3<argc) {expect=i+1;i+=3;}
        else om_fail("E_ARGUMENT","단위 검사 옵션을 확인하세요.");
    }
    open_standalone_checker(NULL,NULL);
    prepare_commands=keep_expression;
    int packed=0;
    char *source=standalone_source(path,&packed,NULL,0,NULL);
    if(!packed||!package_id||!loaded_revision)
        om_fail("E_UNIT_PACKAGE","고정 식별자와 판본이 있는 정규 .ons 꾸러미가 필요합니다.");
    /* The OBC header records the compiler's original evaluation cost.
       Bound the optional pass separately and discard its scratch arena. */
    Allocation *base=allocations;
    size_t bytes=allocated;
    unsigned long compiler_steps=steps;
    int bom=source_has_bom;
    steps=0;
    UnitCheck *u=om_alloc(sizeof(*u));
    u->one=num_literal("1");u->zero=num_literal("0");
    unit_walk(u,1);
    if(make) {unit_template(u,file);return 0;}
    tool_document_location(file);
    char *raw=read_source(file);
    const char *digest=revision_hash(raw,strlen(raw));
    unit_read(u,raw);
    unit_walk(u,0);
    unit_solve(u);
    if(expect) {
        UnitSite *s=unit_find(u,utf8(argv[expect]),utf8(argv[expect+1]));
        location(s->node);
        int powers[U_BASES]={0};
        unit_parse(u,utf8(argv[expect+2]),powers);
        if(memcmp(powers,s->powers,sizeof(powers)))
            om_fail("E_UNIT_EXPECT","지정한 자리 %s %s의 단위가 요청한 %s와 다릅니다.",s->node->id,s->path,utf8(argv[expect+2]));
    }
    Buffer report=unit_report(u,digest);
    tool_document_location(path);
    report.data=retain_text(base,bytes,report.data);
    source_has_bom=bom;
    steps=compiler_steps;
    if(out) {
        Buffer image=verified_image(source,path);
        publish_bytes(out,image.data,(DWORD)image.length,0,0);
    }
    if(puts(report.data)==EOF || fflush(stdout)) om_fail("E_IO","단위 검사 결과를 출력할 수 없습니다.");
    return 0;
}
