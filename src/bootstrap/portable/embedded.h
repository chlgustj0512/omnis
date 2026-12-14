#ifndef OMNIS_EMBEDDED_H
#define OMNIS_EMBEDDED_H
#include <stddef.h>
const char *om_builtin_generator(size_t *bytes);
const char *om_builtin_contracts(size_t *bytes);
const char *om_builtin_profile(size_t *bytes);
#endif
