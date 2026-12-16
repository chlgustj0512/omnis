/* One immutable prefix per value. The backing tail can grow exactly
   once at a given length. A write into a visible prefix always forks.
   Token bits: tag | serial | length (13) | slot (6). Zero is empty. */
#define VL_BASE 0x82200000u
#define VL_DATA (VL_BASE+4096)
#define VL_MAGIC (UINT64_C(0x1c10)<<48)
enum { VL_FREE, VL_ALLOC, VL_EXTEND, VL_FORK, VL_SCANS, VL_COPIED, VL_END,
       VL_COPY_PAUSES=VL_END, VL_COMPARE_PAUSES, VL_NEXT, VL_PEERS, VL_RUNS, VL_OWNERS, VL_DUE,
       VL_AVAILABLE, VL_PROMISED, VL_LINK, VL_HEADER };
/* x0 is never saved/restored. Its private word is zeroed at boot and
   slot reuse. Only the same, still-pending ECALL can resume a slice.
   Copy: destination key | remaining items << 6.
   Compare: remaining items << 6 | partial truth value.
   -1 only while running private instructions during another task's scan. */
enum { VL_PENDING=0 };
_Static_assert(!(VL_MAGIC>>63), "negative pending word reserved for a scan peer");
enum { VL_KEY, VL_USED, VL_ROOT, VL_TYPE };
enum { VL_HANDLE=8, VL_ADDR=18, VL_SIZE=19, VL_CELL=20, VL_CTRL=27 };
_Static_assert(VC_CAP==64 && VL_MAX==(1<<(VL_COUNT-1)) && VL_HEADER*8<=128 &&
               128+VC_CAP*32<=4096 && VL_DATA+VC_CAP*VL_MAX*8<=0x84000000u,
               "bounded list storage");
static void vl_meta(RvEmit *e,int dest,int id) {
    rv_i(e,19,dest,7,id,63);
    rv_i(e,19,dest,1,dest,5);
    rv_li(e,T0,VL_BASE+128);
    rv_r(e,0,0,dest,dest,T0);
}
static void vl_key(RvEmit *e,int dest,int id) {
    rv_li(e,T0,~(UINT64_C(8191)<<6));
    rv_r(e,7,0,dest,id,T0);
}
/* Only intact tokens can retain storage. A timer snapshot may keep a
   coincident integer for one more collection, never make it a list. */
static void vl_mark(RvEmit *e) {
    /* A marked bit already retains the entire buffer, whichever prefix
       names it. Ticket indirection is resolved before this fast path. */
    rv_r(e,5,0,T0,VC_LIVE,VC_ID);
    rv_i(e,19,T0,7,T0,1);
    RvLocal marked=rv_when(e,RV_DIFFERENT,T0,0);
    rv_i(e,19,T0,5,VC_ID,48);
    rv_li(e,T1,VL_MAGIC>>48);
    RV_OVER(RV_DIFFERENT,T0,T1,
        vl_meta(e,VC_CELL,VC_ID);
        vl_key(e,VC_MASK,VC_ID);
        vc_ld(e,T0,VC_CELL,VL_KEY);
        RV_OVER(RV_DIFFERENT,T0,VC_MASK,
            rv_addi(e,VC_MASK,0,1);
            rv_r(e,1,0,VC_MASK,VC_MASK,VC_ID);
            rv_r(e,6,0,VC_LIVE,VC_LIVE,VC_MASK)));
    rv_here(e,&marked);
}
