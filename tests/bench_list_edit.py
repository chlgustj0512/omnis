"""Rotate five controls, time only post-selection work. Same old/new on every path."""
from review_list_edit import (pairs,command,elapsed,context,Counts,wire,key,stable,
    EXE,BEFORE,ROOT,tempfile,Path,sys,save,get,checked,digest,patch,perf_counter)
from signature_cases import EDIT
import operand_delta as delta
from collections import defaultdict
MODES=["plain","typed","prior","direct","confirm"]
def summary(rows):
    groups=defaultdict(list)
    for r in rows:groups[r["mode"]].append(r)
    assert set(groups)==set(MODES)
    ret={}
    for k,group in groups.items():
        assert len(group)==10 and all(sorted(r["order"]for r in group).count(i)==2 for i in range(5))
        assert len(set(wire(r["transport"])for r in group))==1
        assert len(set(r["output"]for r in group))==1
        ret[k]=dict(**elapsed(group),transport=group[0]["transport"])
    return ret
def run(w):
    helper=w/"helper.obc";checked(BEFORE,"build",delta.SOURCE,helper)
    cost=Counts();result={}
    for name,change in EDIT.items():
        p=w/name;p.mkdir()
        with context():docs,values=pairs.prepare(p,name,helper)
        data=[];proof=None;fingerprint=None
        for i in range(10):
            off=i%5
            for j,m in enumerate(MODES[off:]+MODES[:off]):
                folder=p/f"{i}-{j}";folder.mkdir()
                lang=m if m in ("plain","typed")else "omnis"
                with patch.object(pairs,"EXE",BEFORE):
                    begin=perf_counter()
                    if m in ("direct","confirm"):
                        res=command(folder,docs[lang],values,name,change,m)
                    else:res=pairs.act(folder,helper,docs[lang],values,name,change,lang)
                    ms=round((perf_counter()-begin)*1000,3)
                assert res["receipt"]["status"]=="applied"
                if lang=="omnis":
                    h=digest(folder/"verified.ons")
                    if proof is None:proof=h
                    assert h==proof
                if fingerprint is None:fingerprint=res["output"]
                assert fingerprint==res["output"]
                record=[*res["selection"],res["request"],*res["internal"],res["receipt"]]
                data.append(dict(mode=m,order=j,round=i,ms=ms,timings=res["timings"],output=res["output"],
                    wire=key(wire(record)),transport=cost(wire(record))))
        result[name]=dict(items=len(values),artifact=proof,rows=data,summary=summary(data))
    return dict(binary=digest(EXE),previous=digest(BEFORE),cases=result)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    if "--record"in sys.argv:save("rotated",r)
    assert stable(r)==stable(get("rotated"))
    for name,v in r["cases"].items():print(name,[(k,z["ms"],z["peakWorkingSet"],z["transport"]["o200k_base"])for k,z in v["summary"].items()])
