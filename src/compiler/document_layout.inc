/* The two outputs of 새배치 are prefix ranks over live functions and
   retained statements. Compute each once in bounded batches. The caller
   independently checks the global mappings and all call edges before use. */
static void document_layout(const int *live,int nf,const OmSite *sites,int count,int *calls,int *positions) {
    if(count<=MAX_NODES && nf<=MAX_NODES) {
        om_layout_indices(live,nf,sites,count,calls,positions);
        return;
    }
    int kept=0;
    for(int first=0;first<nf;first+=MAX_NODES) {
        int n=nf-first;
        if(n>MAX_NODES) n=MAX_NODES;
        int *batch=calls+first;
        om_layout_indices(live+first,n,NULL,0,batch,NULL);
        int local=0;
        for(int k=0;k<n;++k) {
            layout_require(batch[k]==(live[first+k]?++local:0));
            if(batch[k]) batch[k]+=kept;
        }
        kept+=local;
    }

    /* A batch can straddle functions, modules and records. Give each site
       its own local flag from the original owner (owner zero always lives).
       This bounds scratch space without copying all functions per batch. */
    OmSite *part=om_alloc(MAX_NODES*sizeof(*part));
    int *flags=om_alloc(MAX_NODES*sizeof(*flags));
    int *ranks=om_alloc(MAX_NODES*sizeof(*ranks));
    int retained=0;
    for(int first=0;first<count;first+=MAX_NODES) {
        int n=count-first;
        if(n>MAX_NODES) n=MAX_NODES;
        for(int k=0;k<n;++k) {
            OmSite site=sites[first+k];
            layout_require(site.original>=1&&site.original<=count&&site.owner>=0&&site.owner<=nf);
            flags[k]=!site.owner||live[site.owner-1];
            part[k]=(OmSite){k+1,k+1};
        }
        int *slots=positions+first;
        om_layout_indices(flags,n,part,n,ranks,slots);
        int local=0;
        for(int k=0;k<n;++k) {
            layout_require(slots[k]==ranks[k] && ranks[k]==(flags[k]?++local:0));
            if(slots[k]) slots[k]=kept==nf?sites[first+k].original:retained+slots[k];
        }
        retained+=local;
    }
}
