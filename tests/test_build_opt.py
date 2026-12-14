"""Differential test against the unchanged compact and complete emitters."""
import opt_release as rel
rel.setup()
import test_build_small as small
from test_build_small import (ROOT,TOOL,FRESH,STRESS,ok,read,save,json,Path,tempfile,tools,digest,independent,
                              failed,match,program,SMALL,segment)
from unittest.mock import patch
OPT="--exact-opt"

def check(tag,d,src,entry,flags,old,code,compact):
    raw=d/"opt.bin";elf=d/"opt.elf"
    args=(*entry,OPT,*flags)
    assert json.loads(ok(TOOL,"build",src,elf,"--rv64",*args))["target"]=="rv64-exact-opt"
    if flags:ok(TOOL,"build",src,raw,"--rv64",*args)
    else:ok(FRESH,"build-rv64",src,raw,*args)
    data=segment(elf)
    assert data==raw.read_bytes()
    m=json.loads(ok(TOOL,"map-rv64",src,*args))
    assert m["numeric"]=="exact" and m["bytes"]==len(data) and m["sha256"]==digest(raw)
    assert m["arithmeticStart"]==max(f["end"] for f in m["functions"])
    assert m["arithmeticBytes"]==m["base"]+len(data)-m["arithmeticStart"]
    assert m["integerSites"]>=0 and "omittedBytes" not in m
    if not m["integerSites"]:assert raw.read_bytes()==(d/"small.bin").read_bytes()
    value,pc,ticks=independent(data)
    assert (value,ticks)==(old["expected"],old["remaining"]),tag
    result=dict(compact=compact["small"],bytes=len(data),sha256=digest(raw),sites=m["integerSites"],
                remaining=ticks,halt=pc,helperBytes=m["arithmeticBytes"])
    if value.startswith("E_"):
        diag=failed(value,TOOL,"verify-rv64",elf,src,*args,"--stats")
        f,=[f for f in m["functions"] if f["start"]<=pc<f["end"]]
        site=max((x for x in f["sites"] if x["pc"]<=pc),key=lambda x:x["pc"])
        assert {k:v for k,v in site.items() if k!="pc"}=={k:v for k,v in old["site"].items() if k!="pc"}
        assert hex(pc) in diag and "["+site["path"]+"]" in diag
        if "id" in site:assert site["id"] in diag
        result.update(site=site)
    else:
        stats=json.loads(ok(TOOL,"verify-rv64",elf,src,*args,"--stats"))
        assert stats.pop("value")==value and stats["instructions"]>0
        assert set(stats)=={k for k in ("instructions","stack_peak","bank_switches") if k in old}
        assert all(stats[k]==old[k] for k in stats if k!="instructions")
        result.update(before=old["instructions"],**stats)
    if not flags and old["family"]!="expression":
        assert json.loads(ok(FRESH,"map-rv64",src,*args))==m
        match(value,STRESS,"verify-rv64",raw,src,*args)
    return result

def collect(w):
    rows={}
    original=small.check
    def compare(tag,*args):
        compact=original(tag,*args)
        rows[tag]=check(tag,*args,compact)
        return compact
    with patch.object(small,"check",side_effect=compare):
        report,short=small.collect(w)
    assert short["cases"]==rel.prior("small")["cases"] and report["cases"]==rel.prior("exact")["cases"]
    assert rows["power"]["sites"] and not rows["third"]["sites"]
    assert len(rows)==205 and sum("site" in x for x in rows.values())==12
    return report,short,dict(toolSha256=tools(),prior=digest(rel.PRIOR),cases=rows)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as w:
        report,short,result=collect(Path(w))
        save("exact",report);save("small",short);save("opt",result)
        print("PASS",len(result["cases"]),result["cases"]["power"])
