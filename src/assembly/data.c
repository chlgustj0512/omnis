#include "targets/current/data.c"
static const unsigned char om_doctor_program[]={
#embed "doctor.obc"
};
const char *om_doctor_data(size_t *bytes) {
    *bytes=sizeof(om_doctor_program);
    return (const char *)om_doctor_program;
}
