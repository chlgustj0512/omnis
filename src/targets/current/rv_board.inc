/* A bounded verification board for the instructions emitted by OM-RV1.
   Guest addresses are always offsets, never host pointers. Only stack
   memory is writable. No system calls, devices or host code execution. */
static uint64_t rv_read(const unsigned char *p,int size) {
    uint64_t value=0;
    while(size) value=(value<<8)|p[--size];
    return value;
}
static uint64_t rv_sign(uint64_t x,unsigned bits) {
    uint64_t sign=UINT64_C(1)<<(bits-1);
    return (x^sign)-sign;
}
static int rv_lt(uint64_t a,uint64_t b) {
    return (a^(UINT64_C(1)<<63))<(b^(UINT64_C(1)<<63));
}
/* REM operates on signed register bits. Use unsigned magnitudes throughout:
   negating INT64_MIN and evaluating INT64_MIN % -1 in signed C are unsafe. */
static uint64_t rv_rem(uint64_t a,uint64_t b) {
    if(!b) return a;
    uint64_t left=(a>>63)?0-a:a,right=(b>>63)?0-b:b;
    uint64_t r=left%right;
    return (a>>63)?0-r:r;
}
static uint64_t rv_mulh(uint64_t a,uint64_t b) {
    uint64_t a0=(uint32_t)a,b0=(uint32_t)b,a1=a>>32,b1=b>>32;
    uint64_t x=a1*b0+((a0*b0)>>32), y=a0*b1+(uint32_t)x;
    return a1*b1+(x>>32)+(y>>32)-((a>>63)?b:0)-((b>>63)?a:0);
}
/* Retain only the immutable function bodies and layout of a matched
   image. Parser columns and the emitter itself can expire before a turn. */
typedef struct {
    const CoreFunction *code;
    const RvLayout *layout;
    int count;
    uint64_t kernel;
} RvDebug;

static SourceLocation rv_locate(const RvDebug *debug,uint64_t pc) {
    for(int k=0;k<debug->count;++k) {
        const CoreFunction *f=debug->code+k;
        const RvLayout *l=debug->layout+k;
        if(!f->source||pc<RV_ROM+l->start||pc>=RV_ROM+l->offset[f->count]) continue;
        for(int j=f->count-1;j>=0;j--)
            if(pc>=RV_ROM+l->offset[j]) return instruction_site(f->code+j);
        return node_site(f->source,f->source->line);
    }
    return (SourceLocation){0};
}
static void rv_fault(const char *kind,uint64_t pc,const char *reason) {
    om_fail(kind,"기계어 주소 0x%llx: %s",(unsigned long long)pc,reason);
}
/* Decode a returned block only. The board never performs guest reduction,
   division or promotion on behalf of an image. Check addresses before reading. */
static uint64_t rx_read_word(const unsigned char *ram,uint64_t *ptr,uint64_t end,uint64_t pc) {
    if(*ptr>=end) rv_fault("E_RV_BOARD",pc,"정확한 수의 반환 범위를 넘었습니다.");
    uint64_t word=rv_read(ram+(*ptr-RV_RAM),8);
    *ptr+=8;
    return word;
}
static char *rx_text(const unsigned char *ram,uint64_t pos,uint64_t pc) {
    if((pos&7)||pos<RX_CONSTANTS||pos>=RX_STACK)
        rv_fault("E_RV_BOARD",pc,"정확한 수의 반환 주소를 확인하세요.");
    uint64_t end=pos<RX_LOW?RX_LOW:pos<RX_HIGH?RX_HIGH:RX_STACK;
    uint64_t sign=rx_read_word(ram,&pos,end,pc);
    if(sign>1&&sign!=UINT64_MAX) rv_fault("E_RV_BOARD",pc,"잘못된 부호입니다.");
    char *text=om_alloc(2*4096+4),*out=text;
    if(sign==UINT64_MAX) *out++='-';
    for(int k=0;k<2;++k) {
        uint64_t n=rx_read_word(ram,&pos,end,pc);
        if(n>RX_DIGITS||(!k&&(!n)!=(!sign))||(k&&!n)) rv_fault("E_RV_BOARD",pc,"숫자의 길이가 잘못됐습니다.");
        uint64_t start=pos;
        for(unsigned j=0;j<n;j++) {
            uint64_t v=rx_read_word(ram,&pos,end,pc);
            if(v>=RX_RADIX||(j+1==n&&(!v||(n==RX_DIGITS&&v>=10))))
                rv_fault("E_RV_BOARD",pc,"숫자 조각의 범위를 확인하세요.");
        }
        if(k) {
            if(n==1&&rv_read(ram+(start-RV_RAM),8)==1) break;
            if(!sign) rv_fault("E_RV_BOARD",pc,"0의 분모는 1이어야 합니다.");
            *out++='/';
        }
        if(!n) *out++='0';
        for(unsigned j=(unsigned)n;j--;) {
            unsigned v=(unsigned)rv_read(ram+(start-RV_RAM)+8*j,8);
            out+=sprintf(out,j+1==n?"%u":"%09u",v);
        }
    }
    *out=0;
    return text;
}
/* Before the read-only segment was introduced, only RAM held text.
   Those builds pass NULL and never access a segment descriptor. */
#ifndef OMNIS_RV_ROM
typedef struct RomView RomView;
#endif
#ifdef OMNIS_RV_STATES
#include "state_read.inc"
#endif
enum { RV_INSTRUCTION_LIMIT=32000000 };
/* The image and the writable arena live across yields. Neither the
   interpreter nor a suspended board borrows storage from another board. */
typedef struct {
    uint64_t x[32],pc;
    unsigned count,limit,stack,switches;
    const unsigned char *rom;
    size_t bytes;
#ifdef OMNIS_RV_ROM
    RomView view;
#endif
    unsigned char *ram;
    unsigned *visits;
    const char *fault;
    int halted;
} RvBoard;

static const char *rv_value(const RvBoard *board,char number[96]) {
    uint64_t result=board->x[10],tag=board->x[11],failed=board->x[12],pc=board->pc;
    const unsigned char *ram=board->ram;
#ifdef OMNIS_RV_STATES
#ifdef OMNIS_RV_ROM
    const RomView *view=&board->view;
#else
    const RomView *view=NULL;
#endif
#endif
    if(board->fault) rv_fault("E_RV_BOARD",pc,board->fault);
    if(!board->halted) rv_fault("E_RESOURCE",pc,"보드 명령 실행 한도를 넘었습니다.");
    const char *value=NULL;
    if(tag==RV_POWER_DOMAIN) rv_fault("E_DOMAIN",pc,"0의 0제곱은 정의하지 않습니다.");
    if(tag==RV_RANGE) rv_fault("E_RV_RANGE",pc,"64비트로 정확하게 계산할 수 없습니다. 일반 실행기를 사용하세요.");
    if(tag==RV_DOMAIN) rv_fault("E_DOMAIN",pc,"반복 횟수는 0 이상이어야 합니다.");
    if(tag==RV_ZERO_DIVIDE) rv_fault("E_ZERO_DIVIDE",pc,"0으로 나눌 수 없습니다.");
    if(tag==RV_LIMIT) rv_fault("E_RESOURCE",pc,"계산 횟수, 호출 공간 또는 숫자 저장 한도를 넘었습니다.");
#ifdef OMNIS_RV_STATES
    if(tag==ST_TEXT||tag>=256) value=state_report(ram,result,tag,failed,pc,view);
    else
#endif
    if(tag==RV_EXACT) value=rx_text(ram,result,pc);
    else if(tag==RV_INT||tag==RV_UINT||tag==RV_RESULT||tag==RV_URESULT) {
        int checked=tag==RV_RESULT||tag==RV_URESULT;
        int neg=(tag==RV_INT||tag==RV_RESULT)&&(result>>63);
        snprintf(number,96,"%s%s%llu%s",checked?"성공(":"",neg?"-":"",
                 (unsigned long long)(neg?0-result:result),checked?")":"");
        value=number;
        if(checked&&failed>1) rv_fault("E_RV_BOARD",pc,"잘못된 성공·실패 표시입니다.");
        if(checked&&failed) value="실패(\"E_RANGE\")";
    } else if(tag>=64&&tag<=191) {
        int width=1+(int)(tag&63),checked=tag>=128;
        if(checked&&failed>1) rv_fault("E_RV_BOARD",pc,"잘못된 성공·실패 표시입니다.");
        if(checked&&failed) value="실패(\"E_RANGE\")";
        else {
            if(result>fixed_mask(width)) rv_fault("E_RV_BOARD",pc,"비트열의 폭을 벗어났습니다.");
            char digits[67];
            snprintf(number,96,"%s%s%s",checked?"성공(":"",bit_string(digits,width,result),checked?")":"");
            value=number;
        }
    } else if((tag==RV_BOOL||tag==RV_TRUTH)&&result<=tag)
        value=result==2?"모름":result?"참":"거짓";
    else rv_fault("E_RV_BOARD",pc,"유효한 결과 없이 정지했습니다.");
    return value;
}
static void rv_open_board(RvBoard *board,const char *path,const char **digest) {
    tool_document_location(path);
#ifdef OMNIS_RV_ROM
    size_t total;
    const unsigned char *file=(const unsigned char *)read_file_bytes(path,ROM_FILE_MAX,&total);
    board->view=rom_parse(file,total,rv_elf_name(path));
    board->bytes=board->view.commands;
    board->rom=board->view.code;
    if(digest) *digest=revision_hash((const char *)file,total);
#else
    (void)digest;
    size_t bytes; int elf=rv_elf_name(path);
    unsigned char *rom=(unsigned char *)read_file_bytes(path,RV_MAX_CODE+RV_ELF,&bytes);
    if(elf) {
        if(bytes<RV_ELF) om_fail("E_RV_FILE","ELF 머리 부분이 부족합니다.");
        bytes-=RV_ELF;
        if(!rv_header_valid(rom,bytes)) om_fail("E_RV_FILE","OM-RV1 형식의 ELF가 아닙니다.");
        rom+=RV_ELF;
    }
    if(!bytes||bytes>RV_MAX_CODE||bytes%4) om_fail("E_RV_FILE","기계어 길이가 올바르지 않습니다.");
    board->bytes=bytes;
    board->rom=rom;
#endif
}
static void rv_start_board(RvBoard *board,unsigned limit) {
    board->pc=RV_ROM;
    board->limit=limit;
    board->ram=om_alloc(RV_RAM_SIZE);
}
/* A slice does no host I/O, allocation or diagnostic rendering. Count
   fetched words (including EBREAK), never a rejected instruction address.
   Return true at a terminal state, including exhaustion exactly on a yield. */
static int rv_advance(RvBoard *board,unsigned slice) {
    const unsigned char *rom=board->rom;
    unsigned char *ram=board->ram;
    uint64_t *x=board->x,pc=board->pc;
    unsigned stack=board->stack,switches=board->switches,count=board->count;
    unsigned stop=slice<board->limit-count?count+slice:board->limit;
    while(count<stop) {
        if((pc&3)||pc-RV_ROM>=board->bytes) {
            board->fault="명령 주소가 잘못됐습니다."; break;
        }
        ++count;
        if(board->visits) board->visits[(pc-RV_ROM)/4]++;
        uint32_t w=(uint32_t)rv_read(rom+(pc-RV_ROM),4);
        unsigned op=w&127,rd=(w>>7)&31,fn=(w>>12)&7,ext=w>>25;
        uint64_t a=x[(w>>15)&31],b=x[(w>>20)&31],n=rv_sign(w>>20,12);
        uint64_t next=pc+4,v=0;
        if(w==RV_BREAK) {
            board->halted=1; break;
        } else if(op==0x13) {
            unsigned sh=(w>>20)&63;
            if(fn==0) v=a+n;
            else if(fn==3) v=a<n;
            else if(fn==4) v=a^n;
            else if(fn==1&&(w>>26)==0) v=a<<sh;
            else if(fn==5&&(w>>26)==0) v=a>>sh;
            else if(fn==5&&(w>>26)==16) v=(a>>63)?~((~a)>>sh):a>>sh;
            else goto invalid;
        } else if(op==0x33) {
            if(ext==1&&fn==0) v=a*b;
            else if(ext==1&&fn==1) v=rv_mulh(a,b);
            else if(ext==1&&fn==3) v=rv_mulh(a,b)+((a>>63)?b:0)+((b>>63)?a:0);
            else if(ext==1&&fn==5) v=b?a/b:UINT64_MAX;
            else if(ext==1&&fn==6) v=rv_rem(a,b);
            else if(ext==1&&fn==7) v=b?a%b:a;
            else if(ext==32&&fn==0) v=a-b;
            else if(ext!=0) goto invalid;
            else if(fn==0) v=a+b;
            else if(fn==1) v=a<<(b&63);
            else if(fn==5) v=a>>(b&63);
            else if(fn==2) v=rv_lt(a,b);
            else if(fn==3) v=a<b;
            else if(fn==4) v=a^b;
            else if(fn==6) v=a|b;
            else if(fn==7) v=a&b;
            else goto invalid;
#ifdef OMNIS_RV_ROM
        } else if(op==3&&board->view.data&&(fn==3||fn==4)&&a+n-ROM_BASE<board->view.bytes) {
            uint64_t off=a+n-ROM_BASE;
            if(fn==3) {
                if((off&7)||!board->view.starts[off/8]) {
                    board->fault="글자 길이의 시작 주소가 아닙니다."; break;
                }
                v=rv_read(board->view.data+off,8);
            } else v=board->view.data[off];
#endif
        } else if((op==3||op==0x23)&&fn==3) {
            if(op==0x23) n=rv_sign((ext<<5)|rd,12);
            uint64_t off=a+n-RV_RAM;
            if((off&7)||off>RV_RAM_SIZE-8) {
                board->fault="자료 주소가 잘못됐습니다."; break;
            }
            if(op==3) v=rv_read(ram+off,8);
            else { rv_put(ram+off,b,8); rd=0; }
        } else if(op==0x6f) {
            uint32_t off=((w>>31)<<20)|(w&0xff000)|(((w>>20)&1)<<11)|(((w>>21)&1023)<<1);
            v=next; next=pc+rv_sign(off,21);
        } else if(op==0x67&&fn==0) {
            v=next; next=(a+n)&~UINT64_C(1);
        } else if(op==0x63) {
            int take;
            if(fn==0) take=a==b;
            else if(fn==1) take=a!=b;
            else if(fn==5) take=!rv_lt(a,b);
            else goto invalid;
            uint32_t off=((w>>31)<<12)|((rd&1)<<11)|((ext&63)<<5)|(rd&30);
            if(take) next=pc+rv_sign(off,13);
            rd=0;
        } else goto invalid;
        if(rd==RX_END&&((v==RX_HIGH&&x[rd]==RX_STACK)||(v==RX_STACK&&x[rd]==RX_HIGH))) ++switches;
        if(rd) x[rd]=v;
        if(rd==2&&v>=RV_RAM&&v<=RV_RAM+RV_RAM_SIZE&&RV_RAM+RV_RAM_SIZE-v>stack)
            stack=(unsigned)(RV_RAM+RV_RAM_SIZE-v);
        pc=next; continue;
invalid:
        board->fault="이 시험 보드에서 지원하지 않는 명령입니다.";
        break;
    }
    board->pc=pc; board->count=count;
    board->stack=stack; board->switches=switches;
    return board->halted || board->fault || count==board->limit;
}

/* A matching code segment alone does not bind a program with ROM data. */
#ifdef OMNIS_RV_ROM
static void rv_match_rom(const RomView *image,const RomView *expected) {
    if(image->commands!=expected->commands || memcmp(image->code,expected->code,image->commands) ||
       image->bytes!=expected->bytes || (image->bytes&&memcmp(image->data,expected->data,image->bytes)))
        om_fail("E_RV_MISMATCH","이 원본에서 다시 만든 기계어와 다릅니다.");
}
#endif
static RvDebug rv_bind_board(const RvBoard *board,const RvEmit *e) {
#ifdef OMNIS_RV_ROM
    RomView expected={.code=e->code,.commands=(size_t)e->pc,.data=e->data,.bytes=e->data_size};
    rv_match_rom(&board->view,&expected);
#else
    if((size_t)e->pc!=board->bytes||memcmp(e->code,board->rom,board->bytes))
        om_fail("E_RV_MISMATCH","이 원본에서 다시 만든 기계어와 다릅니다.");
#endif
    return (RvDebug){e->program.code,e->functions,e->program.functions,e->rx?RV_ROM+e->rx[RX_copy]:0};
}
static uint64_t rv_diagnostic_pc(const RvBoard *board,const RvDebug *debug) {
    if(!board->halted&&!board->fault&&debug->kernel&&board->pc>=debug->kernel&&
       board->x[RX_LINK]>=RV_ROM&&board->x[RX_LINK]<debug->kernel) return board->x[RX_LINK];
    return board->pc;
}
enum { RV_PRINT_VALUE, RV_PRINT_STATS, RV_PRINT_PROFILE };
static int rv_run_checked(const char *path,int report,const char *source,const char *entry,const RvEmit *prepared,int exact) {
    RvBoard board={0};
    rv_open_board(&board,path,NULL);
    RvDebug debug={0};
    RvTrace trace={0};
    if(source) {
        RvEmit e=prepared?*prepared:rv_make(source,entry,0,exact);
        tool_document_location(source);
        debug=rv_bind_board(&board,&e);
#ifndef OMNIS_SOURCE_COMPILER
        if(rv_profile) report=RV_PRINT_PROFILE;
#endif
        if(report==RV_PRINT_PROFILE) trace=rv_profile_begin(&e);
    }
#ifdef OMNIS_SOURCE_COMPILER
    om_memory_begin();
#endif
    rv_start_board(&board,RV_INSTRUCTION_LIMIT);
    board.visits=trace.visits;
    rv_advance(&board,RV_INSTRUCTION_LIMIT);
    board.pc=rv_diagnostic_pc(&board,&debug);
    SourceLocation site=rv_locate(&debug,board.pc);
    if(site.line) task_run->site=site;
    char number[96];
    const char *value=rv_value(&board,number);
    unsigned count=board.count,stack=board.stack,switches=board.switches;
    if(trace.visits) rv_profile_end(&trace,value,count,stack,switches);
    else if(report==RV_PRINT_STATS) {
        /* Finish all fallible allocations before publishing any JSON. */
        char local[256];
        Buffer escaped={local,0,sizeof(local)};
        json_string(&escaped,value);
        printf("{\"instructions\":%u,\"stack_peak\":%u,",count,stack);
        if(switches) printf("\"bank_switches\":%u,",switches);
        printf("\"value\":%s}\n",escaped.data);
    } else puts(value);
    return 0;
}
static int rv_run(const char *path,int stats,const char *source,const char *entry,int exact) {
    return rv_run_checked(path,stats,source,entry,NULL,exact);
}
