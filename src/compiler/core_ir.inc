#include "../ir/operations.inc"

typedef struct { int width,cells[]; } FramePlan;
struct CoreFunction {
    CoreInst *code; int count,capacity;
    int *labels,label_count,label_capacity;
    Type *locals,result; int slots,params,iterators,stack_size;
    unsigned char calls_function,task_frames;
    int *init_blocks; uint32_t *init_masks;
    uint32_t *needed_slots;
    Node *source;
    FramePlan *plan;
};
static size_t frame_plan_bytes(const CoreFunction *f) {
    return sizeof(FramePlan)+3*(size_t)f->slots*sizeof(int);
}
static int frame_width(const CoreFunction *f) { return f->plan?f->plan->width:f->slots; }
static int frame_cell(const CoreFunction *f,int k) { return f->plan?f->plan->cells[k]:k; }

static void core_iterator_slots(CoreFunction *f) {
    /* Older images use distinct slots for every loop. When that numbering
       cannot be encoded, reuse a depth only for loops with the same type.
       The bytecode verifier and device roots require a single type per slot. */
    if(f->iterators>MAX_NODES) {
        Type first[OM_PATH_DEPTH]={0};
        int mixed=0;
        f->iterators=0;
        for(int k=0;k<f->count;++k) {
            CoreInst *i=&f->code[k];
            if(i->op!=IR_ITER_INIT&&i->op!=IR_ITER_NEXT) continue;
            Node *n=i->source;
            if(!n||n->kind!=K_LOOP||n->depth<2||n->depth>OM_PATH_DEPTH)
                om_fail("E_INTERNAL","반복 명령과 원문 위치가 일치하지 않습니다.");
            i->a=n->depth-2;
            if(f->iterators<=i->a) f->iterators=i->a+1;
            if(!first[i->a]) first[i->a]=i->type;
            else if(first[i->a]!=i->type) mixed=1;
        }
        if(!mixed) return;
        /* Keep the original depth numbering. Allocate additional slots only
           for types that collided, sharing each across its INIT/NEXT pairs. */
        Allocation *base=allocations;
        size_t before=allocated;
        int *extra[OM_PATH_DEPTH]={0};
        for(int k=0;k<f->count;++k) {
            CoreInst *i=f->code+k;
            if(i->op!=IR_ITER_INIT&&i->op!=IR_ITER_NEXT) continue;
            int depth=i->a;
            if(first[depth]==i->type) continue;
            if(!extra[depth]) extra[depth]=om_alloc((size_t)type_count*sizeof(int));
            int *slot=extra[depth]+i->type;
            if(!*slot) {
                if(f->iterators>=MAX_NODES) {
                    instruction_location(i);
                    om_fail("E_RESOURCE","함수의 반복 위치와 자료형 조합이 저장 한도를 넘었습니다.");
                }
                *slot=f->iterators++;
            }
            i->a=*slot;
        }
        release_since(base,before);
    }
}

#include "../ir/lower.inc"

/* Borrowed until the next document load. Long-lived workers freeze the
   reusable type columns before loading another program. */
static inline VerifiedProgram current_program(void) {
    return (VerifiedProgram){
        .decls=functions,.code=core_functions,.records=core_records,
        .functions=function_count,.types=type_count,.multiple=multiple_app_files,
        .info=types,.properties=traits,.names=record_decls
    };
}

/* Only the occupied prefix of a reusable parser column can be retained. */
static inline void *save_column(const void *data,int count,size_t width) {
    size_t size=(size_t)count*width;
    void *copy=om_alloc(size);
    memcpy(copy,data,size);
    return copy;
}
