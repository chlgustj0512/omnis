/* Omnis store v1. All on-disk integers use explicit little-endian encoding. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
#include <inttypes.h>
#include <fcntl.h>
#include <io.h>

enum { PAGE=4096, END=PAGE-32, DATA=24, MAX_PAGES=16384, MAX_RECORDS=262144,
       MAX_KEY=255, INLINE_LIMIT=768, MAX_VALUE=16*1024*1024, MASK=160,
       LEAF=1, BRANCH=2, OVERFLOW=3, SCHEMA=0, USER=1, RECEIPT=2 };
typedef unsigned char Byte;
typedef struct { Byte b[PAGE]; } Page;
typedef struct { const Byte *p; uint32_t n; } Span;

static const char *phase="none";
static const wchar_t *temporary;
static HANDLE staged=INVALID_HANDLE_VALUE;
static _Noreturn void fail(const char *code) {
    if (staged!=INVALID_HANDLE_VALUE) {
        CloseHandle(staged);
        DeleteFileW(temporary);
    }
    fprintf(stderr,"{\"error\":\"%s\",\"commit\":\"%s\"}\n",code,phase);
    exit(2);
}

static void require(int ok) { if (!ok) fail("E_CORRUPT"); }
static void *alloc(size_t n,size_t bytes) {
    void *p=calloc(n?n:1,bytes);
    if (!p) fail("E_MEMORY");
    return p;
}
static uint32_t u16(const Byte *s) { return s[0]|(uint32_t)s[1]<<8; }
static uint32_t u32(const Byte *s) { return u16(s)|u16(s+2)<<16; }
static uint64_t u64(const Byte *s) { return u32(s)|(uint64_t)u32(s+4)<<32; }
static void w16(Byte *p,uint32_t v) { p[0]=(Byte)v; p[1]=(Byte)(v>>8); }
static void w32(Byte *p,uint32_t v) { w16(p,v); w16(p+2,v>>16); }
static void w64(Byte *p,uint64_t v) { w32(p,(uint32_t)v); w32(p+4,(uint32_t)(v>>32)); }
static int cmp(Span a,Span b) {
    int c=memcmp(a.p,b.p,a.n<b.n?a.n:b.n);
    return c?c:(a.n>b.n)-(a.n<b.n);
}
static char hexdigit(unsigned i) { return "0123456789abcdef"[i&15]; }
static void hex(const Byte *p,size_t n,char *out) {
    while (n--) { *out++=hexdigit(*p>>4); *out++=hexdigit(*p++); }
    *out=0;
}
static Span utf8(const wchar_t *s) {
    int n=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,s,-1,NULL,0,NULL,NULL);
    if (n<2 || n>MAX_KEY+1) fail("E_KEY");
    Byte *p=alloc(n,1);
    if (!WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,s,-1,(char *)p,n,NULL,NULL)) fail("E_KEY");
    return (Span){p,(uint32_t)n-1};
}
static void key_check(Span k) {
    if (!k.n || k.n>MAX_KEY || memchr(k.p,0,k.n) ||
        !MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,(const char *)k.p,(int)k.n,NULL,0)) fail("E_KEY");
}
static BCRYPT_ALG_HANDLE sha;
static void hash(const void *p,size_t n,Byte out[32]) {
    if (n>UINT32_MAX || BCryptHash(sha,NULL,0,(PUCHAR)p,(ULONG)n,out,32)<0) fail("E_HASH");
}
static void random_bytes(Byte *p,ULONG n) {
    if (BCryptGenRandom(NULL,p,n,BCRYPT_USE_SYSTEM_PREFERRED_RNG)<0) fail("E_RANDOM");
}
static void seal(Byte *p) { hash(p,END,p+END); }
static int sealed(const Byte *p) {
    Byte got[32]; hash(p,END,got);
    return !memcmp(got,p+END,32);
}
static int zeros(const Byte *p,size_t n) {
    for (size_t i=0;i<n;++i) if (p[i]) return 0;
    return 1;
}
