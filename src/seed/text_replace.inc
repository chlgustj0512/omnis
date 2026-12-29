/* Exact UTF-8 matching. A valid nonempty needle cannot start or end inside
   a scalar. Restart after the match, never inside it or in the new text.
   Count first so a growing result needs only one allocation. */
static unsigned text_matches(Value input,Value needle,Value replacement,
                             const unsigned *prefix,char *out) {
    unsigned n=input.length,m=needle.length,r=replacement.length;
    unsigned used=0,matched=0,start=0,count=0;
    for(unsigned i=0;i<n;++i) {
        if(!(i%64)) om_tick();
        while(matched && needle.text[matched]!=input.text[i]) matched=prefix[matched-1];
        if(needle.text[matched]==input.text[i]) ++matched;
        if(matched!=m) continue;
        if(out) {
            unsigned keep=i+1-m-start;
            memcpy(out+used,input.text+start,keep);
            memcpy(out+used+keep,replacement.text,r);
            used+=keep+r;
        }
        ++count;
        start=i+1;
        matched=0;
    }
    if(out) memcpy(out+used,input.text+start,n-start);
    return count;
}
static Value text_replace(Type result,Value input,Value needle,Value replacement) {
    unsigned n=input.length=text_bytes(input);
    unsigned m=needle.length=text_bytes(needle);
    unsigned r=replacement.length=text_bytes(replacement);
    if(!m) return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_EMPTY"};
    Value answer={.type=result,.tag=V_OK,.inline_type=TY_TEXT,.text=input.text,.length=n};
    if(m>n) return answer;
    /* Prefix lengths bound the scan even for a very long repeated prefix.
       Temporary storage belongs to the same managed arena as the result. */
    unsigned *prefix=m>1?text_buffer(sizeof(unsigned)*(size_t)m,NULL,NULL):NULL;
    for(unsigned i=1,j=0;i<m;++i) {
        if(i%64==1) om_tick();
        while(j && needle.text[j]!=needle.text[i]) j=prefix[j-1];
        if(needle.text[j]==needle.text[i]) ++j;
        prefix[i]=j;
    }
    unsigned count=text_matches(input,needle,replacement,prefix,NULL);
    if(!count) return answer;
    size_t keep=n-count*m;
    if(keep>=MEMORY_LIMIT || r>(MEMORY_LIMIT-1-keep)/count)
        om_fail("E_RESOURCE","교체한 글자가 실행기 메모리 한도를 넘습니다.");
    size_t total=keep+(size_t)count*r;
    for(size_t i=0;i<total;i+=64) om_tick();
    char *out=text_buffer(total+1,NULL,prefix);
    text_matches(input,needle,replacement,prefix,out);
    answer.text=out;
    answer.length=(unsigned)total;
    return answer;
}
