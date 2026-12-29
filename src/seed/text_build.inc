/* The expression evaluator roots ternary operands and both bytecode
   engines publish the live stack. A unary expression can still hold its
   freshly built list only in C. Zero cells retain the raw match table
   without interpreting its bytes as Values. Collect only at a known
   allocation boundary, never in the general allocator. */
static void *text_buffer(size_t bytes,const Value *list,const void *table) {
    if(bytes<=SIZE_MAX-sizeof(Allocation) && bytes+sizeof(Allocation)>available_bytes()) {
        GcRoot keep;
        gc_push(&keep,list?list:table,list?1:0);
#ifdef OM_LIST_BUFFERS
        gc_room(bytes+sizeof(Allocation));
#else
        gc_collect();
#endif
        gc_pop(&keep);
    }
    return om_alloc(bytes);
}
/* Join immutable values once. The sum cannot silently wrap or be truncated.
   A decoded byte list must meet the same NUL-free UTF-8 invariant as literals. */
static Value text_join(Value list) {
    size_t total=0;
    for(unsigned i=0;i<list.length;++i) {
        unsigned n=text_bytes(TEXT_ITEM(list,i));
        if(n>=MEMORY_LIMIT-total) om_fail("E_RESOURCE","합친 글자가 실행기 메모리 한도를 넘습니다.");
        total+=n;
    }
    if(!total) return (Value){.type=TY_TEXT,.text=""};
    if(list.length==1) return TEXT_ITEM(list,0);
    char *s=text_buffer(total+1,&list,NULL),*dst=s;
    for(unsigned i=0;i<list.length;++i) {
        Value v=TEXT_ITEM(list,i); unsigned n=text_bytes(v);
        memcpy(dst,v.text,n); dst+=n;
    }
    return (Value){.type=TY_TEXT,.text=s,.length=(unsigned)total};
}
static Value text_decode(Type result,Value list) {
    char *s=text_buffer((size_t)list.length+1,&list,NULL);
    for(unsigned i=0;i<list.length;++i) {
        unsigned part;
        if(!num_bounded_unsigned(TEXT_ITEM(list,i).number,255,&part))
            return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_BYTE_RANGE"};
        if(!part) return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_TEXT_NUL"};
        s[i]=(char)part;
    }
    if(list.length&&!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,(int)list.length,NULL,0))
        return (Value){.type=result,.tag=V_ERR,.inline_type=TY_TEXT,.text="E_UTF8"};
    return (Value){.type=result,.tag=V_OK,.inline_type=TY_TEXT,.text=s,.length=list.length};
}
/* Canonical spelling is shared with arguments, packages and diagnostics.
   Charge the language operation for every 16 base-10000 limbs (at most
   64 digits), without charging diagnostic output to the running code. */
static Value text_from_number(const char *op,Number n) {
    size_t limbs=n.word?1:n.num.n+n.den.n;
    for(size_t i=0;i<limbs;i+=16) om_tick();
    const char *text=equal(op,"exact_decimal")?num_decimal_text(n):num_text(n);
    return (Value){.type=TY_TEXT,.text=text,.length=(unsigned)strlen(text)};
}
