#include "../ir/operations.inc"

typedef struct {
    CoreInst *code; int count,capacity;
    int *labels,label_count,label_capacity;
    Type *locals,result; int slots,params,iterators,stack_size,calls_function;
    int *init_blocks; uint32_t *init_masks;
    uint32_t *needed_slots;
    Node *source;
} CoreFunction;

static void core_iterator_slots(CoreFunction *f) {
    /* Preserve the bootstrap layout, including one slot per loop. */
    (void)f;
}

#include "../ir/lower.inc"
