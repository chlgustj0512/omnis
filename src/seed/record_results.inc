/* Only result-bearing leaves have a slot. Fields of expressions start
   at zero. Slots of locals are relative to the containing function. */
typedef struct { uint64_t bits[RF_WORDS]; } ResultFields;
enum { REC_MOVE=1,REC_PEEK,REC_EXTRACT,REC_OVERWRITE };
typedef struct { uint64_t passed,kept,lost; } SplitDecision;
#ifdef OMNIS_BOOTSTRAP_NATIVE
static int split_enabled;
static unsigned split_words,split_calls,split_reuses;
typedef struct {
    uint64_t pending;
    unsigned mode,start,width;
    SplitDecision decision;
} SplitMemo;
static SplitMemo split_memo[128];
static void begin_record_results(void) {
    split_enabled=om_split_available();
    memset(split_memo,0,sizeof(split_memo));
}
#endif
static uint64_t low_bits(unsigned width) {
    return width?UINT64_MAX>>(64-width):0;
}
static SplitDecision split_word(unsigned mode,uint64_t pending,unsigned start,unsigned width) {
    uint64_t mask=width?low_bits(width)<<start:0;
    uint64_t inside=pending&mask,outside=pending&~mask;
    SplitDecision expected={
        mode==REC_OVERWRITE?0:inside,
        mode==REC_PEEK?pending:mode==REC_EXTRACT?0:outside,
        mode==REC_EXTRACT?outside:mode==REC_OVERWRITE?inside:0
    };
#ifdef OMNIS_BOOTSTRAP_NATIVE
    if(split_enabled) {
        static const char *const names[]={"","move","peek","extract","overwrite"};
        ++split_words;
        SplitMemo *m=&split_memo[result_index(pending,start*65+width,mode)];
        if(m->mode==mode && m->pending==pending && m->start==start && m->width==width) {
            ++split_reuses;
            return m->decision;
        }
        ++split_calls;
        uint64_t answer[3];
        om_split_results(names[mode],pending,start,width,answer);
        if(answer[0]!=expected.passed || answer[1]!=expected.kept || answer[2]!=expected.lost)
            om_fail("E_BIND_PROFILE","묶음에서 전달하거나 보관하거나 잃는 결과가 기준 규칙과 다릅니다.");
        SplitDecision d={answer[0],answer[1],answer[2]};
        *m=(SplitMemo){pending,mode,start,width,d};
        return d;
    }
#endif
    return expected;
}
/* Add an already bounded word to a disjoint, initially empty region. */
static void put_result_word(ResultFields *dst,int offset,uint64_t value) {
    int i=offset/64,shift=offset%64;
    dst->bits[i]|=value<<shift;
    if(shift && i+1<RF_WORDS) dst->bits[i+1]|=value>>(64-shift);
}
/* -1 = lost a result, 0 = no pending result, 1 = passed a result.
   For a temporary even a zero-width read must inspect all other words. */
static int split_region(unsigned mode,uint64_t *source,int extent,int start,int width,ResultFields *dst) {
    if(start<0 || width<0 || extent>MAX_LOCALS || start>extent-width)
        om_fail("E_INTERNAL","결과 칸의 범위가 올바르지 않습니다.");
    int pending=0,end=start+width;
    int first=mode==REC_EXTRACT?0:start/64,last=mode==REC_EXTRACT?extent:end;
    for(int i=first;i*64<last;++i) {
        if(!source[i]) continue;
        int base=i*64;
        int a=start>base?start:base,b=end<base+64?end:base+64;
        int shift=a<b?a-base:0;
        SplitDecision d=split_word(mode,source[i],(unsigned)shift,a<b?(unsigned)(b-a):0);
        if(d.lost) return -1;
        if(mode==REC_MOVE) source[i]=d.kept;
        if(d.passed) {
            pending=1;
            if(dst) put_result_word(dst,a-start,d.passed>>shift);
        }
    }
    return pending;
}
