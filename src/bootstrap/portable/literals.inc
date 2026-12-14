/* A literal belongs to one checked ONS statement. Ordinals are local to a
   session. Paths are structural breadcrumbs, never offsets in printed text
   or optimized bytecode. Do not follow a reference into another statement. */
typedef struct { Expr *atom; const char *path; } LiteralEntry;
typedef struct { LiteralEntry *entry; unsigned count,capacity; } LiteralTable;

static void literal_walk(LiteralTable *t,Expr *e,Buffer *path,const char *edge) {
    if(!e) return;
    size_t base=path->length;
    append(path,edge);
    if(integer_atom(e)) {
        /* A single sign attached directly to an integer is part of that
           number. Do not count its unsigned magnitude a second time. */
        if(t->count==t->capacity) {
            unsigned cap=t->capacity?2*t->capacity:4;
            LiteralEntry *rows=om_alloc((size_t)cap*sizeof(*rows));
            if(t->count) memcpy(rows,t->entry,t->count*sizeof(*rows));
            t->entry=rows;t->capacity=cap;
        }
        t->entry[t->count++]=(LiteralEntry){e,om_copy(path->data,path->length)};
    } else {
        literal_walk(t,e->left,path,".L");
        literal_walk(t,e->right,path,".R");
        char part[24];
        for(int k=0;k<e->argc;++k) {
            snprintf(part,sizeof(part),".A%d",k+1);
            literal_walk(t,e->arguments[k].value,path,part);
        }
        unsigned index=0;
        for(Expr *v=e->elements;v;v=v->next_element) {
            snprintf(part,sizeof(part),".I%u",++index);
            literal_walk(t,v,path,part);
        }
    }
    path->length=base;path->data[base]=0;
}
static LiteralTable *literal_index(Node *n) {
    LiteralTable table={0};
    Buffer path={0};
    literal_walk(&table,n->expr,&path,"$");
    if(!table.count) return NULL;
    LiteralTable *result=om_alloc(sizeof(*result));
    *result=table;
    return result;
}
static OmItemFact literal_facts(LiteralTable *t,unsigned site,Number old,Number value,unsigned want) {
    OmItemFact r={.site=site,.want=want,.same=!num_compare(old,value),.size=t->count};
    for(unsigned i=0;i<t->count;++i)
        if((!want||want==i+1)&&!num_compare(item_literal(t->entry[i].atom),old)) {
            ++r.hits;r.chosen=i+1;
        }
    return r;
}
static void literal_page(Buffer *b,LiteralTable *t,unsigned start,unsigned count) {
    unsigned first=start-1,last=t->count-first<count?t->count:first+count;
    append(b,",\"values\":[");
    for(unsigned i=first;i<last;++i) {
        if(i!=first) append(b,",");
        json_string(b,num_text(item_literal(t->entry[i].atom)));
    }
    append(b,"],\"paths\":[");
    for(unsigned i=first;i<last;++i) {
        if(i!=first) append(b,",");
        json_string(b,t->entry[i].path);
    }
    append(b,"]");
}
/* Resolve on fresh package state, not on linked pointers. A caller may use
   multiple aliases and the same names, paths or values in different units. */
static Expr *literal_target(Node *target,LiteralTable *original,LiteralTable **fresh,
                            unsigned position,Number before) {
    if(!*fresh) *fresh=literal_index(target);
    LiteralTable *t=*fresh;
    if(!t||t->count!=original->count||!position||position>t->count)
        om_fail("E_PRIOR","정규 패키지의 정수 위치 목록이 달라졌습니다.");
    LiteralEntry x=t->entry[position-1];
    if(!equal(x.path,original->entry[position-1].path)||num_compare(item_literal(x.atom),before))
        om_fail("E_PRIOR","정규 패키지에서 정수 위치와 기존 값이 일치하지 않습니다.");
    return x.atom;
}
