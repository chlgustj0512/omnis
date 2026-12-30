#ifndef OMNIS_NUMBER_H
#define OMNIS_NUMBER_H
#include "common.h"
/* Unsigned magnitudes in base 10^4; signs belong to rational values. */
typedef struct { size_t n; uint32_t *d; } Big;
/* Both layouts encode the same reduced fraction. Negative zero is forbidden.
   Inline limbs are values, never arena pointers (see revision snapshots). */
typedef struct {
    int sign, word;
    union {
        struct { Big num, den; };
        struct { uint64_t n, d; };
    };
} Number;
Number num_literal(const char *text);
Number num_neg(Number a);
Number num_binary(const char *op, Number a, Number b);
/* Only an evaluator that owns both operands can offer a safe point
   before a digit allocation. Plain arithmetic has no collector. */
typedef struct NumberRoom {
    void (*prepare)(struct NumberRoom *,size_t);
} NumberRoom;
Number num_binary_in(NumberRoom *room,const char *op,Number a,Number b);
int num_compare(Number a, Number b);
int num_is_integer(Number a);
int num_nonnegative_i64(Number a,uint64_t *out);
int num_bounded_unsigned(Number a,unsigned limit,unsigned *out);
char *num_text(Number a);
char *num_decimal_text(Number a);
#endif
