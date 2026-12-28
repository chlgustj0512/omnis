/* Values are private to this VM. Cross the boundary with a compact, immutable
   copy of code points. Do not keep the VM heap alive across statements. */
static const char *const word_labels[]={"end","name","number","string","quoted","punct","bits"};

static int emits_types;
int om_types_available(void) { return emits_types; }
int om_annotations_available(void) { return annotations_fn>=0; }
static void check_field_reader(Type header,Type error) {
    /* An explicitly selected older generator may predate field reading. */
    fields_fn=annotations_fn=tree_fn=-1; emits_types=0;
    for(int i=0;i<function_count;++i) {
        Node *n=functions[i].node;
        if(n->unit || !n->module || !equal(n->module,"글자분석") || !equal(n->name,"속성읽기")) continue;
        fields_fn=find_callable("글자분석::속성읽기");
        Function *fn=functions+fields_fn;
        require_generator(fn->params==1 && fn->inputs[0]->declared==header &&
                          types[fn->result].family==F_RESULT && types[fn->result].second==error);
        Type list=types[fn->result].first;
        require_generator(types[list].family==F_LIST);
        Type slot=types[list].first;
        int width=core_records[slot].count;
        require_generator(width==4 || width==5);
        Type extra=width==5?core_records[slot].fields[4]:TY_NONE;
        record_layout(slot,width,(const char*[]){"key","label","first","after","typeNodes"},
                      (Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER,TY_INTEGER,extra});
        if(width==5) {
            require_generator(types[extra].family==F_OPTION && types[types[extra].first].family==F_LIST);
            Type node=types[types[extra].first].first;
            record_layout(node,7,(const char*[]){"kind","op","first","last","mark","idToken","children"},
                          (Type[]){TY_TEXT,TY_TEXT,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,
                                   compound_type(F_LIST,TY_INTEGER,0)});
            emits_types=1;
            for(int j=0;j<function_count;++j) {
                Node *entry=functions[j].node;
                if(entry->unit || !entry->module || !equal(entry->module,"글자분석") || !equal(entry->name,"식안형식")) continue;
                annotations_fn=find_callable("글자분석::식안형식");
                Function *a=functions+annotations_fn;
                require_generator(a->params==1 && a->inputs[0]->declared==core_records[header].fields[2] &&
                                  types[a->result].family==F_RESULT && types[a->result].second==error);
                Type analysis=types[a->result].first;
                record_layout(analysis,2,(const char*[]){"groups","tree"},NULL);
                Type groups=core_records[analysis].fields[0],tree=core_records[analysis].fields[1];
                require_generator(types[groups].family==F_LIST && types[groups].first==types[extra].first);
                record_layout(tree,3,(const char*[]){"root","nodes","tokens"},
                              (Type[]){TY_INTEGER,types[extra].first,core_records[header].fields[2]});
                tree_fn=find_callable("글자분석::식명령생성");
                Function *lower=functions+tree_fn;
                Type commands=core_records[types[functions[plan_fn].result].first].fields[0];
                require_generator(lower->params==1 && lower->inputs[0]->declared==tree &&
                                  types[lower->result].family==F_RESULT && types[lower->result].second==error &&
                                  types[lower->result].first==commands);
                break;
            }
        }
        break;
    }
}
static void check_reader(Type state,Type error) {
    finish_fn=find_callable("글자분석::완료");
    Function *end=functions+finish_fn;
    require_generator(end->params==1 && end->inputs[0]->declared==state &&
                      types[end->result].family==F_RESULT && types[end->result].second==error);
    Type header=types[end->result].first;
    record_layout(header,4,(const char*[]){"kind","end","tokens","declared"},NULL);
    check_field_reader(header,error);
    word_list=core_records[header].fields[2];
    Type declared=core_records[header].fields[3];
    require_generator(core_records[header].fields[0]==TY_TEXT && core_records[header].fields[1]==TY_INTEGER &&
                      types[word_list].family==F_LIST && types[declared].family==F_OPTION);
    word_type=types[word_list].first;
    point_list=compound_type(F_LIST,TY_INTEGER,0);
    record_layout(word_type,5,(const char*[]){"kind","begin","end","line","spelling"},
                  (Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER,TY_INTEGER,point_list});
    record_layout(types[declared].first,3,(const char*[]){"begin","end","spelling"},
                  (Type[]){TY_INTEGER,TY_INTEGER,point_list});
    int width=core_records[state].count;
    require_generator(width==7 || width==8 || width==9);
    record_layout(state,width,(const char*[]){"tokens","pending","offset","firstLine","nextLine","quote","escaped","prefix","checkedExpression"},
                  (Type[]){word_list,point_list,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_BOOLEAN,
                           compound_type(F_OPTION,word_type,0),compound_type(F_OPTION,word_list,0)});
}
static Value read_statement(const char *text,size_t bytes,Value *args) {
    args[0]=fold_call(start_fn,NULL);
    for(size_t pos=0;pos<bytes;) {
        size_t n=bytes-pos;
        if(n>FOLD_CHUNK_BYTES) n=FOLD_CHUNK_BYTES;
        args[1]=(Value){.type=chunk_type,.text=text+pos,.length=(unsigned)n};
        Value answer=fold_call(update_fn,args);
        if(answer.tag==V_ERR) return answer;
        require_generator(answer.tag==V_OK);
        args[0]=unwrap(answer);
        pos+=n;
    }
    return (Value){0};
}
static void copy_spelling(OmWord *out,Value list,void *(*allocate)(size_t)) {
    require_generator(out->end>out->begin && list.length<=4u*(unsigned)(out->end-out->begin));
    out->count=(int)list.length;
    out->points=list.length?allocate(list.length*sizeof(unsigned)):NULL;
    for(unsigned i=0;i<list.length;++i) {
        unsigned cp=(unsigned)generator_index(list_item(list,i),0x10ffff);
        require_generator(cp && (cp<0xd800 || cp>0xdfff));
        out->points[i]=cp;
    }
}
static void copy_words(OmScan *out,Value header,void *(*allocate)(size_t)) {
    Value *fields=header.storage->items,list=fields[2],declared=fields[3];
    require_generator(strlen(fields[0].text)<sizeof(out->kind) && list.length && list.length<MAX_TOKENS);
    strcpy(out->kind,fields[0].text);
    out->kind_end=generator_index(fields[1],out->bytes);
    out->count=(int)list.length;
    out->words=allocate(list.length*sizeof(*out->words));
    for(int i=0;i<out->count;++i) {
        Value *f=generator_object(list,i).storage->items;
        OmWord *w=&out->words[i];
        int k=OM_WORD_NAME;
        while(k<=OM_WORD_BITS && !equal(word_labels[k],f[0].text)) ++k;
        require_generator(k<=OM_WORD_BITS);
        w->kind=k;
        w->begin=generator_index(f[1],out->bytes);
        w->end=generator_index(f[2],out->bytes);
        w->line=generator_index(f[3],out->bytes+1);
        require_generator(w->line>0 && (i?w->begin>=out->words[i-1].end:!w->begin));
        copy_spelling(w,f[4],allocate);
    }
    if(declared.tag==V_SOME) {
        Value *f=unwrap(declared).storage->items;
        out->declared.begin=generator_index(f[0],out->bytes);
        out->declared.end=generator_index(f[1],out->bytes);
        copy_spelling(&out->declared,f[2],allocate);
        require_generator(out->declared.count>0);
    } else require_generator(declared.tag==V_NONE);
}
static void copy_type_parts(OmField *slot,Value nodes,void *(*allocate)(size_t)) {
    require_generator(nodes.length>0 && nodes.length<=(unsigned)(slot->after-slot->first));
    slot->part_count=(int)nodes.length;
    slot->parts=allocate(nodes.length*sizeof(*slot->parts));
    for(int i=0;i<slot->part_count;++i) {
        Value *f=generator_object(nodes,i).storage->items;
        OmTypePart *p=slot->parts+i;
        const char *op=f[1].text;
        require_generator(*op && strlen(op)<sizeof(p->op));
        require_generator(equal(f[0].text,equal(op,"size")?"size":equal(op,"record")?"type-name":"type"));
        strcpy(p->op,op);
        p->first=generator_index(f[2],slot->after)-1;
        p->after=generator_index(f[3],slot->after);
        p->mark=generator_index(f[4],slot->after)-1;
        p->id=generator_index(f[5],slot->after)-1;
        require_generator(p->first>=slot->first && p->mark>=p->first && p->mark<p->after &&
                          (p->id<0 || (p->id==p->after-1 && p->id==p->mark+2 && equal(op,"record"))));
        require_generator(f[6].length<=2);
        p->arity=(int)f[6].length;
        for(int k=0;k<p->arity;++k) {
            int index=generator_index(list_item(f[6],k),(unsigned)i);
            require_generator(index>0);
            p->child[k]=index-1;
        }
    }
}
static void copy_fields(OmScan *out,Value list,void *(*allocate)(size_t)) {
    require_generator(list.length<=12);
    out->has_fields=1;
    out->field_count=(int)list.length;
    out->fields=list.length?allocate(list.length*sizeof(*out->fields)):NULL;
    for(int i=0;i<out->field_count;++i) {
        Value *f=generator_object(list,i).storage->items;
        OmField *slot=out->fields+i;
        require_generator(*f[0].text && strlen(f[0].text)<sizeof(slot->key));
        strcpy(slot->key,f[0].text);
        slot->label=generator_index(f[1],out->count)-1;
        slot->first=generator_index(f[2],out->count)-1;
        slot->after=generator_index(f[3],out->count+1)-1;
        require_generator(slot->label>=0 && slot->label<=slot->first && slot->first<slot->after &&
                          (!i || slot->label==out->fields[i-1].after));
        slot->parts=NULL; slot->part_count=0;
        if(emits_types) {
            if(f[4].tag==V_SOME) copy_type_parts(slot,unwrap(f[4]),allocate);
            else require_generator(f[4].tag==V_NONE);
        }
    }
}
static Value word_array(Type type,unsigned n);
/* All expression annotations have a literal '<' and '>' in the token stream.
   A comparison can have both too. Only the Omnis expression parser decides. */
static Value inline_groups(OmScan *out,Value *args,void *(*allocate)(size_t),OmCommandSink prepare) {
    for(int i=0;i<out->field_count;++i) {
        OmField *f=out->fields+i;
        if(!equal(f->key,"value") && !equal(f->key,"items") && !equal(f->key,"count") && !equal(f->key,"test")) continue;
        int opened=0,closed=0;
        for(int j=f->first;j<f->after;++j) {
            OmWord *w=out->words+j;
            if(w->kind==OM_WORD_PUNCT && w->count==1) {
                if(w->points[0]=='<') opened=1;
                if(opened && w->points[0]=='>') { closed=1; break; }
            }
        }
        if(!closed) continue;
        Value tokens=args[1].storage->items[2];
        int length=f->after-f->first;
        args[2]=word_array(word_list,(unsigned)length);
#ifdef OMNIS_PAGED_LISTS
        for(int k=0;k<length;++k) args[2].storage->items[k]=generator_object(tokens,(unsigned)(f->first+k));
#else
        memcpy(args[2].storage->items,tokens.storage->items+f->first,(size_t)length*sizeof(Value));
#endif
        Value response=fold_call(annotations_fn,args+2);
        if(response.tag==V_ERR) return response;
        require_generator(response.tag==V_OK);
        Value analysis=unwrap(response);
        Value groups=analysis.storage->items[0];
        require_generator(groups.length<=(unsigned)length && !out->annotation_count);
        out->annotation_count=(int)groups.length;
        if(groups.length) out->annotations=allocate(groups.length*sizeof(*out->annotations));
        int previous=f->first;
        for(int j=0;j<out->annotation_count;++j) {
            OmField *group=out->annotations+j;
            *group=(OmField){.after=length};
            copy_type_parts(group,generator_object(groups,j),allocate);
            for(int k=0;k<group->part_count;++k) {
                OmTypePart *part=group->parts+k;
                part->first+=f->first; part->after+=f->first; part->mark+=f->first;
                if(part->id>=0) part->id+=f->first;
            }
            OmTypePart *root=group->parts+group->part_count-1;
            group->first=root->first; group->after=root->after;
            require_generator(group->first>=previous && group->after<=f->after);
            previous=group->after;
        }
        /* The next VM call can collect the old heap. Keep the tree rooted
           while generating relocatable, still unbound commands. */
        if(prepare) {
            args[2]=analysis.storage->items[1];
            Value lowered=fold_call(tree_fn,args+2);
            if(lowered.tag==V_ERR) return lowered;
            require_generator(lowered.tag==V_OK && unwrap(lowered).length>0);
            send_commands(unwrap(lowered),1,prepare,out);
        }
    }
    return (Value){0};
}
#if defined(OMNIS_PORTABLE) && !defined(OMNIS_STREAM_ONLY)
static Value word_integer(unsigned n);
#endif
static Value finish_statement(const char *text,int bytes,Value *args) {
#if defined(OMNIS_PORTABLE) && !defined(OMNIS_STREAM_ONLY)
    /* The enclosing source reader has already supplied one complete row.
       No boundary search or pending string continuation is required. Keep
       byte offsets relative to zero and the initial line equal to one.
       The original Omnis finalizer still owns every token and spelling. */
    if(builtin_rows && bytes>0 && bytes<FOLD_CHUNK_BYTES &&
       !memchr(text,'\n',(size_t)bytes) && !memchr(text,'\r',(size_t)bytes)) {
        args[0]=fold_call(start_fn,NULL);
        Value pending=word_array(point_list,(unsigned)bytes);
        for(int i=0;i<bytes;++i) pending.storage->items[i]=word_integer((unsigned char)text[i]);
        args[0].storage->items[1]=pending;
        Value done=fold_call(finish_fn,args);
        if(done.tag==V_OK) { ++direct_rows; return done; }
        /* Preserve the streaming reader's first diagnostic and location. */
        args[0]=(Value){0};
        release_since(gc_base,gc_base_bytes);
    }
#endif
    Value answer=read_statement(text,(size_t)bytes,args);
    return answer.tag==V_ERR?answer:fold_call(finish_fn,args);
}
int om_scan_planned(const char *text,int bytes,OmScan *out,void *(*allocate)(size_t),OmCommandSink prepare) {
    require_generator(bytes>=0 && bytes<=(int)ONS_LIMIT);
    *out=(OmScan){.bytes=bytes};
    Value args[3]={0};
    GcRoot keep;
    gc_push(&keep,args,3);
    Value answer=finish_statement(text,bytes,args);
    Value payload=unwrap(answer);
    if(answer.tag==V_OK) {
        copy_words(out,payload,allocate);
        out->last_line=generator_index(args[0].storage->items[4],bytes+1);
#ifdef OMNIS_SOURCE_COMPILER
        /* Only the compiler supplies a command sink for field and type plans. */
        if(prepare && fields_fn>=0) {
#else
        if(fields_fn>=0) {
#endif
            args[1]=payload; /* protect the completed header across allocations */
            answer=fold_call(fields_fn,args+1);
            payload=unwrap(answer);
            if(answer.tag==V_OK) {
                copy_fields(out,payload,allocate);
                if(annotations_fn>=0) {
                    Value extra=inline_groups(out,args,allocate,prepare);
                    if(extra.tag==V_ERR) { answer=extra; payload=unwrap(extra); }
                }
            }
        }
    }
    if(answer.tag==V_ERR) {
        Value *f=payload.storage->items;
        require_generator(!strncmp(f[0].text,"E_",2) && strlen(f[0].text)<sizeof(out->error) &&
                          strspn(f[0].text,"ABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789")==strlen(f[0].text));
        strcpy(out->error,f[0].text);
        out->error_at=generator_index(f[1],bytes);
        out->error_line=generator_index(f[2],bytes+1);
        require_generator(out->error_line>0);
    } else require_generator(answer.tag==V_OK);
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return answer.tag==V_OK;
}
#ifdef OMNIS_SOURCE_COMPILER
const char *om_word_label(int kind) {
    require_generator(kind>=OM_WORD_NAME && kind<=OM_WORD_BITS);
    return word_labels[kind];
}
int om_read_words(const char *text,int bytes,OmScan *out,void *(*allocate)(size_t)) {
    /* Only an isolated, pure lexer invocation can recover here. The host's
       allocator and all internal/profile errors still fail the entire request. */
    require_generator(!task_run->head && !gc_roots && !task_resource_trap && allocations==gc_base);
    jmp_buf trap;
    if(setjmp(trap)) {
        task_resource_trap=NULL;
        task_run->head=NULL;
        gc_roots=NULL;
        release_since(gc_base,gc_base_bytes);
        gc_begin();
        return -1;
    }
    task_resource_trap=&trap;
    int status=om_scan_planned(text,bytes,out,allocate,NULL);
    task_resource_trap=NULL;
    return status;
}
#endif

/* Restore a completed reader state. No input remains to scan. Offsets stay
   relative so the plan cache can reuse identical statements on other lines. */
static Value word_integer(unsigned n) {
    return (Value){.type=TY_INTEGER,.number={.sign=n!=0,.word=1,.n=n,.d=1}};
}
static Value word_array(Type type,unsigned n) {
    Value v={.type=type,.length=n};
    if(n) { v.storage=list_storage(n,n); v.storage->used=n; }
    return v;
}
static Value restore_words(const OmScan *scan) {
    Type type=functions[start_fn].result;
    Value state=word_array(type,core_records[type].count);
    Value *f=state.storage->items;
    f[0]=word_array(word_list,scan->count);
    f[1]=(Value){.type=point_list};
    f[2]=word_integer(scan->bytes);
    f[3]=f[4]=word_integer(scan->last_line);
    f[5]=word_integer(0);
    f[6]=(Value){.type=TY_BOOLEAN};
    if(state.length>=8) f[7]=(Value){.type=core_records[type].fields[7],.tag=V_NONE};
    for(int i=0;i<scan->count;++i) {
        const OmWord *w=&scan->words[i];
        require_generator(w->kind>=OM_WORD_NAME && w->kind<=OM_WORD_BITS);
        Value token=word_array(word_type,5);
        Value *t=token.storage->items;
        t[0]=(Value){.type=TY_TEXT,.text=word_labels[w->kind]};
        t[1]=word_integer(w->begin); t[2]=word_integer(w->end); t[3]=word_integer(w->line);
#ifdef OMNIS_PACKED_LISTS
        if(w->count>=DENSE_MIN) {
            unsigned n=(unsigned)w->count;
            ListStorage *letters=dense_storage(n,n,sizeof(int32_t));
            letters->used=n;
            for(unsigned j=0;j<n;j++) {
                require_generator(w->points[j]<=0x10ffff);
                dense_put(letters,j,(int32_t)w->points[j]);
            }
            t[4]=(Value){.type=point_list,.length=n,.storage=letters};
        } else
#endif
        {
            t[4]=word_array(point_list,w->count);
            for(int j=0;j<w->count;++j) t[4].storage->items[j]=word_integer(w->points[j]);
        }
        f[0].storage->items[i]=token;
    }
    if(state.length==9) {
        Type option=core_records[type].fields[8];
        f[8]=(Value){.type=option,.tag=V_NONE};
        /* Called only after source, fields and the semantic contracts agree.
           Keep every token for diagnostics. Share the immutable word records,
           copying only the slice of handles for the checked expression. */
        for(int i=0;i<scan->field_count;++i) {
            const OmField *slot=scan->fields+i;
            if(!equal(slot->key,"value") && !equal(slot->key,"items") &&
               !equal(slot->key,"count") && !equal(slot->key,"test")) continue;
            require_generator(f[8].tag==V_NONE);
            Value slice=word_array(word_list,(unsigned)(slot->after-slot->first));
            memcpy(slice.storage->items,f[0].storage->items+slot->first,slice.length*sizeof(Value));
            f[8]=some_item(option,slice);
        }
        require_generator(!scan->has_fields || f[8].tag==V_SOME);
    }
    return state;
}
