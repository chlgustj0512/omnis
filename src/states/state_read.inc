/* Decode only guest offsets. Validate the descriptor independently, including
   matching the constructor sequence to the A2 discriminator. */
static const char *state_read_text(const unsigned char *ram,uint64_t address,uint64_t pc,const RomView *view) {
#ifdef OMNIS_RV_ROM
    if(view->data) {
        uint64_t offset=address-ROM_BASE;
        if((offset&7)||offset>=view->bytes||!view->starts[offset/8])
            rv_fault("E_RV_BOARD",pc,"글자의 시작 주소가 아닙니다.");
        return om_copy((const char *)view->data+offset+8,(size_t)rv_read(view->data+offset,8));
    }
#else
    (void)view;
#endif
    if(!address) return "E_RANGE";
    uint64_t off=address-RV_RAM;
    if((off&7)||off>ST_TEXT_BYTES-8)
        rv_fault("E_RV_BOARD",pc,"글자 위치가 저장 영역을 벗어났습니다.");
    uint64_t n=rv_read(ram+off,8);
    if(n>ST_TEXT_BYTES-off-8)
        rv_fault("E_RV_BOARD",pc,"글자 길이가 저장 영역을 벗어났습니다.");
    const char *s=(const char *)ram+off+8;
    if(n&&(memchr(s,0,(size_t)n)||!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,(int)n,NULL,0)))
        rv_fault("E_RV_BOARD",pc,"잘못된 UTF-8 글자입니다.");
    char *text=om_alloc((size_t)n+1);
    memcpy(text,s,(size_t)n); text[n]=0;
    return text;
}
static const char *state_report(const unsigned char *ram,uint64_t value,uint64_t tag,uint64_t flag,uint64_t pc,const RomView *view) {
    if(tag==ST_TEXT) return state_read_text(ram,value,pc,view);
    Buffer out={0};
    uint64_t path=tag>>8;
    int leaf=(int)(tag&255),depth=0,empty=0,close=0;
    while(path) {
        int code=(int)(path&7);
        if(depth>=RVST_MAX_DEPTH||empty||code<1||code>6||((flag>>depth)&1)!=(unsigned)!(code&1))
            rv_fault("E_RV_BOARD",pc,"중첩 상태와 경로가 다릅니다.");
        append(&out,variants[code].korean);
        if(code==V_NONE) empty=1;
        else { append(&out,"("); close++; }
        depth++;
        path>>=3;
    }
    if(!depth||(flag>>depth)||empty!=(leaf==RVST_EMPTY)||(empty&&value))
        rv_fault("E_RV_BOARD",pc,"상태 표시가 손상됐습니다.");
    if(leaf==ST_TEXT) json_string(&out,state_read_text(ram,value,pc,view));
    else if(leaf==RV_INT||leaf==RV_UINT) {
        int neg=leaf==RV_INT&&(value>>63);
        char buf[32];
        snprintf(buf,sizeof buf,"%s%llu",neg?"-":"",(unsigned long long)(neg?0-value:value));
        append(&out,buf);
    } else if((leaf==RV_BOOL||leaf==RV_TRUTH)&&value<=(unsigned)leaf)
        append(&out,value==2?"모름":value?"참":"거짓");
    else if(leaf>=64&&leaf<=127&&value<=fixed_mask(leaf-63)) {
        char digits[67];
        append(&out,bit_string(digits,leaf-63,value));
    } else if(!empty) rv_fault("E_RV_BOARD",pc,"이 경로의 값 형식이 맞지 않습니다.");
    while(close-->0) append(&out,")");
    return out.data;
}
