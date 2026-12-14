"""Independently reconstruct helper reachability from full RV64 bytes.
Do not rely on label names, the compiler's graph, or one dynamic run."""
import small_release as rel
rel.setup()
import test_build_exact as full
from test_build_exact import (ROOT,OUT,TOOL,STAGE,FRESH,STRESS,FILES,ok,read,save,json,Path,tempfile,
                               tools,digest,sha256,struct,independent,segment,failed,match,program,DEMO)

def offset(word):
    op=word&127
    if op==0x6f:
        v=((word>>31)<<20)|(word&0xff000)|((word>>9)&0x800)|((word>>20)&0x7fe)
        return v-(1<<21) if v>=1<<20 else v
    assert op==0x63
    v=((word>>31)<<12)|((word<<4)&0x800)|((word>>20)&0x7e0)|((word>>7)&30)
    return v-(1<<13) if v>=1<<12 else v

def reachable(plain,small,cut):
    def words(raw):
        return {4*j:w for j,(w,) in enumerate(struct.iter_unpack("<I",raw))}
    a,b=words(plain),words(small)
    assert 0<cut<=len(small)<=len(plain) and cut%4==0
    live=set(range(0,cut,4))
    work=[i+offset(a[i]) for i in live if a[i]&127==0x6f and i+offset(a[i])>=cut]
    roots=set(work)
    while work:
        i=work.pop()
        assert i>=cut and i in a
        if i in live:continue
        live.add(i)
        w=a[i];op=w&127
        if op==0x67:
            # Only returns through saved link registers are allowed.
            assert (w>>15)&31 in (1,23,27) and w&0xfff07fff==0x67
            continue
        if op in (0x63,0x6f):
            work.append(i+offset(w))
            if op==0x6f and ((w>>7)&31)==0:continue
        else:assert op in (0x03,0x13,0x23,0x33)
        work.append(i+4)
    assert len(live)==len(b),(len(live),len(b))
    reloc=dict(zip(sorted(live),b,strict=True))
    for i,j in reloc.items():
        w,x=a[i],b[j]
        if w&127==0x6f:
            assert w&4095==x&4095
            assert reloc[i+offset(w)]==j+offset(x)
        else:
            assert w==x
            if w&127==0x63:assert reloc[i+offset(w)]==j+offset(x)
    return len(roots)

SMALL="--exact-small"
def check(tag,d,src,entry,flags,old,code):
    raw=d/"small.bin";elf=d/"small.elf"
    args=(*entry,SMALL,*flags)
    result=json.loads(ok(TOOL,"build",src,elf,"--rv64",*args))
    assert result["target"]=="rv64-exact-small"
    if flags:ok(TOOL,"build",src,raw,"--rv64",*args)
    else:ok(FRESH,"build-rv64",src,raw,*args)
    data=segment(elf)
    assert data==raw.read_bytes()
    m=json.loads(ok(TOOL,"map-rv64",src,*args))
    assert m["numeric"]=="exact" and m["bytes"]==len(data) and m["sha256"]==digest(raw)
    cut=m["arithmeticStart"]-m["base"]
    assert m["arithmeticStart"]==max(f["end"] for f in m["functions"])
    assert m["arithmeticBytes"]==len(data)-cut and m["omittedBytes"]==len(code)-len(data)
    roots=reachable(code,data,cut)
    want=old["expected"]
    assert independent(data)==(want,old["halt"],old["remaining"]),tag
    o=match(want,TOOL,"verify-rv64",elf,src,*args) if want.startswith("E_") else None
    if o is not None:
        assert hex(old["halt"]) in o and "["+old["site"]["path"]+"]" in o
        if "id" in old["site"]:assert old["site"]["id"] in o
    else:
        stats=json.loads(ok(TOOL,"verify-rv64",elf,src,*args,"--stats"))
        assert stats.pop("value")==want
        assert stats=={k:old[k] for k in ("instructions","stack_peak","bank_switches") if k in old}
    if not flags and old["family"]!="expression":
        assert json.loads(ok(FRESH,"map-rv64",src,*args))==m
        match(want,STRESS,"verify-rv64",raw,src,*args)
    return dict(full=len(code),small=len(data),omitted=len(code)-len(data),helperBytes=len(data)-cut,
                roots=roots,sha256=digest(raw),arithmeticStart=m["arithmeticStart"])

def collect(w):
    rows={}
    def compare(tag,*args):
        rows[tag]=check(tag,*args)
    cases,previous=full.verify(w,full.rel.previous(w),compare=compare)
    frozen=rel.prior("exact")
    assert cases==frozen["cases"] and previous==frozen["previous"]
    report=dict(toolSha256=tools(),fresh=digest(FRESH),stress=digest(STRESS),prior=digest(full.rel.PRIOR),
                reference=full.REFERENCE,unicorn=full.uc.__version__,seed=full.SEED,probes=full.probes(),cases=cases,
                previous=previous,controls=full.controls(w),comparison=full.comparison(w,cases))
    assert all(report[k]==frozen[k] for k in ("controls","comparison","probes"))
    assert len(rows)==205 and all(r["omitted"]>=0 for r in rows.values())
    assert rows["literal1"]["helperBytes"]==0 and rows["power"]["omitted"]>0
    return report,dict(toolSha256=tools(),prior=digest(rel.PRIOR),cases=rows)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as w:
        full_report,small=collect(Path(w))
        save("exact",full_report);save("small",small)
        print("PASS",len(small["cases"]),small["cases"]["loop10000"])
