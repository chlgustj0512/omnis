/* Only the first pass measures lengths. The second uses placements returned
   by the Omnis program. Distances are evaluated in bounded batches. */
#include "address_id.h"
void om_addresses(int mode,int base,const int *data,int count,int *out);
enum { RV_BATCH=128 };
typedef struct {
    int *label[RV_BATCH],length[RV_BATCH],size,base;
} RvPositions;

static void rv_place(RvPositions *p) {
    if(!p->size) return;
    int ends[RV_BATCH];
    om_addresses(0,p->base,p->length,p->size,ends);
    for(int i=0;i<p->size;i++) {
        *p->label[i]=ends[i];
    }
    p->base=ends[p->size-1];
    p->size=0;
}
static void rv_label(RvPositions *p,int *address) {
    p->length[p->size]=*address;
    p->label[p->size++]=address;
    if(p->size==RV_BATCH) rv_place(p);
}
static void rv_positions(RvEmit *e) {
    RvPositions p={0};
    for(int k=0;k<e->program.functions;++k) {
        const CoreFunction *f=e->program.code+k;
        if(!f->source) continue;
        RvLayout *l=e->functions+k;
        rv_label(&p,&l->start);
        for(int i=0;i<=f->count;i++) rv_label(&p,l->offset+i);
    }
    rv_place(&p);
}
static void rv_boundary(RvEmit *e,int *label) {
    if(e->code) {
        core_require(*label==e->pc);
    } else {
        int bytes=e->pc-e->measured;
        core_require(bytes>=0 && !(bytes&3));
        *label=bytes/4;
        e->measured=e->pc;
    }
}

#include "targets/branches/branches.inc"
