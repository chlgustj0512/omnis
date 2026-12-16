/* The packed-only bootstrap uses the same leaf operations as the page tree. */
#include "flat_list.inc"
static Value list_item(Value list,unsigned index) {
    return flat_item(list,index);
}
static Value append_list(Value list,Value element) {
    return flat_append(list,element);
}
