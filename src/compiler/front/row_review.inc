/* A second, opt-in pass for checked row edits. Never retain the input or
   a history of states. Hash framed events, not addresses or instruction IDs. */
static struct {
    int enabled;
    BCRYPT_ALG_HANDLE algorithm;
    BCRYPT_HASH_HANDLE cells,states;
    uint64_t uses;
    char request[65],header[65],arguments[65],access[65],history[65];
} row_review;

static void row_check_hash(NTSTATUS status) {
    if(status) om_fail("E_ROWS_REVIEW","표 비교 지문을 계산하지 못했습니다.");
}
static void row_review_close(void) {
    if(row_review.cells) BCryptDestroyHash(row_review.cells);
    if(row_review.states) BCryptDestroyHash(row_review.states);
    if(row_review.algorithm) BCryptCloseAlgorithmProvider(row_review.algorithm,0);
}
static BCRYPT_HASH_HANDLE row_hash(void) {
    BCRYPT_HASH_HANDLE h=NULL;
    row_check_hash(BCryptCreateHash(row_review.algorithm,&h,NULL,0,NULL,0,0));
    return h;
}
static void row_add(BCRYPT_HASH_HANDLE h,const void *data,size_t length) {
    if(length>ULONG_MAX) om_fail("E_ROWS_REVIEW","지문에 넣을 값이 너무 큽니다.");
    row_check_hash(BCryptHashData(h,(PUCHAR)data,(ULONG)length,0));
}
static void row_end(BCRYPT_HASH_HANDLE *h,char hex[65]) {
    unsigned char digest[32];
    row_check_hash(BCryptFinishHash(*h,digest,sizeof(digest),0));
    row_check_hash(BCryptDestroyHash(*h)); *h=NULL;
    for(size_t i=0;i<sizeof(digest);++i) snprintf(hex+2*i,3,"%02x",(unsigned)digest[i]);
}
static void row_number(BCRYPT_HASH_HANDLE h,uint64_t n) {
    unsigned char bytes[8];
    for(unsigned k=0;k<8;++k) { bytes[k]=(unsigned char)n; n>>=8; }
    row_add(h,bytes,sizeof(bytes));
}
static void row_touch(const Value *v,char op) {
    if(v->type!=TY_TEXT||!v->cell.column) return;
    if(row_review.uses==UINT64_MAX) om_fail("E_ROWS_REVIEW","표 비교 횟수가 너무 큽니다.");
    ++row_review.uses;
    row_add(row_review.cells,&op,1);
    row_number(row_review.cells,v->cell.record);
    row_number(row_review.cells,v->cell.column);
}
static void row_value(BCRYPT_HASH_HANDLE h,Value val) {
    /* Use the existing typed tree renderer with its own temporary space
       and step budget. An unrenderable state aborts the comparison. */
    Allocation *base=allocations;
    size_t used=allocated;
    unsigned long saved=steps;
    Buffer tree={0},scalar={0};
    steps=0;
    result_tree_node(&tree,&scalar,val,0,0);
    row_number(h,tree.length);
    row_add(h,tree.data,tree.length);
    release_since(base,used);
    steps=saved;
}
static void row_review_start(char **argv,const int *positions,const Value *args,int count) {
    if(atexit(row_review_close)) om_fail("E_ROWS_REVIEW","표 비교를 준비하지 못했습니다.");
    row_check_hash(BCryptOpenAlgorithmProvider(&row_review.algorithm,BCRYPT_SHA256_ALGORITHM,NULL,0));
    BCRYPT_HASH_HANDLE h=row_hash();
    for(int k=3;k<=5;++k) row_add(h,argv[k],strlen(argv[k])+1);
    for(int k=1;k<count;++k) row_add(h,argv[positions[k]],strlen(argv[positions[k]])+1);
    row_end(&h,row_review.request);
    h=row_hash();
    row_value(h,args[0]);
    row_end(&h,row_review.header);
    h=row_hash();
    for(int k=1;k<count;++k) row_value(h,args[k]);
    row_end(&h,row_review.arguments);
    row_review.cells=row_hash();
    row_review.states=row_hash();
    row_observing=1;
}
static void row_review_state(const char *phase,uint64_t record,uint64_t consumed,Value result) {
    /* Close each callback with a distinct boundary, even if it read no
       cells. 's' and 'f' alone cannot distinguish start from step. */
    row_add(row_review.states,phase,strlen(phase)+1);
    row_number(row_review.states,record);
    row_number(row_review.states,consumed);
    row_value(row_review.states,result);
    row_add(row_review.cells,phase,strlen(phase)+1);
    row_number(row_review.cells,record);
}
static void row_review_end(void) {
    row_observing=0;
    row_end(&row_review.cells,row_review.access);
    row_end(&row_review.states,row_review.history);
}
static void row_review_emit(char separator,unsigned limit,int count) {
    printf(",\"review\":{\"format\":\"omnis-row-review/1\",\"separator\":\"%s\","
           "\"rowBytes\":%u,\"argumentCount\":%d,\"requestSha256\":\"%s\","
           "\"headerSha256\":\"%s\",\"argumentsSha256\":\"%s\",\"cellUses\":%llu,"
           "\"cellUsesSha256\":\"%s\",\"statesSha256\":\"%s\"}",
           separator==','?"csv":"tsv",limit,count-1,row_review.request,row_review.header,
           row_review.arguments,(unsigned long long)row_review.uses,row_review.access,row_review.history);
}
