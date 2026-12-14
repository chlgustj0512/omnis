/* Compile unchanged against either release's number.h and number.c. */
#include "number.h"
#include <setjmp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned char *arena;
static size_t used;
static unsigned ticks, budget;
static jmp_buf failure;
static const char *error_code;
_Noreturn void om_fail(const char *code,const char *fmt,...) {
    (void)fmt;
    error_code=code; longjmp(failure,1);
}
void om_tick(void) { if(++ticks>budget) om_fail("E_RESOURCE",""); }
void *om_alloc(size_t bytes) {
    size_t n=(bytes+15)&~(size_t)15;
    if(n>32*1024*1024-used) abort();
    void *p=arena+used; used+=n; memset(p,0,n); return p;
}
char *om_copy(const char *s,size_t n) {
    char *p=om_alloc(n+1); memcpy(p,s,n); return p;
}
static Number parse(char *s) {
    char *d=strchr(s,'/');
    if(d) *d++=0;
    Number x=*s=='-'?num_neg(num_literal(s+1)):num_literal(s);
    if(d) x=num_binary("/",x,num_literal(d));
    return x;
}
static void check(char *a,char *op,char *b) {
    ticks=0; used=0;
    if(setjmp(failure)) { printf("%s %u\n",error_code,ticks); return; }
    Number x=parse(a);
    Number y=parse(b);
    if(*op=='?') {
        int cmp=num_compare(x,y);
        printf("%d %u\n",cmp,ticks);
    } else {
        Number z=num_binary(op,x,y);
        /* Perform a second operation to check that z does not borrow
           expired temporary digits. */
        (void)num_compare(y,x);
        printf("%s %u\n",num_text(z),ticks);
    }
}
int main(void) {
    arena=malloc(32*1024*1024);
    if(!arena) return 2;
    char a[8200],b[8200],op[2];
    int rc;
    while((rc=scanf("%8199s %1s %8199s %u",a,op,b,&budget))==4)
        check(a,op,b);
    free(arena);
    return rc==EOF?0:2;
}
