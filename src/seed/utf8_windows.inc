/* Windows adapters: UTF-8 file paths and identifier NFC. Replaced when the
   independent Omnis platform layer is available. String values stay unchanged. */
static wchar_t *wide(const char *s) {
    int n=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,-1,NULL,0);
    if(!n) om_fail("E_UTF8","올바른 UTF-8 텍스트가 아닙니다.");
    wchar_t *w=om_alloc((size_t)n*sizeof(wchar_t));
    MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,-1,w,n); return w;
}
static char *utf8(const wchar_t *w) {
    int n=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,w,-1,NULL,0,NULL,NULL);
    if(!n) om_fail("E_UTF8","올바른 유니코드 텍스트가 아닙니다.");
    char *s=om_alloc((size_t)n);
    WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,w,-1,s,n,NULL,NULL); return s;
}
static char *identifier(const char *s) {
    if(!*s) om_fail("E_NAME","빈 이름은 사용할 수 없습니다.");
    wchar_t *w=wide(s);
    int n=NormalizeString(NormalizationC,w,-1,NULL,0);
    if(n<=0) om_fail("E_UTF8","이름을 정규화할 수 없습니다.");
    wchar_t *normalized=om_alloc(((size_t)n+1)*sizeof(wchar_t));
    if(NormalizeString(NormalizationC,w,-1,normalized,n)<=0)
        om_fail("E_UTF8","이름을 정규화할 수 없습니다.");
    return utf8(normalized);
}
