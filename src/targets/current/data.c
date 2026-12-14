#include "logic_data.c"
static const unsigned char address_program[]={
#embed "relocation.obc"
};
const char *om_address_data(size_t *bytes) {
    *bytes=sizeof(address_program);
    return (const char *)address_program;
}
