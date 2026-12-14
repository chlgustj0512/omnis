"""Time the optional check on identical bytecode with both generations."""
import reread_release as rel
from test_build_reread import *

from review_fold_file import sample
from statistics import median

def measure(w,old,tag,src,reference):
    p=packed(w,tag,src);b=w/(tag+".obc")
    ok(TOOL,"build",p,b)
    assert digest(b)==reference["flow"]["artifactSha256"]
    stats={"before":[],"flow":[]}
    for j in range(12):
        for label,compiler in [("before",old),("flow",TOOL)][::1 if j%2 else -1]:
            rc,stdout,err,cost=sample([compiler,"check-tasks",b])
            assert not rc and not err and json.loads(stdout)==reference[label]
            stats[label].append(cost)
    return {key:dict(samples=rows,ms=round(median(r["ms"] for r in rows),3),
                peakWorkingSet=median(r["peakWorkingSet"] for r in rows),
                states=reference[key]["scanStates"],statuses=labels(reference[key]))
            for key,rows in stats.items()}

def main():
    rel.setup();items={};data=read("reread")["groups"]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=rel.previous(w)
        for group,fn in [("matrix",cases),("transitions",transitions)]:
            for k,text,*_ in fn():
                if k in ("boolean0Not1","boolean1Not1","logic2Same0","onlyOnce","toggle128","transfer128"):
                    items[k]=measure(w,old,k,text,data[group][k])
        for n in (3,9):
            k=f"wide{n}"
            items[k]=measure(w,old,k,saturated(n),data["stress"][k])
    for key,pair in items.items():
        print(key,[(v["states"],v["ms"],v["peakWorkingSet"]) for v in pair.values()])
    save("timings",dict(toolSha256=tools(),prior=digest(PRIOR),cases=items))
if __name__=="__main__":main()
