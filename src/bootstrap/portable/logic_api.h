#ifndef OMNIS_LOGIC_API_H
#define OMNIS_LOGIC_API_H
#include <stddef.h>

/* Borrowed scalar facts and little-endian pin indices only. A vector is
   flushed separately to bound work even with many 64-bit registers. */
enum { LOGIC_BATCH=32 };
typedef struct {
    const char *form;
    int idx,x,y,sel;
    const int *pins;
} LogicCell;
typedef void (*LogicSink)(void *,int,const char *);
const char *om_logic_code(size_t *);
void om_logic_start(void);
void om_logic_lines(const LogicCell *,int,LogicSink,void *);
#endif
