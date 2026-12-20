/* Typed tree editing, included after the seed parser and verifier. Source
   spans refer to the original UTF-8 bytes, so untouched text survives. */
typedef struct {
    size_t start, end;
    const char *replacement;
} Edit;

typedef enum { AS_WRITTEN, IN_KOREAN, IN_ENGLISH, IN_BOTH } Language;
typedef enum { KEEP_LABELS, COMPACT_LABELS, EXPLICIT_LABELS } Labels;
typedef struct { Language language; Labels labels; } Projection;
typedef struct Editor {
    Edit *items;
    size_t count, capacity;
    Node *renamed;
    const char *new_name,*inside;
    int view_only;
    int external_sites;
    Projection view;
#ifdef OMNIS_APP_INPUTS
    struct Editor *documents;
#endif
} Editor;

static const char *fresh_uuid(void) {
    unsigned char bytes[16];
    if(BCryptGenRandom(NULL,bytes,sizeof(bytes),BCRYPT_USE_SYSTEM_PREFERRED_RNG)!=0)
        om_fail("E_RESOURCE","고정 번호를 발급할 난수원을 사용할 수 없습니다.");
    bytes[6]=(unsigned char)((bytes[6]&15)|64);
    bytes[8]=(unsigned char)((bytes[8]&63)|128);
    static const char hex[]="0123456789abcdef";
    char *out=om_alloc(37);
    size_t pos=0;
    for(size_t i=0;i<16;++i) {
        if(i==4||i==6||i==8||i==10) out[pos++]='-';
        out[pos++]=hex[bytes[i]>>4]; out[pos++]=hex[bytes[i]&15];
    }
    return out;
}

static Node *node_with_id(const char *id) {
    for(int i=0;i<node_count;++i)
        if(nodes[i]->id && equal(nodes[i]->id,id)) return nodes[i];
    return NULL;
}

static void edit_bytes(Editor *ed,size_t start,size_t end,const char *text) {
    if(ed->count==ed->capacity) {
        size_t next=ed->capacity ? ed->capacity*2 : 64;
        Edit *items=om_alloc(next*sizeof(*items));
        if(ed->count) memcpy(items,ed->items,ed->count*sizeof(*items));
        ed->items=items; ed->capacity=next;
    }
    ed->items[ed->count++]=(Edit){start,end,text};
}

static char *join_text(const char *a,const char *b,const char *c) {
    size_t la=strlen(a),lb=strlen(b),lc=strlen(c);
    char *out=om_alloc(la+lb+lc+1);
    memcpy(out,a,la); memcpy(out+la,b,lb); memcpy(out+la+lb,c,lc);
    return out;
}

static char *quote_name(const char *name,char quote) {
    char *out=om_alloc(strlen(name)*2+3);
    size_t pos=0; out[pos++]=quote;
    for(const char *p=name;*p;++p) {
        if(*p==quote||*p=='\\') { out[pos++]='\\'; out[pos++]=*p; }
        else if(*p=='\n'||*p=='\t'||*p=='\r') {
            out[pos++]='\\'; out[pos++]=*p=='\n'?'n':*p=='\t'?'t':'r';
        } else out[pos++]=*p;
    }
    out[pos++]=quote; out[pos]=0;
    return out;
}

static const char *display_name(const char *name) {
    if(!name_start((unsigned char)name[0])) return quote_name(name,96);
    for(const unsigned char *p=(const unsigned char *)name+1;*p;++p)
        if(!name_part(*p)) return quote_name(name,96);
    const char *word=canonical(name);
    /* These words have meaning only in declaration attributes. Existing
       variables, records and functions keep their spelling. */
    if(equal(word,"module")||equal(word,"visibility")||equal(word,"public")||equal(word,"package")) return name;
    if(fixed_head(word)||(fixed_arity(word)&&!equal(word,"of"))) return name;
    if(equal(word,"bits")||bit_arity(word)) return name;
    for(size_t i=0;i<sizeof(aliases)/sizeof(*aliases);++i)
        if(equal(word,aliases[i].en)) return quote_name(name,96);
    return name;
}

static const char *qualified_spelling(Node *n,const char *name) {
    const char *scope=n->alias?n->alias:n->module;
    return scope ? join_text(display_name(scope),"::",display_name(name)) : display_name(name);
}

static const char *view_word(Language language,const char *key,int logic) {
    if(language==IN_ENGLISH||language==AS_WRITTEN) return key;
    const Alias *alias=contextual_alias(key);
    for(size_t k=0;!alias&&k<sizeof(aliases)/sizeof(*aliases);++k)
        if(equal(aliases[k].en,key)) alias=&aliases[k];
    if(!alias) om_fail("E_INTERNAL","표시할 키워드의 짝을 찾지 못했습니다.");
    const char *ko=logic?"모름":alias->ko;
    if(language==IN_KOREAN) return ko;
    return join_text(ko,"(",join_text(key,")",""));
}
static void project_words(Editor *ed,const char *source,Node *n) {
    Language lang=ed->view.language;
    Labels labels=ed->view.labels;
    if(!lang&&!labels) return;
    Token *tokens=n->fields.t;
    for(int k=0;k<n->fields.n;++k) {
        Token *t=tokens+k;
        if(t->inferable&&labels==COMPACT_LABELS) {
            edit_bytes(ed,t->start,t->end,"");
            continue;
        }
        if(t->primary_label&&labels==COMPACT_LABELS) {
            Token *colon=t+t->word_size;
            const char *gap=space(source[t->start-1])?"":" ";
            edit_bytes(ed,t->start,colon->end,gap);
            continue;
        }
        if(t->implicit&&labels==EXPLICIT_LABELS) {
            Language label_lang=lang;
            if(!label_lang) {
                label_lang=tokens->word_size>1?IN_BOTH:
                    equal(tokens->s,kind_names[n->kind])?IN_ENGLISH:IN_KOREAN;
            }
            const char *key=view_word(label_lang,primary_attribute(n->kind),0);
            const char *gap=space(source[t->start-1])?"":" ";
            edit_bytes(ed,t->start,t->start,join_text(gap,key,":"));
        }
        if(lang&&t->word_size) {
            size_t end=t[t->word_size-1].end;
            const char *translated=view_word(lang,member_name(t->s),t->logic_unknown);
            if(t->word_size>1&&lang!=IN_BOTH&&name_part((unsigned char)source[end]))
                translated=join_text(translated," ","");
            edit_bytes(ed,t->start,end,translated);
        }
    }
}
static const char *qualified_word(Language language,const char *family,const char *operation) {
    return join_text(view_word(language,family,0),".",view_word(language,operation,equal(family,"logic")));
}
static void emit_reference(Editor *ed,Reference *ref,const char *label) {
    Node *target=ref->declaration;
    if(!target || (!ed->view_only && !target->id)) om_fail("E_INTERNAL","참조 대상이 없습니다.");
    if(ed->external_sites) {
        if(target->unit) edit_bytes(ed,ref->start,ref->end,om_copy(target->id,36));
        return;
    }
    const char *name=target==ed->renamed ? ed->new_name : target->name;
    if(!label) {
        if(ed->view_only) return;
        /* A one-input call may omit the label. Persist the input ID, too. */
        char *suffix=join_text("@\"",target->id,"\":");
        edit_bytes(ed,ref->start,ref->end,join_text(display_name(name),suffix,""));
        return;
    }
    if(target->module||!equal(name,label)) {
        int local=ed->view.labels==COMPACT_LABELS&&!target->unit&&same_module(target->module,ed->inside);
        edit_bytes(ed,ref->start,ref->end,local?display_name(name):qualified_spelling(target,name));
    }
    else if(ed->view.language||ed->view.labels) {
        /* Protect names with keyword spellings from newly adjacent syntax. */
        const char *quoted=display_name(name);
        if(quoted!=name) edit_bytes(ed,ref->start,ref->end,quoted);
    }
    if(ed->view_only) {
        if(ref->id) edit_bytes(ed,ref->suffix_start,ref->suffix_end,"");
        return;
    }
    if(!ref->id) edit_bytes(ed,ref->end,ref->end,join_text("@\"",target->id,"\""));
}

static void edit_expression(Editor *ed,Expr *e) {
    if(!e) return;
    if(e->kind==EX_REF||e->kind==EX_CALL||e->kind==EX_RECORD||e->kind==EX_FIELD)
        emit_reference(ed,&e->ref,e->qualifier?"":e->name);
    if(e->ref.end&&(!ed->view_only||ed->view.language)) {
        Language lang=ed->view.language;
        if(e->kind==EX_PROPAGATE)
            edit_bytes(ed,e->ref.start,e->ref.end,qualified_word(lang?lang:IN_KOREAN,"result","propagate"));
        if(e->kind==EX_VALUE&&e->value.type==TY_LOGIC)
            edit_bytes(ed,e->ref.start,e->ref.end,qualified_word(lang?lang:IN_KOREAN,"logic","unknown_value"));
        if(e->kind==EX_VARIANT) {
            const char *qualified=qualified_word(lang,family_words[variants[e->tag].family],variants[e->tag].word);
            edit_bytes(ed,e->ref.start,e->ref.end,e->no_parentheses?join_text(qualified,"()",""):qualified);
        }
    }
    for(int i=0;i<e->argc;++i) {
        emit_reference(ed,&e->arguments[i].site,e->arguments[i].name);
        edit_expression(ed,e->arguments[i].value);
    }
    edit_expression(ed,e->left);
    edit_expression(ed,e->right);
    for(Expr *item=e->elements;item;item=item->next_element) edit_expression(ed,item);
}
static int compare_edits(const void *left,const void *right) {
    const Edit *a=left,*b=right;
    if(a->start!=b->start) return a->start<b->start?-1:1;
    return (a->end>b->end)-(a->end<b->end);
}
static char *render_edits(Editor *ed,const char *source) {
    size_t n=strlen(source),length=n,cursor=0;
    if(ed->count) qsort(ed->items,ed->count,sizeof(Edit),compare_edits);
    for(size_t i=0;i<ed->count;++i) {
        Edit e=ed->items[i];
        if(e.start<cursor||e.end<e.start||e.end>n) om_fail("E_INTERNAL","편집 위치가 겹칩니다.");
        cursor=e.end;
        length=length-(e.end-e.start)+strlen(e.replacement);
    }
    if(length>1024*1024-(source_has_bom?3u:0u))
        om_fail("E_RESOURCE","편집 결과가 소스 파일 한도를 넘습니다.");
    char *result=om_alloc(length+1),*p=result;
    cursor=0;
    for(size_t i=0;i<ed->count;++i) {
        Edit e=ed->items[i];
        size_t gap=e.start-cursor,insert=strlen(e.replacement);
        memcpy(p,source+cursor,gap); p+=gap;
        memcpy(p,e.replacement,insert); p+=insert; cursor=e.end;
    }
    memcpy(p,source+cursor,n-cursor+1);
    return result;
}
static int same_stored_bytes(const wchar_t *path,const char *text,size_t size) {
    /* Another process can see the published name before the Windows rename
       handle is released. An unreadable file is not a content conflict. */
    HANDLE h; ULONGLONG deadline=GetTickCount64()+1000;
    for(;;) {
        h=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_DELETE,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
        if(h!=INVALID_HANDLE_VALUE) break;
        DWORD err=GetLastError();
        if((err!=ERROR_SHARING_VIOLATION&&err!=ERROR_LOCK_VIOLATION)||GetTickCount64()>=deadline)
            om_fail("E_IO","기존 판본을 비교할 수 없습니다(Windows %lu).",(unsigned long)err);
        Sleep(5);
    }
    LARGE_INTEGER length;
    if(!GetFileSizeEx(h,&length)) { CloseHandle(h); om_fail("E_IO","기존 판본의 크기를 읽을 수 없습니다."); }
    int same=length.QuadPart==(LONGLONG)size;
    for(size_t offset=0;same&&offset<size;) {
        char chunk[8192]; DWORD got=0;
        DWORD n=(DWORD)(size-offset>sizeof(chunk)?sizeof(chunk):size-offset);
        if(!ReadFile(h,chunk,n,&got,NULL)||got!=n) {
            CloseHandle(h); om_fail("E_IO","기존 판본을 끝까지 비교할 수 없습니다.");
        }
        same=!memcmp(chunk,text+offset,n);
        offset+=n;
    }
    CloseHandle(h); return same;
}
static int publish_bytes(const char *path,const char *text,DWORD size,int bom,int allow_identical) {
    /* Stage next to the destination, then publish only if it still doesn't exist. */
    const wchar_t *destination=wide(path);
    const wchar_t *temporary=wide(join_text(path,".omnis-",fresh_uuid()));
    HANDLE h=CreateFileW(temporary,GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if(h==INVALID_HANDLE_VALUE) om_fail("E_IO","대상 폴더에 임시 파일을 만들 수 없습니다.");
    DWORD written=0;
    int ok=!bom||(WriteFile(h,"\xef\xbb\xbf",3,&written,NULL)&&written==3);
    ok=ok && WriteFile(h,text,size,&written,NULL) && size==written && FlushFileBuffers(h);
    if(!CloseHandle(h)) ok=0;
    if(ok && MoveFileExW(temporary,destination,MOVEFILE_WRITE_THROUGH)) return 1;
    DWORD failure=ok?GetLastError():ERROR_WRITE_FAULT;
    DeleteFileW(temporary);
    if(ok&&allow_identical) {
        /* A racing publisher or an open reader can yield different Windows
           errors. Verify the immutable destination before deciding a retry. */
        DWORD attr=GetFileAttributesW(destination);
        if(attr!=INVALID_FILE_ATTRIBUTES&&!(attr&FILE_ATTRIBUTE_DIRECTORY))
            return !bom&&same_stored_bytes(destination,text,size);
    }
    om_fail("E_IO","새 파일을 저장할 수 없습니다(Windows %lu). 기존 파일과 다른 빈 경로를 지정하세요.",(unsigned long)failure);
}
static _Noreturn void edit_conflict(void) {
    om_fail("E_CONFLICT","같은 목적지에 다른 내용이 있습니다. 두 판본을 확인하세요.");
}
static void publish_file(const char *path,const char *text,int bom,int allow_identical) {
    if(!publish_bytes(path,text,(DWORD)strlen(text),bom,allow_identical)) edit_conflict();
}
static void save_new_file(const char *path,const char *text,int bom) { publish_file(path,text,bom,0); }

static int entry_name(const char *name) { return equal(name,"main")||equal(name,"주함수"); }
static const char *checked_new_name(Node *n,const char *spelling) {
    const char *name=identifier(spelling);
    if(n->kind==K_FUNCTION&&!n->module&&!equal(n->name,name)&&(entry_name(n->name)||entry_name(name)))
        om_fail("E_ENTRY","기본 시작 함수 이름은 일반 이름 변경으로 바꿀 수 없습니다.");
    return name;
}

static Node *selected_declaration(const char *selector) {
    for(int i=0;i<node_count;++i)
        if(equal(nodes[i]->path_text,selector)) return nodes[i];
    if(strlen(selector)==36) return node_with_id(validate_id(selector));
    return NULL;
}
static int by_source_position(const void *a,const void *b) {
    size_t x=(*(Node *const *)a)->source_start,y=(*(Node *const *)b)->source_start;
    return (x>y)-(x<y);
}
/* Edits are sorted by render_edits. Map only statement boundaries, so a
   multiline literal or an interleaved sibling cannot fool a line filter. */
static size_t view_offset(Editor *ed,size_t original,size_t *index,ptrdiff_t *delta) {
    while(*index<ed->count&&ed->items[*index].end<=original) {
        Edit edit=ed->items[(*index)++];
        *delta+=(ptrdiff_t)strlen(edit.replacement)-(ptrdiff_t)(edit.end-edit.start);
    }
    return (size_t)((ptrdiff_t)original+*delta);
}
/* A queue of checked statements, not a search through names in the text.
   Adding a referenced declaration includes its enclosing function or record. */
typedef struct {
    Node **nodes;
    unsigned char *seen;
    size_t count;
} Selection;
static Selection empty_selection(void) {
    return (Selection){.nodes=om_alloc((size_t)node_count*sizeof(Node *)),.seen=om_alloc((size_t)node_count)};
}
static void select_node(Selection *s,Node *n) {
    if(!s->seen[n->document_index]) {
        s->seen[n->document_index]=1;
        s->nodes[s->count++]=n;
    }
}
static void select_declaration(Selection *s,Node *n) {
    if(!n) return;
    while(n->parent) n=n->parent;
    select_node(s,n);
}
/* Collect exact declaration targets before either navigation direction groups
   them into enclosing declarations. A generation belongs to one statement. */
typedef struct {
    int generation,count;
    int *visited_nodes,*visited_types;
    Node **targets;
} References;
static References reference_buffer(void) {
    return (References){.visited_nodes=om_alloc((size_t)node_count*sizeof(int)),
        .visited_types=om_alloc((size_t)type_count*sizeof(int)),.targets=om_alloc((size_t)node_count*sizeof(Node *))};
}
static void add_reference(References *r,Node *n) {
    if(!n||r->visited_nodes[n->document_index]==r->generation) return;
    r->visited_nodes[n->document_index]=r->generation;
    r->targets[r->count++]=n;
}
static void type_references(References *r,Type t) {
    if(t<FIRST_COMPOUND||r->visited_types[t]==r->generation) return;
    r->visited_types[t]=r->generation;
    if(types[t].family==F_RECORD) add_reference(r,record_decls[t]);
    else {
        type_references(r,types[t].first);
        type_references(r,types[t].second);
    }
}
static void expression_references(References *r,Expr *e) {
    if(!e) return;
    add_reference(r,e->ref.declaration);
    type_references(r,e->annotation);
    type_references(r,e->type);
    expression_references(r,e->left);
    expression_references(r,e->right);
    for(int i=0;i<e->argc;++i) {
        add_reference(r,e->arguments[i].site.declaration);
        expression_references(r,e->arguments[i].value);
    }
    for(Expr *v=e->elements;v;v=v->next_element) expression_references(r,v);
}
static void statement_references(References *r,Node *n) {
    ++r->generation; r->count=0;
    type_references(r,n->declared);
    add_reference(r,n->target_site.declaration);
    expression_references(r,n->expr);
}
static void keep_selection(Editor *ed,const char *source,char *view,Node *focus,int dependencies) {
    Selection s=empty_selection(); References refs={0};
    if(dependencies) {
        refs=reference_buffer();
        select_declaration(&s,focus);
    } else select_node(&s,focus);
    for(size_t i=0;i<s.count;++i) {
        Node *n=s.nodes[i];
        for(Node *child=n->child;child;child=child->next) select_node(&s,child);
        if(dependencies) {
            statement_references(&refs,n);
            for(int j=0;j<refs.count;++j) select_declaration(&s,refs.targets[j]);
        }
    }
    Node **selected=s.nodes; size_t count=s.count;
    qsort(selected,count,sizeof(*selected),by_source_position);
    size_t written=0,index=0; ptrdiff_t delta=0;
    for(size_t i=0;i<count;++i) {
        Node *n=selected[i]; size_t end=n->source_end+(source[n->source_end]=='\n');
        size_t start=view_offset(ed,n->source_start,&index,&delta);
        size_t stop=view_offset(ed,end,&index,&delta);
        memmove(view+written,view+start,stop-start); written+=stop-start;
    }
    view[written]=0;
}
static const char *child_address(const char *parent,int position) {
    char suffix[24]; snprintf(suffix,sizeof(suffix),"%d",position);
    return parent?join_text(parent,"-",suffix):om_copy(suffix,strlen(suffix));
}
static size_t number_start(const char *source,Node *n) {
    size_t at=n->source_start;
    while(space(source[at])) ++at;
    return at;
}
/* Only display labels change. Original ordering keys, IDs and resolved
   declarations survive, including loop targets written as numeric paths. */
static void dense_labels(Node *list,Editor *ed,const char *source) {
    int position=0;
    for(Node *n=list;n;n=n->next) {
        const char *label=child_address(n->parent?n->parent->path_text:NULL,++position);
        if(ed&&!equal(label,n->path_text)) {
            size_t start=number_start(source,n);
            edit_bytes(ed,start,start+strlen(n->path_text),label);
        }
        n->path_text=label;
        dense_labels(n->child,ed,source);
    }
}
static char *render_document(Editor *state,char *source,int dense) {
    Editor editor=*state;
    for(int i=0;i<node_count;++i) {
        Node *node=nodes[i];
        if(node->unit) continue;
        if(editor.view_only) {
            project_words(&editor,source,node);
            if(node->id) {
                size_t start=node->tag_start;
                if(start>0 && source[start-1]==' ' && space(source[node->tag_end])) --start;
                edit_bytes(&editor,start,node->tag_end,"");
            }
            continue;
        }
        if(!node->id) {
            const char *id;
            do { id=fresh_uuid(); } while(node_with_id(id));
            node->id=id;
            edit_bytes(&editor,node->kind_end,node->kind_end,join_text(" @id:\"",id,"\""));
        }
    }
    for(int i=0;i<node_count;++i) {
        Node *node=nodes[i];
        if(node->unit) continue;
        if(node->kind==K_SET) emit_reference(&editor,&node->target_site,node->target);
        if(node->kind==K_BREAK||node->kind==K_CONTINUE) {
            Reference *ref=&node->target_site; Node *target=ref->declaration;
            if(editor.view_only) {
                if(ref->id||(dense&&node->target))
                    edit_bytes(&editor,ref->start,ref->end,quote_name(target->path_text,'"'));
            } else if(!ref->id) {
                const char *id=join_text("@\"",target->id,"\"");
                if(node->target) edit_bytes(&editor,ref->start,ref->end,id);
                else edit_bytes(&editor,node->kind_end,node->kind_end,join_text(" target:",id,""));
            }
        }
        Node *owner=node;
        while(owner->parent) owner=owner->parent;
        editor.inside=owner->module;
        edit_expression(&editor,node->expr);
    }
    for(TypeUse *use=type_uses;use;use=use->next) {
        if(use->from->unit) continue;
        editor.inside=use->from->module;
        emit_reference(&editor,&use->ref,use->qualifier?"":use->name);
    }
    char *updated=render_edits(&editor,source);
    *state=editor; return updated;
}
static int edit_document(int argc,char **argv,int dense,Projection projection) {
    int is_package=0;
    char *source=load_checked(argv[2],&is_package);
    Editor editor={.view=projection};
    editor.view_only=equal(argv[1],"show");
    if(dense) dense_labels(roots,&editor,source);
    Node *focus=NULL;
    if(editor.view_only&&argc>=4) {
        focus=selected_declaration(argv[3]);
        if(!focus) om_fail("E_ID","읽을 문장의 구조번호 또는 고정 번호가 없습니다.");
    }
    if(editor.view_only && package_id)
        edit_bytes(&editor,0,(size_t)(strchr(source,'\n')+1-source),"");
    if(argc==6) {
        editor.renamed=selected_declaration(argv[3]);
        if(!editor.renamed||!editor.renamed->name)
            om_fail("E_ID","현재 문서에서 이름이 있는 선언의 구조번호 또는 UUID를 지정하세요.");
        editor.new_name=checked_new_name(editor.renamed,argv[4]);
        Reference site=editor.renamed->name_site;
        edit_bytes(&editor,site.start,site.end,quote_name(editor.new_name,'"'));
    }
    char *updated=render_document(&editor,source,dense);
    if(editor.view_only) {
        if(focus) keep_selection(&editor,source,updated,focus,argc==5);
        /* The rendered view may already contain CRLF. Use exact UTF-8 bytes. */
        if(_setmode(_fileno(stdout),_O_BINARY)==-1 || fputs(updated,stdout)==EOF || fflush(stdout))
            om_fail("E_IO","보기 출력을 쓸 수 없습니다.");
        return 0;
    }
    /* Verify with the same parser, scope and type checker that run uses.
       A separate process owns each CLI operation. */
    reset_document();
    parse_document(updated); check_document();
    if(is_package && argc==6) save_checked_package(argv[argc-1]);
    else save_new_file(argv[argc-1],updated,source_has_bom);
    puts("저장했습니다.");
    return 0;
}
