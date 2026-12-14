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
    for(int k=0;k<function_count;++k) {
        CoreFunction *f=core_functions+k;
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

typedef struct RvFixups {
    int count,total,data[RV_BATCH*3],args[RV_BATCH][4];
} RvFixups;

static void rv_resolve(RvEmit *e) {
    RvFixups *r=e->fixups;
    if(!r->count) return;
    int delta[RV_BATCH],end=e->pc;
    om_addresses(1,r->total,r->data,r->count,delta);
    for(int i=0;i<r->count;i++) {
        int *row=r->data+3*i,*a=r->args[i];
        core_require(row[1]+delta[i]==row[2] && row[2]>=0 && row[2]<r->total);
        e->pc=row[1];
        rv_fields(e,row[0]?FORM_B:FORM_J,0,a[0],a[1],a[2],a[3],delta[i]);
    }
    e->pc=end;
    r->count=0;
}

static void rv_transfer(RvEmit *e,int branch,int rd,int fn,int a,int b,int target) {
    if(e->omit) return;
    if(!e->code) { rv_word(e,0); return; }
    RvFixups *r=e->fixups;
    int pos=r->count++;
    int *row=r->data+3*pos,*v=r->args[pos];
    row[0]=branch; row[1]=e->pc; row[2]=target;
    v[0]=rd; v[1]=fn; v[2]=a; v[3]=b;
    rv_word(e,0);
    if(r->count==RV_BATCH) rv_resolve(e);
}
