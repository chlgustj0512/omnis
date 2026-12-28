/* Read the actual return value before rendering. Each selected field keeps
   its exact runtime type; wrappers crossed on the way are part of the reply. */
static void result_tree_node(Buffer *out,Buffer *scalar,Value value,int package,int depth) {
    if(depth>128) om_fail("E_RESOURCE","구조화한 반환값의 중첩 한도를 넘었습니다.");
    Type t=value.type; Family family=types[t].family;
    /* render_value charges a step for each scalar it prints. Charge the
       remaining cases here so walking this tree costs one step per node. */
    int opaque=channel_end(family)||family==F_TASK||family==F_FILE_SOURCE||
               family==F_FILE_READER||family==F_FILE_RECEIVER||family==F_ISSUE;
#ifdef OMNIS_ROW_REVIEW
    if(row_observing&&opaque) om_fail("E_ROWS_REVIEW","확인할 수 없는 상태가 포함됩니다.");
    if(t==TY_TEXT) ROW_TOUCH(value,'V');
#endif
#ifdef OMNIS_TASK_REVIEW
    if(review_links&&opaque) review_link(value);
#endif
    if(sequence_type(t)||family==F_RECORD||matchable(t)||opaque||t==TY_TEXT) om_tick();
    append(out,"{\"type\":");
    if(package) write_type(out,t);
    else json_string(out,types[t].spelling);
#ifdef OMNIS_TASK_REVIEW
    if(task_review && t>=FIRST_COMPOUND) review_type(out,t);
#endif
    if(sequence_type(t)) {
        append(out,family==F_ARRAY?",\"array\":[":",\"list\":[");
        for(unsigned k=0;k<value.length;++k) {
            if(k) append(out,",");
            result_tree_node(out,scalar,list_item(value,k),package,depth+1);
        }
        append(out,"]");
    } else if(family==F_RECORD) {
        append(out,",\"fields\":{");
        for(Node *f=record_decls[t]->child;f;f=f->next) {
            if(f!=record_decls[t]->child) append(out,",");
            json_string(out,f->name); append(out,":");
#ifdef OM_INLINE_RECORDS
            result_tree_node(out,scalar,record_value_at(value,f->slot),package,depth+1);
#else
            result_tree_node(out,scalar,value.storage->items[f->slot],package,depth+1);
#endif
        }
        append(out,"}");
    } else if(matchable(t)) {
        append(out,",\"tag\":"); json_string(out,variants[value.tag].word);
        if(value.inline_type||value.payload) {
            append(out,",\"payload\":"); result_tree_node(out,scalar,unwrap(value),package,depth+1);
        }
    } else if(opaque) {
        /* A rendered handle name cannot prove identity across executions. */
        append(out,",\"opaque\":true");
    } else {
        append(out,",\"value\":");
        if(t==TY_TEXT) json_string(out,value.text);
        else {
            scalar->length=0; render_value(scalar,value,0); json_string(out,scalar->data);
        }
    }
    append(out,"}");
}
static void print_result_tree(Value value,const char *hash,int package) {
    Buffer tree={0},scalar={0}; result_tree_node(&tree,&scalar,value,package,0);
    printf("{\"format\":\"omnis-result-tree/1\",\"artifactSha256\":\"%s\",",hash);
    if(package) printf("\"packageRevision\":\"%s\",",loaded_revision);
    printf("\"root\":%s}\n",tree.data);
}
static unsigned result_position(const char *key,unsigned length,unsigned first) {
    unsigned pos=0;
    if(!*key) om_fail("E_VIEW","빈 순번은 사용할 수 없습니다.");
    for(const char *p=key;*p;++p) {
        if(!digit(*p)||pos>UINT_MAX/10||(pos==UINT_MAX/10&&(unsigned)(*p-'0')>UINT_MAX%10))
            om_fail("E_VIEW","순번은 %u부터 세는 정수로 적으세요.",first);
        pos=pos*10+(unsigned)(*p-'0');
    }
    if(pos<first||pos-first>=length) om_fail("E_VIEW","해당 모음에 그 순번이 없습니다 (길이 %u).",length);
    return pos-first;
}
static void print_result_member(Value value,char **argv,int options,int argc,const char *hash,int package) {
    Buffer path={0},out={0};
    append(&path,"[");
    for(int j=options;j<argc;j+=2) if(equal(argv[j],"--member")) {
        const char *key=argv[j+1];
        if(path.length>1) append(&path,",");
        append(&path,"{\"member\":"); json_string(&path,key); append(&path,",\"through\":[");
        int count=0;
        while(matchable(value.type)) {
            if(!value.inline_type&&!value.payload)
                om_fail("E_VIEW","%s에는 선택할 하위 칸이 없습니다.",variants[value.tag].korean);
            if(count++) append(&path,",");
            json_string(&path,variants[value.tag].word);
            value=unwrap(value);
        }
        append(&path,"]}");
        unsigned slot;
        if(sequence_type(value.type)) slot=result_position(key,value.length,types[value.type].family==F_LIST);
        else if(types[value.type].family==F_RECORD) {
            const char *name=identifier(key);
            Node *field=record_decls[value.type]->child;
            while(field&&!equal(name,field->name)) field=field->next;
            if(!field) om_fail("E_VIEW","묶음에서 요청한 칸을 찾을 수 없습니다: %s",name);
            slot=(unsigned)field->slot;
        } else om_fail("E_VIEW","%s 값에는 요청한 하위 칸이 없습니다.",types[value.type].spelling);
        value=list_item(value,slot);
    }
    append(&path,"]");
    render_value(&out,value,0);
    printf("{\"format\":\"omnis-result-member/1\",\"artifactSha256\":\"%s\",",hash);
    if(package) printf("\"packageRevision\":\"%s\",",loaded_revision);
    printf("\"path\":%s,\"type\":",path.data);
    print_core_string(types[value.type].spelling);
    fputs(",\"value\":",stdout); print_core_string(out.data?out.data:""); puts("}");
}
