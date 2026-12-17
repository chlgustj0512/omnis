/* A second PT_LOAD maps the bytes behind the ELF program headers read-only.
   The entry and executable range stay at 0x10000. For raw files the payload
   follows the exact instruction range. The first five ADDI x0 instructions
   identify this layout and specify both lengths in 11-bit parts. */
enum { ROM_META=176, ROM_BASE=RV_ROM+RV_MAX_CODE+ROM_META,
       ROM_CAP=RV_RAM-ROM_BASE, ROM_MAGIC=0x4f4, ROM_SEAL_WORDS=5 };
_Static_assert(ROM_BASE==1114288 && ROM_CAP==982864,"board data layout");
#define OMNIS_RV_ROM 1
#define ROM_FILE_MAX (RV_MAX_CODE+ROM_META+ROM_CAP)
typedef struct {
    const unsigned char *code,*data;
    size_t commands,bytes;
    unsigned count;
    unsigned char *starts;
} RomView;
void om_rom_header(unsigned char *,int,int);
static size_t rom_code_offset(size_t bytes) {
    return (ROM_META+bytes+RV_ELF-1)&~(size_t)(RV_ELF-1);
}
static uint32_t rom_mark(unsigned n) { return (n<<20)|19u; }
static int rom_padding(const unsigned char *start,size_t count) {
    for(size_t i=0;i<count;i++) if(start[i]) return 0;
    return 1;
}
static int rom_header_valid(const unsigned char *p,size_t size) {
    if(size<ROM_META||memcmp(p,"\177ELF\2\1\1",7)||!rom_padding(p+7,9)) return 0;
    if(rv_read(p+16,2)!=2||rv_read(p+18,2)!=243||rv_read(p+20,4)!=1||
       rv_read(p+24,8)!=RV_ROM||rv_read(p+32,8)!=64||rv_read(p+40,8)||
       rv_read(p+48,4)||rv_read(p+52,2)!=64||rv_read(p+54,2)!=56||
       rv_read(p+56,2)!=2||!rom_padding(p+58,6)) return 0;
    const unsigned char *a=p+64,*b=p+120;
    uint64_t data=rv_read(b+32,8),code=rv_read(a+32,8);
    if(!data||data>ROM_CAP||(data&7)||code<24||code>RV_MAX_CODE||(code&3)) return 0;
    size_t start=rom_code_offset((size_t)data);
    if(start+code!=size || !rom_padding(p+ROM_META+data,start-ROM_META-data)) return 0;
    if(rv_read(a,4)!=1||rv_read(a+4,4)!=5||rv_read(a+8,8)!=start||
       rv_read(a+16,8)!=RV_ROM||rv_read(a+24,8)!=RV_ROM||
       rv_read(a+40,8)!=code||rv_read(a+48,8)!=RV_ELF) return 0;
    return rv_read(b,4)==1&&rv_read(b+4,4)==4&&rv_read(b+8,8)==ROM_META&&
           rv_read(b+16,8)==ROM_BASE&&rv_read(b+24,8)==ROM_BASE&&
           rv_read(b+40,8)==data&&rv_read(b+48,8)==RV_ELF;
}
static void rom_bad(void) {
    om_fail("E_RV_FILE","보드 명령과 읽기 전용 글자 구간의 형식이 다릅니다.");
}
static void rom_check_data(RomView *v) {
    const unsigned char *p=v->data;
    v->starts=om_alloc(v->bytes/8);
    for(size_t i=0;i<v->bytes;) {
        v->starts[i/8]=1;
        ++v->count;
        uint64_t n=rv_read(p+i,8);
        if(n>v->bytes-i-8) rom_bad();
        size_t padded=((size_t)n+7)&~(size_t)7;
        const char *s=(const char *)p+i+8;
        if(n&&(memchr(s,0,(size_t)n)||!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s,(int)n,NULL,0))) rom_bad();
        if(!rom_padding(p+i+8+n,padded-(size_t)n)) rom_bad();
        i+=8+padded;
    }
}
static RomView rom_parse(const unsigned char *file,size_t size,int elf) {
    RomView v={0};
    if(elf&&size<RV_ELF) rom_bad();
    int two=elf&&rv_read(file+56,2)==2;
    if(two) {
        if(!rom_header_valid(file,size)) rom_bad();
        v.commands=(size_t)rv_read(file+96,8);
        v.bytes=(size_t)rv_read(file+152,8);
        v.code=file+rom_code_offset(v.bytes);
        v.data=file+ROM_META;
    } else {
        if(elf&&!rv_header_valid(file,size-RV_ELF)) rom_bad();
        v.code=file+(elf?RV_ELF:0);
        v.commands=size-(elf?RV_ELF:0);
    }
    if(!v.commands||(v.commands&3)) rom_bad();
    if(rv_read(v.code,4)!=rom_mark(ROM_MAGIC)) {
        if(two||v.commands>RV_MAX_CODE) rom_bad();
        return v;
    }
    if(v.commands<24) rom_bad();
    unsigned parts[4];
    for(int i=0;i<4;i++) {
        uint32_t word=(uint32_t)rv_read(v.code+4*(i+1),4);
        parts[i]=(word>>20)&2047;
        if(rom_mark(parts[i])!=word) rom_bad();
    }
    unsigned code=parts[0]+(parts[1]<<11),data=parts[2]+(parts[3]<<11);
    if(code<24||code>RV_MAX_CODE||(code&3)||!data||data>ROM_CAP||(data&7)) rom_bad();
    if(elf) {
        if(!two||code!=v.commands||data!=v.bytes) rom_bad();
    } else {
        if(v.commands!=code+data) rom_bad();
        v.data=file+code;
        v.commands=code;
        v.bytes=data;
    }
    rom_check_data(&v);
    return v;
}
static int rv_inspect_image(const char *path) {
    tool_document_location(path);
    size_t bytes;
    const unsigned char *file=(const unsigned char *)read_file_bytes(path,ROM_FILE_MAX,&bytes);
    if(bytes>=RV_ELF&&rv_read(file+56,2)!=2&&rv_read(file+RV_ELF-4,4)==0&&
       (bytes<RV_ELF+4||rv_read(file+RV_ELF,4)!=rom_mark(ROM_MAGIC))) return rv_inspect_legacy(path);
    RomView v=rom_parse(file,bytes,1);
    printf("{\"format\":\"omnis-elf/2\",\"machine\":243,\"entry\":%u,\"flags\":5,"
           "\"offset\":%zu,\"virtual\":%u,\"physical\":%u,\"fileBytes\":%zu,\"memoryBytes\":%zu,"
           "\"alignment\":%u,\"padding\":%zu,\"text\":{\"offset\":%u,\"virtual\":%u,"
           "\"flags\":4,\"bytes\":%zu,\"entries\":%u,\"sha256\":\"%s\"}}\n",
           RV_ROM,rom_code_offset(v.bytes),RV_ROM,RV_ROM,v.commands,v.commands,RV_ELF,
           rom_code_offset(v.bytes)-ROM_META-v.bytes,ROM_META,ROM_BASE,v.bytes,v.count,
           revision_hash((const char *)v.data,v.bytes));
    return 0;
}
