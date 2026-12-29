/* Physical order is local to this document. Only Node addresses survive a
   subsequent library load or the sort into execution order. */
_Static_assert(OM_PATH_DEPTH==OM_ROW_DEPTH,"source row path capacity");
static int use_source_reader;
#ifdef OM_GROW_DOCUMENT
static OmSourceRow *source_rows;
#else
static OmSourceRow source_rows[MAX_NODES];
#endif
/* The seed checks mismatched bracket kinds when parsing the fields. Keep
   the reader's refusal sticky until then, including across linked units. */
static const char *rejected_source;
static OmSourceError rejected_layout;

static void require_row(int ok) {
    if(!ok) om_fail("E_LAYOUT_PROFILE","문장 위치표와 원문 또는 부모 번호가 일치하지 않습니다.");
}
static Node *row_parent(int first,int count,int offset) {
    int lo=0,hi=count;
    while(lo<hi) {
        int mid=lo+(hi-lo)/2;
        if(source_rows[mid].number_at<offset) lo=mid+1;
        else hi=mid;
    }
    require_row(lo<count && source_rows[lo].number_at==offset);
    return nodes[first+lo];
}
#ifdef OM_GROW_DOCUMENT
static int parse_source_rows(char *s,int header,int origin,int limit,OmSourceError *failure) {
    source_rows=om_alloc((size_t)limit*sizeof(*source_rows));
#else
static int parse_source_rows(char *s,int header,OmSourceError *failure) {
    int limit=MAX_NODES,origin=0;
#endif
    int bytes=(int)strlen(s),first=node_count;
    int count=om_source_rows(s,bytes,header,source_rows,limit,failure);
    if(count<0) return 0;
    WordEntry *cache[MAX_NODES]={0};
    int cursor=header,line=1+!!header;
    for(int k=0;k<count;++k) {
        OmSourceRow *r=&source_rows[k];
        document_line(task_run->site.file,line);
        require_row(cursor<=r->begin && r->begin<=r->number_at && r->number_at<r->end &&
                    (r->end==bytes || s[r->end]=='\n') && (!r->begin || s[r->begin-1]=='\n'));
        while(cursor<r->number_at) {
            require_row(space(s[cursor]));
            if(s[cursor]=='\n') { require_row(cursor<r->begin); ++line; }
            ++cursor;
        }
        require_row(line==r->line);
        task_run->site.line=line;
#ifdef OM_GROW_DOCUMENT
        require_statement_slot();
#else
        if(node_count==MAX_NODES) om_fail("E_RESOURCE","문장 수 한도를 넘었습니다.");
#endif
        /* Re-encode, never infer a second path from the source. */
        char path[OM_PATH_DEPTH*8+1];
        int len=0;
        for(int d=0;d<r->depth;++d)
            len+=snprintf(path+len,sizeof(path)-(size_t)len,"%s%d",d?"-":"",r->path[d]);
        require_row(len<r->end-cursor && !memcmp(s+cursor,path,(size_t)len) && space(s[cursor+len]));
        Node *n=om_alloc(sizeof(*n));
        n->source_start=r->begin-origin; n->source_end=r->end-origin;
        n->line=r->line; n->filename=task_run->site.file;
        n->depth=r->depth; memcpy(n->path,r->path,sizeof(n->path));
        n->path_text=om_copy(path,(size_t)len);
        cursor+=len;
        parse_native_statement(n,s+cursor,r->end-cursor,(size_t)(cursor-origin),edit_words?edit_words:cache);
        while(cursor<r->end) if(s[cursor++]=='\n') ++line;
    }
    while(cursor<bytes) { require_row(space(s[cursor])); ++cursor; }
    for(int k=0;k<count;++k) {
        int parent=source_rows[k].parent_at;
        if(parent>=0) nodes[first+k]->parent=row_parent(first,count,parent);
    }
    return 1;
}
