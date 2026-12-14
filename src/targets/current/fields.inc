#include "address_id.h"
/* The bit positions, split fields, limits and fixed opcodes come from
   명령배치.omni. No instruction-specific shifts or masks live in this loop. */
#include "generated_fields.h"
enum { FORM_I, FORM_R, FORM_S, FORM_J, FORM_B, FORM_COUNT };
static const char *rv_formats[]={"I","R","S","J","B"};
enum { RV_WINDOW=32 };
typedef struct { unsigned format; int args[6]; uint32_t word; } RvWitness;
static RvWitness rv_witness[RV_WINDOW];
static int rv_explain;
static unsigned rv_first,rv_rows,rv_counts[FORM_COUNT];

static void rv_fields(RvEmit *e,int kind,int op,int rd,int fn,int a,int b,int x) {
    if(e->omit) return;
    core_require(kind>=0 && kind<FORM_COUNT);
    int values[]={op,rd,fn,a,b,x};
    for(int i=0;i<6;i++) {
        int z=values[i],n=rv_limits[kind][i];
        core_require(n==0 ? z==0 : (n>0 ? z>=0 && z<n : z>=n && z< -n));
    }
    if(kind==FORM_J || kind==FORM_B) core_require(!(x&3));
    const unsigned *row=rv_spec[kind];
    if(row[0]) values[0]=(int)row[0];
    uint32_t word=0;
    for(unsigned j=1;j<rv_length[kind];j+=4) {
        uint32_t value=(uint32_t)values[row[j]-1];
        word|=((value>>row[j+1])&row[j+2])<<row[j+3];
    }
    if(rv_explain && e->code) {
        unsigned index=(unsigned)e->pc/4;
        rv_counts[kind]++;
        if(index>=rv_first && index-rv_first<RV_WINDOW) {
            RvWitness *item=rv_witness+(index-rv_first);
            rv_rows++;
            item->format=(unsigned)kind;
            item->word=word;
            memcpy(item->args,values,sizeof(values));
        }
    }
    rv_word(e,word);
}

static void rx_plan_details(const RvEmit *e);
static void rv_details(const RvEmit *e) {
    unsigned total=(unsigned)e->pc/4,count=0;
    if(rv_first>=total) om_fail("E_RV_PAGE","마지막 기계어 명령을 넘었습니다.");
    for(int k=0;k<FORM_COUNT;k++) count+=rv_counts[k];
    core_require(total==count && rv_rows==(total-rv_first>RV_WINDOW?RV_WINDOW:total-rv_first));
    for(unsigned i=0;i<rv_rows;i++) {
        const unsigned char *p=e->code+(rv_first+i)*4;
        uint32_t stored=(uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
        core_require(stored==rv_witness[i].word);
    }
    printf("{\"format\":\"omnis-rv-fields/1\",\"rules\":\"%s\",\"words\":%u,\"page\":%u,\"more\":%s,\"counts\":{",
           rv_rules_sha,total,rv_first/RV_WINDOW+1,rv_first+rv_rows<total?"true":"false");
    for(int k=0;k<FORM_COUNT;k++) printf("%s\"%s\":%u",k?",":"",rv_formats[k],rv_counts[k]);
    fputs("},\"instructions\":[",stdout);
    for(unsigned i=0;i<rv_rows;i++) {
        const RvWitness *item=rv_witness+i;
        printf("%s{\"pc\":%u,\"form\":\"%s\",\"word\":\"%08x\",\"fields\":[",i?",":"",
               RV_ROM+4*(rv_first+i),rv_formats[item->format],(unsigned)item->word);
        for(int j=0;j<6;j++) printf("%s%d",j?",":"",item->args[j]);
        putchar(']');
        if(item->format==FORM_B || item->format==FORM_J)
            printf(",\"target\":%d",(int)(RV_ROM+4*(rv_first+i))+item->args[5]);
        if(item->format==FORM_B) {
            int fn=item->args[2];
            printf(",\"test\":\"%s\",\"next\":%u,\"skippedWords\":%d",
                   fn==0?"same":fn==1?"different":"atLeast",RV_ROM+4*(rv_first+i+1),item->args[5]/4-1);
        }
        putchar('}');
    }
    printf("],\"addressRules\":\"%s\",",RV_ADDRESS_ID);
    rx_plan_details(e);
    fputs("\"map\":",stdout);
}

static int rv_show_args(int argc,wchar_t **argv) {
    /* Forward to the normal frontend and source map. No new source reader. */
    if(argc<3 || wcscmp(argv[1],L"explain-rv64")) return argc;
    rv_explain=1;
    int pos=2;
    if(!wcscmp(argv[pos],L"--page")) {
        if(argc<5) return 0;
        const wchar_t *p=argv[3];
        unsigned page=0;
        while(*p) {
            if(*p<L'0'||*p>L'9'||page>RV_MAX_CODE/(4u*RV_WINDOW)) return 0;
            page=page*10+(unsigned)(*p++-L'0');
        }
        if(!page || page>RV_MAX_CODE/(4u*RV_WINDOW)) return 0;
        rv_first=(page-1)*RV_WINDOW;
        pos+=2;
    }
    argv[1]=L"map-rv64";
    if(pos>2) {
        for(int i=pos;i<=argc;i++) argv[i-2]=argv[i];
        argc-=2;
    }
    return argc;
}
