#include "contrast_data.c"
#include "logic_api.h"
static const unsigned char logic_program[]={
#embed "logic.obc"
};
const char *om_logic_code(size_t *bytes) {
    *bytes=sizeof(logic_program);
    return (const char *)logic_program;
}
