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
static Value text_find_any(Type type,Value input,Value choices) {
    unsigned n=text_bytes(input),m=text_bytes(choices);
    Value none={.type=type,.tag=V_NONE};
    if(!n||!m) return none;
    /* One bit per scalar. Allocate only populated 4096-point pages in
       the managed arena. ASCII delimiters need no temporary allocation. */
    unsigned char ascii[128]={0},**pages=NULL;
    for(unsigned pass=0;pass<2;++pass) {
        const char *s=pass?input.text:choices.text;
        unsigned size=pass?n:m,next=0;
        for(unsigned at=0;at<size;) {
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
            return some_item(type,(Value){.type=TY_INTEGER,.number={.word=1,.sign=offset!=0,.n=offset,.d=1}});
        }
    }
    return none;
}
