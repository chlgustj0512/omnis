#include "embedded.c"
static const unsigned char quantity_program[]={
#embed "quantities.obc"
};
const char *om_quantity_code(size_t *bytes) {
    *bytes=sizeof(quantity_program);
    return (const char *)quantity_program;
}
