/* Read-only transport for the embedded 구간 module. No source evaluation.
   A page is assembled in memory and emitted only after all quotes verify. */
extern const char *om_span_code(size_t *);
enum { SPAN_COUNT=128, SPAN_WIDTH=64, SPAN_SIZE=1024, SPAN_BLOCK=2048, SPAN_FILE=1048576 };
typedef struct { unsigned a,b;const char *text; } SpanHit;
typedef struct { unsigned at,line,col,units; } SpanPoint;
typedef struct { Allocation *ptr;size_t used; } SpanMark;
static SpanMark span_mark(void) {return (SpanMark){allocations,allocated};}
static void span_release(SpanMark m) {
    discard_between(m.ptr,m.used,allocations,allocated);
    gc_begin();
}
static Value span_str(const char *s,unsigned len) {
    return (Value){.type=TY_TEXT,.text=s,.length=len};
}
static Value span_int(unsigned i) {
    return (Value){.type=TY_INTEGER,.number={.word=1,.sign=i!=0,.n=i,.d=1}};
}
static unsigned span_number(Value v) {
    unsigned n;
    if(v.type!=TY_INTEGER||!num_bounded_unsigned(v.number,2*SPAN_FILE+1,&n))
        om_fail("E_INTERNAL","구간 좌표가 잘못됐습니다.");
    return n;
}
static Value *span_run(const char *name,Value *args,int params,unsigned fields) {
    int slots[]={0,1,2,3,4,5};
    steps=0;
    int f=find_callable(name);
    if(functions[f].params!=params) om_fail("E_INTERNAL","구간 함수의 입력 수가 다릅니다.");
    (void)prepare_entry(f,1,args,NULL);
    Value r=run_prepared_entry(f,1,args,slots);
    if(r.tag!=V_OK) om_fail(unwrap(r).text,"원문과 구절의 위치 또는 내용이 일치하지 않습니다.");
    Value record=unwrap(r);
    if(record.length!=fields) om_fail("E_INTERNAL","구간 함수의 반환값이 다릅니다.");
    return record.storage->items;
}
static unsigned span_boundary(const char *s,unsigned n,unsigned at) {
    if(at>n) return n;
    while(at<n&&((unsigned char)s[at]&192)==128) ++at;
    return at;
}
static SpanPoint span_advance(Value file,SpanPoint p,unsigned at) {
    while(p.at<at) {
        unsigned end=span_boundary(file.text,at,p.at+SPAN_BLOCK);
        SpanMark m=span_mark();
        Value args[]={file,span_int(p.at),span_int(end),span_int(p.line),span_int(p.col),span_int(p.units)};
        Value *v=span_run("구간::옮기기",args,6,3);
        p=(SpanPoint){end,span_number(v[0]),span_number(v[1]),span_number(v[2])};
        span_release(m);
    }
    return p;
}
static void span_point(Buffer *out,SpanPoint p) {
    char buf[100];
    snprintf(buf,sizeof buf,"{\"line\":%u,\"column\":%u,\"utf16\":%u}",p.line,p.col,p.units);
    append(out,buf);
}
/* Blocks overlap by at least the length of the pattern minus one byte.
   Only report hits whose first byte belongs to this block. */
static unsigned span_search(const char *src,unsigned at,unsigned end,const char *q,SpanHit *hits,unsigned limit) {
    unsigned count=0,size=(unsigned)strlen(q);
    while(at+size<=end) {
        unsigned cut=span_boundary(src,end,at+SPAN_BLOCK);
        unsigned stop=span_boundary(src,end,cut+size-1);
        SpanMark m=span_mark();
        Value args[]={span_str(om_copy(src+at,stop-at),stop-at),span_str(q,size),span_int(0),span_int(limit+1-count)};
        Value list=span_run("구간::찾기",args,4,2)[0];
        for(unsigned i=0;i<list.length;i++) {
            unsigned a=at+span_number(list.storage->items[i]);
            if(a>=cut) break;
            hits[count++]=(SpanHit){a,a+size,q};
            if(count>limit) break;
        }
        span_release(m);
        if(count>limit) break;
        at=cut;
    }
    return count;
}
static void span_arg_error(void) {
    om_fail("E_ARGUMENT","omnis spans (파일 | --text 원문) [--within 문장] (--find 구절 [--limit 1..128] [--from 위치] | --quote 시작 끝 구절 ...) [--expect-sha256 지문] [--context 0..64]");
}
static unsigned span_uint(const wchar_t *s,unsigned max) {
    if(!*s) span_arg_error();
    unsigned n=0;
    while(*s) {
        if(*s<L'0'||*s>L'9') span_arg_error();
        n=n*10+(unsigned)(*s++-L'0');
        if(n>max) span_arg_error();
    }
    return n;
}
static const char *span_phrase(const wchar_t *s) {
    const char *t=utf8(s);
    if(!*t||strlen(t)>SPAN_SIZE) span_arg_error();
    return t;
}
static int portable_spans(int argc,wchar_t **argv) {
    if(argc<5) span_arg_error();
    int literal=!wcscmp(argv[2],L"--text");
    const char *within=NULL,*expected=NULL,*query=NULL;
    unsigned width=12,count=0,limit=32,from=0;
    int has_width=0,has_limit=0,has_from=0;
    SpanHit hits[SPAN_COUNT+1];
    for(int i=literal?4:3;i<argc;) {
        const wchar_t *flag=argv[i++];
        if(i>=argc) span_arg_error();
        if(!wcscmp(flag,L"--within")&&!literal&&!within) within=utf8(argv[i++]);
        else if(!wcscmp(flag,L"--expect-sha256")&&!expected) expected=utf8(argv[i++]);
        else if(!wcscmp(flag,L"--find")&&!query) query=span_phrase(argv[i++]);
        else if(!wcscmp(flag,L"--limit")&&!has_limit++) limit=span_uint(argv[i++],SPAN_COUNT);
        else if(!wcscmp(flag,L"--from")&&!has_from++) from=span_uint(argv[i++],SPAN_FILE);
        else if(!wcscmp(flag,L"--context")&&!has_width++) width=span_uint(argv[i++],SPAN_WIDTH);
        else if(!wcscmp(flag,L"--quote")&&i+2<argc&&count<SPAN_COUNT) {
            unsigned a=span_uint(argv[i++],SPAN_FILE);
            unsigned b=span_uint(argv[i++],SPAN_FILE);
            if(a>=b||(count&&a<hits[count-1].b)) om_fail("E_RANGE","인용은 빈 구간 없이 원문 순서로 겹치지 않게 지정하세요.");
            hits[count++]=(SpanHit){a,b,span_phrase(argv[i++])};
        } else span_arg_error();
    }
    if((query&&count)||(!query&&(!count||has_limit||has_from))||!limit) span_arg_error();
    if((count||has_from)&&!expected) om_fail("E_REVISION","인용과 이어 찾기에는 원문 지문이 필요합니다.");
    char *raw;
    size_t bytes;
    if(literal) {raw=utf8(argv[3]);bytes=strlen(raw);}
    else raw=read_file_bytes(utf8(argv[2]),within?ONS_LIMIT:SPAN_FILE,&bytes);
    const char *sha=revision_hash(raw,bytes);
    if(expected&&!equal(expected,sha)) om_fail("E_REVISION","조회 대상의 원문 지문이 다릅니다.");
    open_standalone_checker(NULL,NULL);
    char *src=literal?raw:source_text(raw,bytes);
    unsigned bom=(unsigned)(src-raw),lo=bom,hi=(unsigned)bytes;
    int packed=0;
    Buffer out={0};
    append(&out,"{\"format\":\"omnis-spans/1\",\"fileSha256\":");json_string(&out,sha);
    if(within) {
        char *doc=check_text_document(om_copy(src,bytes-bom),&packed);
        if(packed) {
            raw=doc;bytes=strlen(raw);bom=0;
            append(&out,",\"packageId\":");json_string(&out,package_id);
            append(&out,",\"revision\":");json_string(&out,loaded_revision);
            append(&out,",\"decodedSha256\":");json_string(&out,revision_hash(doc,bytes));
        }
        Node *n=node_with_id(within);
        if(!n) for(int j=0;j<node_count;++j)
            if(equal(within,nodes[j]->path_text)) {n=nodes[j];break;}
        if(!n) om_fail("E_ID","원문에서 해당 문장을 찾을 수 없습니다.");
        const OmSourceRow *row=source_rows+n->document_index;
        lo=bom+row->begin;hi=bom+row->end;
        append(&out,",\"scope\":");write_source_row(&out,n,doc,(int)bom,0,LOCATE_SOURCE,NULL);
    }
    if(bytes>SPAN_FILE||hi>bytes||lo>hi) om_fail("E_RESOURCE","원문 범위가 한도를 넘습니다.");
    if(!has_from) from=lo;
    if(from<lo||from>hi) om_fail("E_RANGE","검색 시작점이 원문 범위 밖입니다.");
    if(span_boundary(raw,hi,from)!=from) om_fail("E_BOUNDARY","글자의 중간에서 시작할 수 없습니다.");
    append(&out,",\"coordinates\":");json_string(&out,literal?"text":packed?"decoded-omni":"file");
    reset_document();active_lock=NULL;prepare_commands=NULL;core_function_count=0;obc_proof_work=0;steps=0;
    size_t len;
    const char *code=om_span_code(&len);
    load_obc(code,len);
    append(&out,",\"engine\":");json_string(&out,revision_hash(code,len));
    if(query) count=span_search(raw,from,hi,query,hits,limit);
    else limit=count;
    append(&out,",\"results\":[");
    Value file=span_str(raw,(unsigned)bytes),scope=span_str(om_copy(raw+lo,hi-lo),hi-lo);
    SpanPoint cur={bom,1,1,0};
    char buf[160];
    for(unsigned i=0;i<count&&i<limit;i++) {
        SpanHit hit=hits[i];
        if(hit.a<lo||hit.b>hi) om_fail("E_RANGE","인용이 지정한 문장 범위를 벗어났습니다.");
        SpanMark m=span_mark();
        Value args[]={scope,span_int(hit.a-lo),span_int(hit.b-lo),span_str(hit.text,(unsigned)strlen(hit.text)),span_int(width)};
        Value *v=span_run("구간::문맥",args,5,4);
        unsigned a=span_number(v[0])+lo,b=span_number(v[1])+lo;
        Allocation *end=allocations;size_t used=allocated;
        snprintf(buf,sizeof buf,"%s{\"byteRange\":[%u,%u],\"contextRange\":[%u,%u],\"text\":",i?",":"",hit.a,hit.b,a,b);
        append(&out,buf);json_string(&out,hit.text);
        append(&out,",\"left\":");json_string(&out,v[2].text);
        append(&out,",\"right\":");json_string(&out,v[3].text);
        discard_between(m.ptr,m.used,end,used);gc_begin();
        cur=span_advance(file,cur,hit.a);
        append(&out,",\"start\":");span_point(&out,cur);
        append(&out,",\"end\":");span_point(&out,span_advance(file,cur,hit.b));
        append(&out,"}");
    }
    append(&out,"],\"next\":");
    if(count>limit) {
        snprintf(buf,sizeof buf,"{\"state\":\"more\",\"byte\":%u}",hits[limit].a);
        append(&out,buf);
    } else append(&out,"{\"state\":\"none\"}");
    append(&out,"}");
    if(puts(out.data)==EOF||fflush(stdout)) om_fail("E_IO","원문 위치를 쓸 수 없습니다.");
    return 0;
}
