#ifndef OMNIS_WIRING_API_H
#define OMNIS_WIRING_API_H
#include "logic_api.h"

/* Each node can contribute its own ID plus up to three earlier references. */
enum { ROUTE_BATCH=64, ROUTE_RESULTS=4*ROUTE_BATCH };
void om_wiring_open(int highest);
int om_wiring_block(int base,const LogicCell *rows,int size,const int *roots,int count,
                    const int *inputs,int ports,const int *widths,int registers,int *selected);
#endif
