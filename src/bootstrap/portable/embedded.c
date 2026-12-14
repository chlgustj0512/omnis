/* Standard C23 byte inclusion. The VM still parses and verifies the OBC. */
#include "embedded.h"
static const unsigned char generator[]={
#embed "generator.obc"
};
static const unsigned char profile[]={
#embed "profile.obc"
};
const char *om_builtin_profile(size_t *bytes) {
    *bytes=sizeof(profile);
    return (const char *)profile;
}
static const unsigned char contracts[]={
#embed "contracts.obc"
};
const char *om_builtin_generator(size_t *bytes) {
    *bytes=sizeof(generator);
    return (const char *)generator;
}
const char *om_builtin_contracts(size_t *bytes) {
    *bytes=sizeof(contracts);
    return (const char *)contracts;
}
