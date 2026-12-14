#include "quantity_data.c"
static const unsigned char span_program[]={
#embed "spans.obc"
};
const char *om_span_code(size_t *bytes) {
    *bytes=sizeof(span_program);
    return (const char *)span_program;
}
