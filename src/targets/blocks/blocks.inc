/* Called between the main first pass and emission. Positions are keyed by
   label, but the VM input follows the actual emitter, not the enum order. */
#include "rx_names.h"
_Static_assert(RX_LABELS<=128,"helper plan size");
typedef struct RvHelpers {
    int n,base,full,order[RX_LABELS],position[RX_LABELS],raw[RX_LABELS];
    int parent[RX_LABELS],ends[RX_LABELS],root[RX_LABELS];
    int starts[RX_LABELS+1],edges[RX_LABELS*RX_LABELS];
} RvHelpers;

void om_helper_plan(int base,int n,const int *width,const int *roots,int nr,
                    const int *starts,const int *edges,int *parent,int *ends);
static void rx_assert_graph(int ok) {
    if(!ok) om_fail("E_RV_GRAPH","보조 코드의 이름표, 호출 경로 또는 실제 위치가 일치하지 않습니다.");
}
static void rx_visit(RvEmit *e,int label) {
    RvHelpers *h=e->helpers;
    rx_assert_graph(label>=0 && label<RX_LABELS && !h->position[label] && h->n<RX_LABELS);
    h->order[h->n]=label;
    h->raw[h->n]=e->pc;
    h->position[label]=++h->n;
}

static void rx_plan(RvEmit *e) {
    /* Full images keep all blocks, even those unreachable from this entry.
       Scan at zero so removed blocks cannot consume the main ROM budget. */
    RxLink whole={0};
    RxLink *link=e->link?e->link:&whole;
    RvHelpers *h=om_alloc(sizeof(*h));
    e->helpers=h;
    h->base=e->pc;
    int offsets[RX_LABELS]={0};
    RvEmit scan={.rx=offsets,.link=link,.helpers=h};
#ifdef OMNIS_SOURCE_COMPILER
    /* This pass emits constants too, but has no code or report of its own. */
    scan.recipes=e->recipes;
#endif
    link->scan=1;
    rx_blocks(&scan);
    link->scan=0;
    h->full=link->full=scan.pc;
    rx_assert_graph(h->n>0 && h->order[0]==RX_copy && h->raw[0]==0 && !link->fall);
    int widths[RX_LABELS],roots[RX_LABELS],nr=0,used=0;
    for(int key=0;key<RX_LABELS;key++)
        rx_assert_graph(!link->keep[key] || h->position[key]);
    for(int i=0;i<h->n;i++) {
        int key=h->order[i];
        int length=(i+1<h->n?h->raw[i+1]:h->full)-h->raw[i];
        rx_assert_graph(length>=0 && !(length&3));
        widths[i]=length/4;
        h->root[i]=!e->link || link->keep[key];
        if(h->root[i]) roots[nr++]=i+1;
        for(int dest=0;dest<RX_LABELS;dest++) {
            if(!(link->edge[key][dest/8]&(1u<<(dest%8)))) continue;
            rx_assert_graph(h->position[dest]>0);
            h->edges[used++]=h->position[dest];
        }
        h->starts[i+1]=used;
    }
    om_helper_plan(h->base,h->n,widths,roots,nr,h->starts,h->edges,h->parent,h->ends);

    /* Independently verify closure, rooted witnesses and lengths. No second
       graph traversal to select a set, and no fallback address calculation. */
    for(int i=0;i<h->n;i++) {
        int key=h->order[i],from=h->parent[i]-1;
        int start=i?h->ends[i-1]:h->base;
        rx_assert_graph((from==i)==h->root[i]);
        if(from>=0) {
            int source=h->order[from];
            rx_assert_graph(from==i || (link->edge[source][key/8]&(1u<<(key%8))));
            int at=i;
            for(int steps=0;!h->root[at];++steps) {
                rx_assert_graph(steps<h->n && h->parent[at]>0);
                at=h->parent[at]-1;
            }
            for(int j=h->starts[i];j<h->starts[i+1];j++)
                rx_assert_graph(h->parent[h->edges[j]-1]>0);
        }
        rx_assert_graph(h->ends[i]-start==(from<0?0:4*widths[i]));
        link->keep[key]=(unsigned char)(from>=0);
        e->rx[key]=start;
    }
    e->pc=h->ends[h->n-1];
}

/* Additional information on the first explanation page only. The normal
   source map and executable layout are unchanged. */
static void rx_plan_details(const RvEmit *e) {
    const RvHelpers *h=e->helpers;
    if(!h) return;
#if !defined(OMNIS_SOURCE_COMPILER) && !defined(OMNIS_ASSEMBLY_HOST)
    /* Historical field emitters call this on every page. */
    if(rv_first) return;
#endif
    printf("\"helpers\":{\"base\":%u,\"full\":%d,\"rows\":[",RV_ROM+h->base,h->full);
    for(int i=0;i<h->n;i++) {
        int key=h->order[i];
        printf("%s{\"label\":\"%s\",\"number\":%d,\"root\":%s,\"parent\":%d,"
               "\"start\":%u,\"end\":%u,\"bytesBefore\":%d,\"calls\":[",
               i?",":"",rx_label_name[key],i+1,h->root[i]?"true":"false",h->parent[i],
               RV_ROM+e->rx[key],RV_ROM+h->ends[i],(i+1<h->n?h->raw[i+1]:h->full)-h->raw[i]);
        for(int j=h->starts[i];j<h->starts[i+1];j++)
            printf("%s%d",j==h->starts[i]?"":",",h->edges[j]);
        fputs("]}",stdout);
    }
    fputs("]},",stdout);
}
