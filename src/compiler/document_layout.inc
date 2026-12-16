/* Run the same Omnis relocation contract on bounded windows. Each call sees
   all function liveness bits. Source-order ordinals are local to the window;
   translate them back only after the contract has validated that window. */
static void document_layout(const int *live,int nf,const OmSite *sites,int count,int *calls,int *positions) {
    enum { WINDOW=4096 };
    if(count<=WINDOW) {
        om_layout_indices(live,nf,sites,count,calls,positions);
        return;
    }
    OmSite *part=om_alloc(WINDOW*sizeof(*part));
    int *check=om_alloc((size_t)nf*sizeof(*check));
    int shortened=0,kept=0;
    for(int f=0;f<nf;++f) if(!live[f]) shortened=1;
    for(int first=0;first<count;first+=WINDOW) {
        int n=count-first;
        if(n>WINDOW) n=WINDOW;
        for(int k=0;k<n;++k) {
            OmSite site=sites[first+k];
            layout_require(site.original>=1&&site.original<=count&&site.owner>=0&&site.owner<=nf);
            part[k]=(OmSite){k+1,site.owner};
        }
        int *slots=positions+first;
        om_layout_indices(live,nf,part,n,first?check:calls,slots);
        if(first) layout_require(!memcmp(calls,check,(size_t)nf*sizeof(*calls)));
        int local=0;
        for(int k=0;k<n;++k) {
            int owner=part[k].owner;
            if(owner&&!live[owner-1]) { layout_require(slots[k]==0); continue; }
            ++local;
            layout_require(slots[k]==local);
            slots[k]=shortened?kept+slots[k]:sites[first+k].original;
        }
        kept+=local;
    }
}
