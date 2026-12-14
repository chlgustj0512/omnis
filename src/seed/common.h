#ifndef OMNIS_COMMON_H
#define OMNIS_COMMON_H
#include <stddef.h>
#include <stdint.h>
void *om_alloc(size_t bytes);
char *om_copy(const char *text, size_t length);
_Noreturn void om_fail(const char *code, const char *format, ...);
void om_tick(void);
#endif
