#define OMNIS_BOOTSTRAP_FLOW 1
#define OMNIS_BOOTSTRAP_BIND 1
#define OMNIS_BOOTSTRAP_NATIVE 1
#include "embedded.h"
#include "../lower/expr_link.c"
#undef wmain
#include "go.inc"
#include "renew.inc"
