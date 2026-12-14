#include "span_data.c"
static const unsigned char contrast_program[]={
#embed "contrast.obc"
};
const char *om_contrast_code(size_t *bytes) {
    *bytes=sizeof(contrast_program);
    return (const char *)contrast_program;
}
