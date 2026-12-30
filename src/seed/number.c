#include "number.h"
#include <stdio.h>
#include <string.h>
#include <inttypes.h>

#define BASE 10000u
#define MAX_LIMBS 1024u
/* 4096 decimal digits per intermediate magnitude is a seed resource budget,
   not an integer wraparound boundary or a permanent language restriction. */
static void magnitude_limit(void) {
    om_fail("E_RESOURCE", "정확한 수의 임시 저장 한도(4096자리)를 넘었습니다.");
}
static void check_length(size_t n) { if (n > MAX_LIMBS) magnitude_limit(); }
static uint32_t *digit_space(NumberRoom *room,size_t n) {
    size_t bytes=n*sizeof(uint32_t);
    if(room && room->prepare) room->prepare(room,bytes);
    return om_alloc(bytes);
}
static Big fresh(NumberRoom *room, size_t n) {
    check_length(n);
    Big x = {n, digit_space(room,n ? n : 1)};
    return x;
}
/* Reserve a guard for a possible carry, not an extra significant digit.
   Trial products never escape. Check each published magnitude after trimming. */
static Big guarded(NumberRoom *room, size_t n) {
    check_length(n);
    Big x = {n+1, digit_space(room,n+1)};
    return x;
}
static Big trim(Big a) { while (a.n && !a.d[a.n-1]) --a.n; return a; }
static Big finished(Big a) { a=trim(a); check_length(a.n); return a; }
static Big small(NumberRoom *room, uint32_t x) {
    Big a = fresh(room,x >= BASE ? 2 : 1);
    a.d[0] = x % BASE;
    if (a.n == 2) a.d[1] = x / BASE;
    return trim(a);
}
static int cmp(Big a, Big b) {
    if (a.n != b.n) return a.n > b.n ? 1 : -1;
    for (size_t i = a.n; i--;) if (a.d[i] != b.d[i]) return a.d[i] > b.d[i] ? 1 : -1;
    return 0;
}
static Big add(NumberRoom *room, Big a, Big b) {
    size_t n = a.n > b.n ? a.n : b.n;
    Big c = guarded(room,n); uint32_t carry = 0;
    for (size_t i = 0; i < n; ++i) {
        uint32_t t = carry + (i < a.n ? a.d[i] : 0) + (i < b.n ? b.d[i] : 0);
        c.d[i] = t % BASE; carry = t / BASE;
    }
    c.d[n] = carry; return finished(c);
}
static Big sub(NumberRoom *room, Big a, Big b) {
    Big c = fresh(room,a.n); int64_t borrow = 0;
    for (size_t i = 0; i < a.n; ++i) {
        int64_t t = (int64_t)a.d[i] - (i < b.n ? b.d[i] : 0) - borrow;
        borrow = t < 0; if (borrow) t += BASE;
        c.d[i] = (uint32_t)t;
    }
    return trim(c);
}
/* Only the magnitude limit is recoverable. Memory and step faults still
   stop the program at the original expression. */
static int try_mul(NumberRoom *room, Big a, Big b, Big *out) {
    if (!a.n || !b.n) { *out=small(room,0); return 1; }
    if (a.n + b.n - 1 > MAX_LIMBS) return 0;
    Big c = guarded(room,a.n + b.n - 1);
    for (size_t i = 0; i < a.n; ++i) {
        om_tick(); uint64_t carry = 0;
        for (size_t j = 0; j < b.n; ++j) {
            uint64_t t = c.d[i+j] + (uint64_t)a.d[i] * b.d[j] + carry;
            c.d[i+j] = (uint32_t)(t % BASE); carry = t / BASE;
        }
        c.d[i+b.n] = (uint32_t)carry;
    }
    c=trim(c);
    if(c.n>MAX_LIMBS) return 0;
    *out=c;
    return 1;
}
static Big mul(NumberRoom *room, Big a, Big b) {
    Big p;
    if(!try_mul(room,a,b,&p)) magnitude_limit();
    return p;
}
/* One division for quotient, remainder and reduction. A row and trial
   product need at most the smaller width plus one carry. Reuse them only
   for non-increasing widths and never alias a live operand. */
static Big divide(NumberRoom *room, Big a, Big b, Big *qout, Big *row, Big *probe) {
    if (!b.n) om_fail("E_ZERO_DIVIDE", "0으로 나눌 수 없습니다.");
    size_t width = a.n < b.n ? a.n : b.n;
    if (!row->d) *row = guarded(room,width);
    Big r = *row;
    /* The first b.n-1 digits cannot reach b. Charge their bulk copy
       per 16 limbs, then every actual quotient position, including zeros. */
    size_t prefix = a.n < b.n ? a.n : b.n - 1;
    for (size_t i = 0; i < prefix; i += 16) om_tick();
    r.n = prefix;
    if (prefix) memcpy(r.d, a.d + (a.n - prefix), prefix * sizeof(*r.d));
    if (qout) *qout = fresh(room,a.n - prefix);
    for (size_t pos = a.n - prefix; pos--;) {
        om_tick();
        memmove(r.d + 1, r.d, r.n * sizeof(uint32_t));
        r.d[0] = a.d[pos]; ++r.n; r = trim(r);
        if (cmp(r,b) < 0) {
            if (qout) qout->d[pos] = 0;
            continue;
        }
        if (!probe->d) *probe = guarded(room,width);
        Big trial = *probe;
        uint32_t lo = 1, hi = BASE - 1, best = 0;
        while (lo <= hi) {
            uint32_t mid = lo + (hi-lo)/2; uint64_t carry = 0;
            for (size_t j = 0; j < b.n; ++j) {
                uint64_t t = (uint64_t)b.d[j] * mid + carry;
                trial.d[j] = (uint32_t)(t % BASE); carry = t / BASE;
            }
            trial.d[b.n] = (uint32_t)carry; trial.n = b.n + 1; trial = trim(trial);
            if (cmp(trial, r) <= 0) { best = mid; lo = mid + 1; }
            else hi = mid - 1;
        }
        if (qout) qout->d[pos] = best;
        uint64_t carry = 0; int64_t borrow = 0;
        for (size_t j = 0; j < r.n; ++j) {
            uint64_t t = (j < b.n ? (uint64_t)b.d[j] * best : 0) + carry;
            carry = t / BASE;
            int64_t v = (int64_t)r.d[j] - (int64_t)(t % BASE) - borrow;
            borrow = v < 0; if (borrow) v += BASE; r.d[j] = (uint32_t)v;
        }
        r = trim(r);
    }
    if (qout) *qout = trim(*qout);
    return finished(r);
}
static Big divmod(NumberRoom *room, Big a, Big b, Big *q) {
    Big row = {0}, probe = {0};
    return divide(room,a,b,q,&row,&probe);
}
static Big quotient(NumberRoom *room, Big a, Big b) { Big q; divmod(room,a,b,&q); return q; }
static Big gcd(NumberRoom *room, Big a, Big b) {
    /* Two preceding remainders can still be inputs. Only the third
       slot is free for the next remainder. Never write to the originals. */
    Big rows[3] = {0}, probe = {0};
    size_t next = 0;
    while (b.n) {
        Big r = divide(room,a,b,NULL,&rows[next],&probe);
        a=b; b=r;
        next=(next+1)%3;
    }
    return a;
}
static int is_one(Big a) { return a.n == 1 && a.d[0] == 1; }
static Number pair(int sign, uint64_t n, uint64_t d) {
    return (Number){.sign=n?sign:0,.word=1,.n=n,.d=n?d:1};
}
static int fits(Big a, uint64_t *p) {
    if(a.n>5) return 0;
    uint64_t r=0;
    for(size_t i=a.n;i--;) {
        if(r>(UINT64_MAX-a.d[i])/BASE) return 0;
        r=r*BASE+a.d[i];
    }
    *p=r; return 1;
}
typedef struct { uint32_t n[5],d[5]; } Scratch;
static Big widen(uint64_t x, uint32_t *digits) {
    size_t k=0;
    while(x) { digits[k++]=(uint32_t)(x%BASE); x/=BASE; }
    return (Big){k,digits};
}
static Number expanded(Number a, Scratch *s) {
    if(!a.word) return a;
    return (Number){.sign=a.sign,.num=widen(a.n,s->n),.den=widen(a.d,s->d)};
}
/* Keep the native word charge per dividend or left operand digit. */
static void charge(uint64_t x) {
    while(x) { om_tick(); x/=BASE; }
}
static Number reduced(int sign, uint64_t n, uint64_t d) {
    if(!d) om_fail("E_ZERO_DIVIDE","0으로 나눌 수 없습니다.");
    if(n && d!=1) {
        uint64_t x=n,y=d;
        while(y) { charge(x); uint64_t r=x%y; x=y; y=r; }
        if(x!=1) { charge(n); charge(d); n/=x; d/=x; }
    }
    return pair(sign,n,d);
}
static int product(uint64_t x,uint64_t y,uint64_t *out) {
    if(y && x>UINT64_MAX/y) return 0;
    *out=x*y; return 1;
}
/* A failed width check must have no effects, including on the budget.
   Retry the original operands in the existing multi-limb implementation. */
static int word_binary(char op,Number a,Number b,Number *out) {
    uint64_t x=a.n,y=b.n,d=a.d;
    if(op=='+') {
        if(a.d!=b.d && (!product(x,b.d,&x) || !product(y,a.d,&y) ||
                        !product(a.d,b.d,&d))) return 0;
        if(a.sign==b.sign && x>UINT64_MAX-y) return 0;
        if(a.d!=b.d) { charge(a.n); charge(b.n); charge(a.d); }
        if(a.sign==b.sign) *out=reduced(a.sign,x+y,d);
        else if(x>=y) *out=reduced(a.sign,x-y,d);
        else *out=reduced(b.sign,y-x,d);
    } else if(op=='*'||op=='/') {
        uint64_t u=op=='*'?b.n:b.d,v=op=='*'?b.d:b.n;
        if(!product(x,u,&x) || !product(d,v,&d)) return 0;
        if(u) charge(a.n);
        if(v) charge(a.d);
        *out=reduced(a.sign*b.sign,x,d);
    } else if(op=='%' && a.d==1 && b.d==1) {
        if(!y) om_fail("E_ZERO_DIVIDE","0으로 나눌 수 없습니다.");
        charge(x);
        *out=pair(a.sign,x%y,1);
    } else return 0;
    return 1;
}
int num_nonnegative_i64(Number a,uint64_t *out) {
    if(a.sign<0||!num_is_integer(a)) return 0;
    if(a.word) *out=a.n;
    else if(!fits(a.num,out)) return 0;
    return *out<=INT64_MAX;
}
int num_bounded_unsigned(Number a,unsigned limit,unsigned *out) {
    if(a.word) {
        if(a.sign<0 || a.d!=1 || a.n>limit) return 0;
        *out=(unsigned)a.n; return 1;
    }
    if(a.sign<0||!is_one(a.den)) return 0;
    unsigned value=0;
    for(size_t i=a.num.n;i--;) {
        unsigned digit=a.num.d[i];
        if(digit>limit || value>(limit-digit)/BASE) return 0;
        value=value*BASE+digit;
    }
    *out=value; return 1;
}
static Number normalized(NumberRoom *room, int sign, Big n, Big d) {
    if (!d.n) om_fail("E_ZERO_DIVIDE", "0으로 나눌 수 없습니다.");
    if (!n.n) return pair(0,0,1);
    uint64_t x,y;
    if(fits(n,&x) && fits(d,&y)) return reduced(sign,x,y);
    if (!is_one(d)) {
        Big g = gcd(room,n,d);
        if (!is_one(g)) {
            n=quotient(room,n,g); d=quotient(room,d,g);
            if(fits(n,&x) && fits(d,&y)) return pair(sign,x,y);
        }
    }
    return (Number){.sign=sign,.num=n,.den=d};
}
static Big digits(const char *s, size_t n) {
    Big a=fresh(NULL,(n+3)/4); size_t pos=n;
    for (size_t i=0; pos; ++i) {
        size_t begin=pos>4 ? pos-4 : 0; uint32_t v=0;
        for (size_t j=begin;j<pos;++j) v=v*10+(uint32_t)(s[j]-'0');
        a.d[i]=v; pos=begin;
    }
    return trim(a);
}
static Big power10(size_t n) {
    Big a=fresh(NULL,n/4+1); uint32_t v=1;
    for(size_t i=0;i<n%4;++i) v*=10;
    a.d[n/4]=v; return a;
}
Number num_literal(const char *s) {
    size_t length=strlen(s), count=0, decimals=0; int dot=0, exponent=0, esign=1;
    if(length && length<=20) {
        uint64_t x=0;
        size_t j=0;
        for(;j<length;++j) {
            unsigned digit=(unsigned)(s[j]-'0');
            if(digit>9 || x>(UINT64_MAX-digit)/10) break;
            x=x*10+digit;
        }
        if(j==length) return pair(1,x,1);
    }
    char *buf=om_alloc(length+1); size_t i=0;
    for(;s[i] && s[i]!='e' && s[i]!='E';++i) {
        if(s[i]=='.') { if(dot) om_fail("E_NUMBER","잘못된 수 표기입니다."); dot=1; continue; }
        if(s[i]<'0'||s[i]>'9') om_fail("E_NUMBER","잘못된 수 표기입니다.");
        buf[count++]=s[i]; if(dot) ++decimals;
    }
    if(s[i]) {
        ++i; if(s[i]=='+'||s[i]=='-') { if(s[i]=='-') esign=-1; ++i; }
        if(!s[i]) om_fail("E_NUMBER","지수에 정수가 필요합니다.");
        for(;s[i];++i) {
            if(s[i]<'0'||s[i]>'9') om_fail("E_NUMBER","지수 표기가 잘못됐습니다.");
            if(exponent>4096) om_fail("E_RESOURCE","지수 표기의 자원 한도를 넘었습니다.");
            exponent=exponent*10+(s[i]-'0');
        }
    }
    if(!count) om_fail("E_NUMBER","수에 숫자가 필요합니다.");
    int scale=(int)decimals-esign*exponent;
    if(scale>4095||scale< -4095) om_fail("E_RESOURCE","소수 자릿수의 자원 한도를 넘었습니다.");
    Big n=digits(buf,count), d=small(NULL,1);
    if(scale>0) d=power10((size_t)scale);
    else if(scale<0) n=mul(NULL,n,power10((size_t)-scale));
    return normalized(NULL,1,n,d);
}
Number num_neg(Number a) { a.sign=-a.sign; return a; }
int num_is_integer(Number a) { return a.word?a.d==1:is_one(a.den); }
/* Keep the original cost whenever the direct products fit. Otherwise use
   b.den/g and a.den/g as the scales, with g = gcd(a.den,b.den).
   Comparison needs only aligned numerators, never a new denominator. */
static void align_fractions(NumberRoom *room, Number a,Number b,Big *x,Big *y,Big *den) {
    if(try_mul(room,a.num,b.den,x) && try_mul(room,b.num,a.den,y) &&
       (!den || try_mul(room,a.den,b.den,den))) return;
    Big g=gcd(room,a.den,b.den);
    if(is_one(g)) magnitude_limit();
    Big left=quotient(room,b.den,g),right=quotient(room,a.den,g);
    *x=mul(room,a.num,left);
    *y=mul(room,b.num,right);
    if(den) *den=mul(room,a.den,left);
}
static void cancel_pair(NumberRoom *room, Big *x,Big *y) {
    if(is_one(*x)||is_one(*y)) return;
    Big g=gcd(room,*x,*y);
    if(!is_one(g)) {
        *x=quotient(room,*x,g);
        *y=quotient(room,*y,g);
    }
}
/* Inputs are reduced. Only factors across the two fractions can cancel.
   Keep the direct path and its charges when both products fit. */
static Number multiply_fractions(NumberRoom *room, Number a,Number b) {
    int sign=a.sign*b.sign;
    Big n,d;
    if(try_mul(room,a.num,b.num,&n) && try_mul(room,a.den,b.den,&d))
        return normalized(room,sign,n,d);
    cancel_pair(room,&a.num,&b.den);
    cancel_pair(room,&b.num,&a.den);
    n=mul(room,a.num,b.num);
    d=mul(room,a.den,b.den);
    uint64_t x,y;
    if(fits(n,&x) && fits(d,&y)) return pair(sign,x,y);
    return (Number){.sign=sign,.num=n,.den=d};
}
int num_compare(Number a, Number b) {
    if(a.sign!=b.sign) return a.sign>b.sign?1:-1;
    if(a.word && b.word) {
        uint64_t x=a.n,y=b.n;
        if(a.d==b.d) return a.sign*((x>y)-(x<y));
        if(product(a.n,b.d,&x) && product(b.n,a.d,&y)) {
            charge(a.n); charge(b.n);
            return a.sign*((x>y)-(x<y));
        }
    }
    Scratch left,right;
    a=expanded(a,&left); b=expanded(b,&right);
    if(cmp(a.den,b.den)==0) return a.sign*cmp(a.num,b.num);
    Big x,y;
    align_fractions(NULL,a,b,&x,&y,NULL);
    return a.sign*cmp(x,y);
}
Number num_binary(const char *op, Number a, Number b) {
    return num_binary_in(NULL,op,a,b);
}
Number num_binary_in(NumberRoom *room,const char *op,Number a,Number b) {
    if(!strcmp(op,"-")) { b=num_neg(b); op="+"; }
    if(!strcmp(op,"^")) {
        if(!num_is_integer(b)) om_fail("E_TYPE","씨앗 실행기의 지수는 정수여야 합니다.");
        unsigned e;
        if(!num_bounded_unsigned(b.sign<0?num_neg(b):b,100000,&e))
            om_fail("E_RESOURCE","지수 계산의 자원 한도를 넘었습니다.");
        Number r=pair(1,1,1);
        if(!a.sign && !b.sign) om_fail("E_DOMAIN","0의 0제곱은 씨앗 실행기에서 정의하지 않습니다.");
        if(b.sign<0) {
            if(!a.sign) om_fail("E_ZERO_DIVIDE","0의 음수 제곱은 계산할 수 없습니다.");
            if(a.word) a=pair(a.sign,a.d,a.n);
            else { Big t=a.num; a.num=a.den; a.den=t; }
        }
        while(e) { om_tick(); if(e&1) r=num_binary_in(room,"*",r,a); e>>=1; if(e) a=num_binary_in(room,"*",a,a); }
        return r;
    }
    if(!strcmp(op,"+")) { if(!a.sign) return b; if(!b.sign) return a; }
    Number w;
    if(a.word && b.word && *op && !op[1] && word_binary(*op,a,b,&w)) return w;
    Scratch left,right;
    a=expanded(a,&left); b=expanded(b,&right);
    if(!strcmp(op,"+")) {
        Big an=a.num,bn=b.num,d=a.den;
        if(cmp(a.den,b.den)!=0) {
            align_fractions(room,a,b,&an,&bn,&d);
        } else if(d.d==left.d) {
            /* A shared denominator is the only operand that can escape
               this call. Reuse the arena operand, or make a lasting copy. */
            d=b.den;
            if(is_one(d)) {
                /* All input Bigs are read-only; only fresh results are
                   mutated. One denominator suffices for every integer. */
                static uint32_t one=1;
                d=(Big){1,&one};
            } else if(d.d==right.d) {
                d=fresh(room,b.den.n);
                memcpy(d.d,b.den.d,d.n*sizeof(*d.d));
            }
        }
        if(a.sign==b.sign) return normalized(room,a.sign,add(room,an,bn),d);
        int c=cmp(an,bn);
        return c>=0 ? normalized(room,a.sign,sub(room,an,bn),d) : normalized(room,b.sign,sub(room,bn,an),d);
    }
    if(!strcmp(op,"/")) {
        if(!b.sign) om_fail("E_ZERO_DIVIDE","0으로 나눌 수 없습니다.");
        Big t=b.num; b.num=b.den; b.den=t;
        return multiply_fractions(room,a,b);
    }
    if(!strcmp(op,"*")) return multiply_fractions(room,a,b);
    if(!strcmp(op,"%")) {
        if(!num_is_integer(a)||!num_is_integer(b)) om_fail("E_TYPE","나머지는 정수끼리 계산합니다.");
        return normalized(room,a.sign,divmod(room,a.num,b.num,NULL),small(room,1));
    }
    om_fail("E_INTERNAL","알 수 없는 수 연산입니다.");
}
static char *big_text(Big a) {
    char *s=om_alloc(a.n*4+2); if(!a.n) { strcpy(s,"0"); return s; }
    size_t p=(size_t)sprintf(s,"%u",a.d[a.n-1]);
    for(size_t i=a.n-1;i--;) p+=(size_t)sprintf(s+p,"%04u",a.d[i]);
    return s;
}
char *num_text(Number a) {
    if(a.word) {
        char buf[44];
        int p=sprintf(buf,"%s%" PRIu64,a.sign<0?"-":"",a.n);
        if(a.d!=1) p+=sprintf(buf+p,"/%" PRIu64,a.d);
        return om_copy(buf,(size_t)p);
    }
    char *n=big_text(a.num), *d=big_text(a.den);
    char *s=om_alloc(strlen(n)+strlen(d)+3);
    if(is_one(a.den)) sprintf(s,"%s%s",a.sign<0?"-":"",n);
    else sprintf(s,"%s%s/%s",a.sign<0?"-":"",n,d);
    return s;
}

/* Presentation only. The reduced denominator must divide 10^scale.
   Cancel factors of ten and move any missing factors of two or five
   into the coefficient. Stop before violating either limit of the reader:
   4096 digits including the leading zero, and 4095 fractional places.
   A longer or repeating expansion keeps the original exact spelling. */
char *num_decimal_text(Number a) {
    if(num_is_integer(a)) return num_text(a);
    Scratch scratch;
    Number parts=expanded(a,&scratch);
    Big den=parts.den;
    if(den.d[0]%2 && den.d[0]%5) return num_text(a);
    if(!a.word) {
        den=fresh(NULL,den.n);
        memcpy(den.d,a.den.d,den.n*sizeof(*den.d));
    }
    /* For each factor 2 or 5 removed, the multiplier is at most the
       cube of that factor. Five limbs per word therefore need at most
       twenty limbs in all. Never modify either borrowed magnitude. */
    uint32_t local[20];
    size_t capacity=parts.num.n+3*den.n;
    if(capacity>MAX_LIMBS) capacity=MAX_LIMBS;
    Big num={parts.num.n,capacity<=20?local:om_alloc(capacity*sizeof(*num.d))};
    memcpy(num.d,parts.num.d,num.n*sizeof(*num.d));
    size_t scale=0;
    while(!is_one(den)) {
        if(!den.d[0]) {
            ++den.d; --den.n; scale+=4;
            if(scale>=4*MAX_LIMBS) return num_text(a);
            continue;
        }
        /* The low three base-10000 limbs determine the common factors
           with 10^12. Divide and scale once per group. Even a remainder
           shifted by one limb is below 10^16 and fits in uint64_t. */
        uint64_t low=0,divisor=1,factor=1;
        for(size_t i=den.n<3?den.n:3;i--;) low=low*BASE+den.d[i];
        for(unsigned place=0;place<12;++place) {
            unsigned cancel=low%10==0?10:low%2==0?2:low%5==0?5:1;
            if(cancel==1) break;
            divisor*=cancel;
            factor*=10/cancel;
            low/=cancel;
            ++scale;
        }
        if(divisor==1||scale>=4*MAX_LIMBS) return num_text(a);
        size_t work=den.n+(factor==1?0:num.n);
        for(size_t i=0;i<work;i+=16) om_tick();
        uint64_t carry=0;
        for(size_t i=den.n;i--;) {
            uint64_t x=carry*BASE+den.d[i];
            den.d[i]=(uint32_t)(x/divisor);
            carry=x%divisor;
        }
        den=trim(den);
        if(factor==1) continue;
        for(size_t i=0;i<num.n;++i) {
            uint64_t x=num.d[i]*factor+carry;
            num.d[i]=(uint32_t)(x%BASE);
            carry=x/BASE;
        }
        while(carry) {
            if(num.n==capacity) return num_text(a);
            num.d[num.n++]=(uint32_t)(carry%BASE);
            carry/=BASE;
        }
    }
    char *digits=big_text(num);
    size_t count=strlen(digits),whole=count>scale?count-scale:0;
    char *text=om_alloc((whole?count:scale+1)+3),*p=text;
    if(a.sign<0) *p++='-';
    if(whole) { memcpy(p,digits,whole); p+=whole; }
    else *p++='0';
    *p++='.';
    if(scale>count) { memset(p,'0',scale-count); p+=scale-count; }
    strcpy(p,digits+whole);
    return text;
}
