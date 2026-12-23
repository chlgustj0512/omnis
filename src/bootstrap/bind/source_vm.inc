/* The reader and the binding contracts share a verified, isolated image.
   Do not retain a Value, a type number or an address in its heap in the host. */
static int request_source,source_ready,source_start_fn,source_read_fn,source_done_fn;
#ifdef OMNIS_SOURCE_COMPILER
static int raw_source_input;
void om_open_raw_source(void) {
    raw_source_input=1;
    om_source_open(NULL,0);
}
#endif
static Type source_chunk;
static int impact_entry=-1;
static int edit_position_entry=-1,edit_check_entry=-1;
static int member_entry=-1;
static int arity_entry=-1,fill_entry=-1,required_entry=-1;
static int arms_entry=-1,loop_entry=-1,statement_entry=-1;
static int case_entry=-1,gap_entry=-1;
static int change_entry=-1,leave_entry=-1;
static int extent_entry=-1,replace_entry=-1,kept_entry=-1;
static int wait_action_entry=-1,effect_context_entry=-1,exit_cause_entry=-1,ticket_class_entry=-1,repeat_entry=-1,shift_entry=-1,condition_entry=-1,read_again_entry=-1;
static int split_entry=-1,stage_entry=-1,field_link_entry=-1;
static void source_record(Type t,int count,const char *const *names,const Type *fields);

static int legacy_module_missing(const char *module) {
    if(request_source!=2) return 0;
    for(int i=0;i<function_count;++i) {
        Node *n=functions[i].node;
        if(!n->unit && n->module && equal(n->module,module)) return 0;
    }
    return 1;
}

/* A legacy override can omit this whole module. Never accept a partial
   implementation or silently run it without its prerequisite contracts. */
static void prepare_paths(void) {
    int old_edits=legacy_module_missing("입력편집");
    int old_reads=old_edits && legacy_module_missing("입력추적");
    int old_condition=old_reads && legacy_module_missing("조건판정");
    int old_shift=old_condition && legacy_module_missing("반복증감");
    int old_repeat=old_shift && legacy_module_missing("반복전달");
    int old_ticket=old_repeat && legacy_module_missing("표흐름");
    int old_cause=old_ticket && legacy_module_missing("작업책임");
    int old_audit=old_cause && legacy_module_missing("작업검사");
    int old_stages=old_audit && legacy_module_missing("준비검사");
    int old_split=old_stages && legacy_module_missing("묶음결과");
    int old_collections=old_split && legacy_module_missing("모음검사");
    int old_results=old_collections && legacy_module_missing("결과검사");
    if(legacy_module_missing("흐름검사") && legacy_module_missing("대조검사") && old_results) return;
    arms_entry=find_callable("흐름검사::조건갈래");
    loop_entry=find_callable("흐름검사::반복흐름");
    statement_entry=find_callable("흐름검사::문장흐름");
    signature(arms_entry,2,(Type[]){TY_BOOLEAN,compound_type(F_LIST,TY_TEXT,0)},TY_INTEGER);
    signature(loop_entry,5,(Type[]){TY_TEXT,TY_TEXT,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN},TY_INTEGER);
    signature(statement_entry,3,(Type[]){TY_BOOLEAN,TY_TEXT,TY_INTEGER},TY_TEXT);
    fold_require_pure((int[]){arms_entry,loop_entry,statement_entry},3);
    if(legacy_module_missing("대조검사") && old_results) return;
    case_entry=find_callable("대조검사::경우자리");
    gap_entry=find_callable("대조검사::빈경로");
    Type items=compound_type(F_LIST,TY_INTEGER,0);
    signature(case_entry,4,(Type[]){TY_TEXT,TY_TEXT,TY_BOOLEAN,TY_BOOLEAN},TY_TEXT);
    signature(gap_entry,1,&items,compound_type(F_RESULT,items,TY_TEXT));
    fold_require_pure((int[]){case_entry,gap_entry},2);
    if(old_results) return;
    change_entry=find_callable("결과검사::의무변경");
    leave_entry=find_callable("결과검사::떠나는칸");
    Type word=bits_type(64);
    signature(change_entry,3,(Type[]){word,word,TY_BOOLEAN},word);
    signature(leave_entry,7,(Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER,TY_BOOLEAN,TY_BOOLEAN,word,word},TY_INTEGER);
    fold_require_pure((int[]){change_entry,leave_entry},2);
    if(old_collections) return;
    extent_entry=find_callable("모음검사::전달범위");
    replace_entry=find_callable("모음검사::교체계획");
    kept_entry=find_callable("모음검사::남는결과");
    signature(extent_entry,4,(Type[]){TY_TEXT,TY_INTEGER,TY_BOOLEAN,TY_INTEGER},TY_INTEGER);
    signature(replace_entry,3,(Type[]){TY_INTEGER,TY_BOOLEAN,TY_INTEGER},TY_INTEGER);
    signature(kept_entry,3,(Type[]){TY_INTEGER,TY_BOOLEAN,TY_BOOLEAN},TY_INTEGER);
    fold_require_pure((int[]){extent_entry,replace_entry,kept_entry},3);
    if(old_split) return;
    int range=find_callable("묶음결과::칸범위");
    split_entry=find_callable("묶음결과::결과분리");
    signature(range,2,(Type[]){TY_INTEGER,TY_INTEGER},compound_type(F_RESULT,word,TY_TEXT));
    Type reply=functions[split_entry].result;
    signature(split_entry,4,(Type[]){TY_TEXT,word,TY_INTEGER,TY_INTEGER},reply);
    contract_require(types[reply].family==F_RESULT && types[reply].second==TY_TEXT);
    source_record(types[reply].first,3,(const char*[]){"passed","kept","lost"},(Type[]){word,word,word});
    fold_require_pure((int[]){range,split_entry},2);
    if(old_stages) return;
    stage_entry=find_callable("준비검사::준비결정");
    field_link_entry=find_callable("준비검사::칸전달");
    signature(stage_entry,4,(Type[]){TY_TEXT,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN},TY_TEXT);
    signature(field_link_entry,3,(Type[]){TY_TEXT,TY_TEXT,TY_BOOLEAN},TY_TEXT);
    fold_require_pure((int[]){stage_entry,field_link_entry},2);
    if(old_audit) return;
    wait_action_entry=find_callable("작업검사::읽기판정");
    effect_context_entry=find_callable("작업검사::효과맥락");
    signature(wait_action_entry,4,(Type[]){TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN},TY_TEXT);
    signature(effect_context_entry,2,(Type[]){TY_TEXT,TY_TEXT},TY_TEXT);
    fold_require_pure((int[]){wait_action_entry,effect_context_entry},2);
    if(old_cause) return;
    exit_cause_entry=find_callable("작업책임::종료분류");
    signature(exit_cause_entry,2,(Type[]){TY_TEXT,TY_TEXT},TY_TEXT);
    fold_require_pure(&exit_cause_entry,1);
    if(old_ticket) return;
    ticket_class_entry=find_callable("표흐름::경로판정");
    signature(ticket_class_entry,6,(Type[]){TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN},TY_TEXT);
    fold_require_pure(&ticket_class_entry,1);
    if(old_repeat) return;
    repeat_entry=find_callable("반복전달::끝자리");
    signature(repeat_entry,2,(Type[]){items,TY_INTEGER},compound_type(F_RESULT,items,TY_TEXT));
    fold_require_pure(&repeat_entry,1);
    if(old_shift) return;
    shift_entry=find_callable("반복증감::누적");
    signature(shift_entry,3,(Type[]){items,items,TY_INTEGER},compound_type(F_RESULT,items,TY_TEXT));
    fold_require_pure(&shift_entry,1);
    if(old_condition) return;
    condition_entry=find_callable("조건판정::조합");
    signature(condition_entry,2,(Type[]){TY_LOGIC,TY_LOGIC},compound_type(F_LIST,TY_LOGIC,0));
    fold_require_pure(&condition_entry,1);
    if(old_reads) return;
    read_again_entry=find_callable("입력추적::읽기");
    signature(read_again_entry,5,(Type[]){TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN},TY_TEXT);
    fold_require_pure(&read_again_entry,1);
    if(old_edits) return;
    edit_position_entry=find_callable("입력편집::위치");
    edit_check_entry=find_callable("입력편집::판정결과");
    signature(edit_position_entry,3,(Type[]){TY_INTEGER,TY_TEXT,TY_INTEGER},compound_type(F_OPTION,TY_INTEGER,0));
    signature(edit_check_entry,5,(Type[]){TY_TEXT,TY_TEXT,TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN},TY_TEXT);
    fold_require_pure((int[]){edit_position_entry,edit_check_entry},2);
}

static void source_record(Type t,int count,const char *const *names,const Type *fields) {
    contract_require(types[t].family==F_RECORD && core_records[t].count==count);
    Node *f=record_decls[t]->child;
    for(int i=0;i<count;++i,f=f->next)
        contract_require(f && f->slot==i && equal(f->name,names[i]) && (!fields || fields[i]==f->declared));
}
#include "names_vm.inc"
#include "roots_vm.inc"
static void prepare_source_reader(void) {
    /* Only explicit pre-reader overrides may lack the entire module. A
       partial/malformed reader must never silently select the old parser. */
    if(legacy_module_missing("원문") && legacy_module_missing("흐름검사") &&
       legacy_module_missing("대조검사") && legacy_module_missing("결과검사") && legacy_module_missing("모음검사") &&
       legacy_module_missing("묶음결과") && legacy_module_missing("준비검사")) return;
    source_start_fn=find_entry("원문::시작");
    /* Raw editor input retains the UTF-8 mark and needs full byte validation.
       source_text and ONS decoding already consumed the mark and checked UTF-8. */
#ifdef OMNIS_SOURCE_COMPILER
    if(raw_source_input) source_read_fn=find_callable("원문::읽기");
    else
#endif
    source_read_fn=find_callable("원문::확인된조각");
    source_done_fn=find_callable("원문::완료");
    Function *step=&functions[source_read_fn],*end=&functions[source_done_fn];
    Type state=functions[source_start_fn].result;
    contract_require(step->params==2 && end->params==1 && step->inputs[0]->declared==state &&
                     end->inputs[0]->declared==state && types[step->result].family==F_RESULT &&
                     types[step->result].first==state && types[end->result].family==F_RESULT &&
                     types[step->result].second==types[end->result].second);
    source_chunk=step->inputs[1]->declared;
    contract_require(types[source_chunk].family==F_FILE_CHUNK);
    source_record(types[end->result].second,3,(const char*[]){"code","byteOffset","line"},
                  (Type[]){TY_TEXT,TY_INTEGER,TY_INTEGER});
    Type table=types[end->result].first;
    source_record(table,3,(const char*[]){"header","rows","bytes"},NULL);
    Type header=core_records[table].fields[0],list=core_records[table].fields[1];
    contract_require(types[header].family==F_OPTION && types[list].family==F_LIST &&
                     core_records[table].fields[2]==TY_INTEGER);
    source_record(types[header].first,2,(const char*[]){"begin","end"},(Type[]){TY_INTEGER,TY_INTEGER});
    Type row=types[list].first;
    source_record(row,2,(const char*[]){"position","parentAt"},NULL);
    contract_require(core_records[row].fields[1]==compound_type(F_OPTION,TY_INTEGER,0));
    source_record(core_records[row].fields[0],5,(const char*[]){"path","begin","numberAt","end","line"},
                  (Type[]){compound_type(F_LIST,TY_INTEGER,0),TY_INTEGER,TY_INTEGER,TY_INTEGER,TY_INTEGER});
    fold_require_pure((int[]){source_start_fn,source_read_fn,source_done_fn},3);
    /* Older checkers can still compile. An impact query requires the new
       entry and may never silently fall back to the seed traversal. */
    for(int i=0;i<function_count;++i) {
        Node *n=functions[i].node;
        if(n->unit || !n->module || !equal(n->module,"원문") || !equal(n->name,"영향경로")) continue;
        impact_entry=find_callable("원문::영향경로");
        Type result=functions[impact_entry].result,items=types[result].first;
        contract_require(types[result].family==F_RESULT && types[result].second==TY_TEXT &&
                         types[items].family==F_LIST);
        signature(impact_entry,2,(Type[]){compound_type(F_LIST,compound_type(F_LIST,TY_INTEGER,0),0),TY_INTEGER},result);
        source_record(types[items].first,3,(const char*[]){"item","previous","distance"},
                      (Type[]){TY_INTEGER,compound_type(F_OPTION,TY_INTEGER,0),TY_INTEGER});
        fold_require_pure(&impact_entry,1);
        break;
    }
    if(request_source==1 && impact_entry<0)
        om_fail("E_IMPACT_PROFILE","기본 검사기에 영향 경로 계산이 없습니다.");
    prepare_names();
    prepare_roots();
    prepare_paths();
    if(legacy_without("칸선택") && arms_entry<0) { source_ready=1; return; }
    member_entry=find_callable("호출계약::칸선택");
    Type texts=compound_type(F_LIST,TY_TEXT,0);
    signature(member_entry,5,(Type[]){texts,texts,TY_TEXT,TY_TEXT,TY_BOOLEAN},compound_type(F_OPTION,TY_INTEGER,0));
    fold_require_pure(&member_entry,1);
    if(arms_entry<0 && legacy_without("입력수일치") && legacy_without("자리검사") && legacy_without("필수칸")) {
        source_ready=1; return;
    }
    arity_entry=find_callable("호출계약::입력수일치");
    fill_entry=find_callable("호출계약::자리검사");
    required_entry=find_callable("호출계약::필수칸");
    signature(arity_entry,2,(Type[]){TY_INTEGER,TY_INTEGER},TY_BOOLEAN);
    signature(fill_entry,3,(Type[]){TY_BOOLEAN,TY_BOOLEAN,TY_BOOLEAN},TY_TEXT);
    signature(required_entry,2,(Type[]){TY_BOOLEAN,compound_type(F_LIST,TY_BOOLEAN,0)},compound_type(F_LIST,TY_INTEGER,0));
    fold_require_pure((int[]){arity_entry,fill_entry,required_entry},3);
    source_ready=1;
}

int om_impact_steps(int count,const int *offsets,const int *edges,int origin,OmImpactStep *out) {
    if(!source_ready || impact_entry<0) om_fail("E_IMPACT_PROFILE","이 검사기에는 영향 경로 계산이 없습니다.");
    contract_require(origin>=0 && origin<count && count<=OM_ORIGIN_LIMIT && offsets[0]==0);
    Value args[3]={{.type=functions[impact_entry].inputs[0]->declared},natural((unsigned)origin+1),{0}};
    GcRoot keep;
    gc_push(&keep,args,3);
    for(int i=0;i<count;++i) {
        args[2]=(Value){.type=types[args[0].type].first};
        contract_require(offsets[i]<=offsets[i+1]);
        for(int j=offsets[i];j<offsets[i+1];++j) {
            contract_require(edges[j]>=0 && edges[j]<count);
            args[2]=append_list(args[2],natural((unsigned)edges[j]+1));
        }
        args[0]=append_list(args[0],args[2]);
    }
    Value answer=fold_call(impact_entry,args);
    if(answer.tag!=V_OK) om_fail("E_IMPACT_PROFILE","영향 경로를 계산할 수 없습니다.");
    Value list=unwrap(answer);
    contract_require(list.length>0 && list.length<=(unsigned)count);
    for(unsigned i=0;i<list.length;++i) {
        Value *row=list.storage->items[i].storage->items;
        contract_require(row[1].tag==(i?V_SOME:V_NONE));
        out[i]=(OmImpactStep){bounded(row[0],count)-1,i?bounded(unwrap(row[1]),count)-1:-1,
                              bounded(row[2],count-1)};
        contract_require(out[i].item>=0 && (!i || out[i].previous>=0));
    }
    int used=(int)list.length;
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return used;
}

static int copy_source_rows(Value table,int bytes,int header_bytes,OmSourceRow *rows,int limit) {
    Value *fields=table.storage->items,header=fields[0],list=fields[1];
    contract_require(bounded(fields[2],bytes)==bytes && list.length<=(unsigned)limit);
#ifdef OMNIS_SOURCE_COMPILER
    /* During an editor read the Omnis reader alone owns the optional header.
       Compilation still supplies its independent, exact header length. */
    if(raw_source_input) {
        if(header.tag==V_SOME) {
            Value *span=unwrap(header).storage->items;
            contract_require(bounded(span[0],bytes)<=bounded(span[1],bytes));
        } else contract_require(header.tag==V_NONE);
    } else
#endif
    if(header_bytes) {
        contract_require(header.tag==V_SOME);
        Value *span=unwrap(header).storage->items;
        contract_require(bounded(span[0],bytes)==0 && bounded(span[1],bytes)==header_bytes-1);
    } else contract_require(header.tag==V_NONE);
    for(unsigned k=0;k<list.length;++k) {
        Value *item=list.storage->items[k].storage->items,*p=item[0].storage->items;
        OmSourceRow *row=&rows[k];
        contract_require(p[0].length>0 && p[0].length<=OM_ROW_DEPTH);
        row->depth=(int)p[0].length;
        for(int j=0;j<row->depth;++j) {
            row->path[j]=bounded(p[0].storage->items[j],1000000);
            contract_require(row->path[j]>0);
        }
        row->begin=bounded(p[1],bytes);
        row->number_at=bounded(p[2],bytes);
        row->end=bounded(p[3],bytes);
        row->line=bounded(p[4],bytes+1);
        contract_require(item[1].tag==(row->depth==1?V_NONE:V_SOME));
        row->parent_at=row->depth==1?-1:bounded(unwrap(item[1]),bytes);
    }
    return (int)list.length;
}
int om_source_rows(const char *text,int bytes,int header_bytes,OmSourceRow *rows,int limit,OmSourceError *error) {
    contract_require(source_ready && bytes>=0 && bytes<INT_MAX);
    Value args[2]={0},answer={0};
    GcRoot keep;
    gc_push(&keep,args,2);
    args[0]=fold_call(source_start_fn,NULL);
    for(int pos=0;pos<bytes;) {
        int n=bytes-pos;
        if(n>FOLD_CHUNK_BYTES) n=FOLD_CHUNK_BYTES;
        args[1]=(Value){.type=source_chunk,.text=text+pos,.length=(unsigned)n};
        answer=fold_call(source_read_fn,args);
        if(answer.tag==V_ERR) break;
        contract_require(answer.tag==V_OK);
        args[0]=unwrap(answer);
        pos+=n;
    }
    if(answer.tag!=V_ERR) answer=fold_call(source_done_fn,args);
    Value result=unwrap(answer);
    int count=-1;
    if(answer.tag==V_ERR) {
        Value *f=result.storage->items;
        contract_require(!strncmp(f[0].text,"E_",2) && strlen(f[0].text)<sizeof(error->code) &&
                         strspn(f[0].text,"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")==strlen(f[0].text));
        strcpy(error->code,f[0].text);
        error->offset=bounded(f[1],bytes);
        error->line=bounded(f[2],bytes+1);
        contract_require(error->line>0);
    } else {
        contract_require(answer.tag==V_OK);
        count=copy_source_rows(result,bytes,header_bytes,rows,limit);
    }
    gc_pop(&keep);
    release_since(gc_base,gc_base_bytes);
    return count;
}
