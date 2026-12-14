/* This is a reader of the OM-RV1 subset. It never invokes the writer.
   The entire reserved region must be zero, not just the first 120 bytes. */
void om_image_header(unsigned char *bytes,int length,int address,int align);
static uint64_t rv_read(const unsigned char *p,int size);
static int rv_header_valid(const unsigned char *p,size_t size) {
    if(!size || size>RV_MAX_CODE || (size&3)) return 0;
    if(memcmp(p,"\177ELF\2\1\1",7)) return 0;
    for(int i=7;i<16;i++) if(p[i]) return 0;
    if(rv_read(p+16,2)!=2 || rv_read(p+18,2)!=243 || rv_read(p+20,4)!=1 ||
       rv_read(p+24,8)!=RV_ROM || rv_read(p+32,8)!=64 || rv_read(p+40,8)!=0 ||
       rv_read(p+48,4)!=0 || rv_read(p+52,2)!=64 || rv_read(p+54,2)!=56 ||
       rv_read(p+56,2)!=1 || rv_read(p+58,2)!=0 || rv_read(p+60,4)!=0) return 0;
    const unsigned char *ph=p+64;
    if(rv_read(ph,4)!=1 || rv_read(ph+4,4)!=5 || rv_read(ph+8,8)!=RV_ELF ||
       rv_read(ph+16,8)!=RV_ROM || rv_read(ph+24,8)!=RV_ROM ||
       rv_read(ph+32,8)!=size || rv_read(ph+40,8)!=size || rv_read(ph+48,8)!=RV_ELF) return 0;
    for(unsigned i=120;i<RV_ELF;i++) if(p[i]) return 0;
    return 1;
}
static void rv_header(unsigned char *p,size_t size) {
    memset(p+120,0,RV_ELF-120);
    om_image_header(p,(int)size,RV_ROM,RV_ELF);
    if(!rv_header_valid(p,size)) om_fail("E_RV_HEADER","실행 머리가 OM-RV1과 일치하지 않습니다.");
}
static int rv_inspect_image(const char *path) {
    tool_document_location(path);
    size_t bytes;
    const unsigned char *p=(const unsigned char *)read_file_bytes(path,RV_MAX_CODE+RV_ELF,&bytes);
    if(bytes<RV_ELF || !rv_header_valid(p,bytes-RV_ELF))
        om_fail("E_RV_FILE","OM-RV1 형식의 ELF가 아닙니다.");
    printf("{\"format\":\"omnis-elf/1\",\"machine\":%u,\"entry\":%u,\"flags\":%u,"
           "\"offset\":%u,\"virtual\":%u,\"physical\":%u,\"fileBytes\":%u,\"memoryBytes\":%u,"
           "\"alignment\":%u,\"padding\":%u}\n",
           (unsigned)rv_read(p+18,2),(unsigned)rv_read(p+24,8),(unsigned)rv_read(p+68,4),
           (unsigned)rv_read(p+72,8),(unsigned)rv_read(p+80,8),(unsigned)rv_read(p+88,8),
           (unsigned)rv_read(p+96,8),(unsigned)rv_read(p+104,8),(unsigned)rv_read(p+112,8),RV_ELF-120);
    return 0;
}
