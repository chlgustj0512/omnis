/* Text values have passed UTF-8 validation at the input boundary. Match
   whole scalars, retaining the original byte index for diagnostics. */
static unsigned text_next_scalar(const char *s,unsigned n,unsigned *at) {
    unsigned first=(unsigned char)s[(*at)++];
    if(first<128) return first;
    unsigned extra=first<224?1:first<240?2:3;
    if(first<194||first>244||n-*at<extra)
        om_fail("E_UTF8","잘못된 글자 경계입니다.");
    unsigned cp=first&(63u>>extra);
    for(unsigned k=0;k<extra;++k) {
        unsigned b=(unsigned char)s[(*at)++];
        if((b&192)!=128) om_fail("E_UTF8","잘못된 글자 경계입니다.");
        cp=(cp<<6)|(b&63);
    }
    if(cp>0x10ffff||(cp>=0xd800&&cp<=0xdfff)||(extra==3&&cp<65536)||(extra==2&&cp<2048))
        om_fail("E_UTF8","잘못된 글자 값입니다.");
    return cp;
}
/* The byte length is the sentinel. The caller checks the starting boundary. */
static unsigned text_delimiter(Value input,unsigned n,unsigned start,Value choices) {
    unsigned m=text_bytes(choices);
    if(start==n||!m) return n;
    /* One bit per scalar. Allocate only populated 4096-point pages in
       the managed arena. ASCII delimiters need no temporary allocation. */
    unsigned char ascii[128]={0},**pages=NULL;
    for(unsigned pass=0;pass<2;++pass) {
        const char *s=pass?input.text:choices.text;
        unsigned size=pass?n:m,begin=pass?start:0,next=begin;
        for(unsigned at=begin;at<size;) {
            unsigned offset=at;
            if(offset>=next) { om_tick(); next+=64; }
            unsigned cp=text_next_scalar(s,size,&at);
            if(cp<128) {
                if(!pass) { ascii[cp]=1; continue; }
                if(!ascii[cp]) continue;
            } else {
                unsigned index=cp>>12,byte=(cp&4095)>>3,bit=1u<<(cp&7);
                if(!pass) {
                    if(!pages) pages=om_alloc((0x110000>>12)*sizeof(*pages));
                    if(!pages[index]) pages[index]=om_alloc(512);
                    pages[index][byte]|=bit;
                    continue;
                }
                if(!pages||!pages[index]||!(pages[index][byte]&bit)) continue;
            }
            return offset;
        }
    }
    return n;
}
static Value text_find_any(Type type,Value input,Value choices) {
    unsigned n=text_bytes(input),offset=text_delimiter(input,n,0,choices);
    if(offset==n) return (Value){.type=type,.tag=V_NONE};
    return some_item(type,(Value){.type=TY_INTEGER,.number={.word=1,.sign=offset!=0,.n=offset,.d=1}});
}
static Value text_ternary_value(ExprKind kind,Type type,Value input,Value middle,Value last) {
    if(kind==EX_TEXT_REPLACE) return text_replace(type,input,middle,last);
    unsigned n=text_bytes(input),start;
    if(!num_bounded_unsigned(middle.number,n,&start)||
       (start<n&&((unsigned char)input.text[start]&0xc0)==0x80))
        return (Value){.type=type,.tag=V_NONE};
    unsigned end=text_delimiter(input,n,start,last);
    if(!start&&end==n) return some_item(type,input);
    /* Interior pointers are neither independently owned nor NUL terminated. */
    unsigned size=end-start;
    for(unsigned i=0;i<size;i+=64) om_tick();
    /* Delimiter pages are dead before the result allocation. */
    char *out=size?text_buffer((size_t)size+1,NULL,NULL):NULL;
    if(size) memcpy(out,input.text+start,size);
    return some_item(type,(Value){.type=TY_TEXT,.text=size?out:"",.length=size});
}
