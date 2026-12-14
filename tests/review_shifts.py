"""Time the optional check on identical bytecode with both generations."""
import shifts_release as rel
from test_build_shifts import *
from test_shift_flow import groups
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
                states=reference[key]["scanStates"],integerRounds=reference[key].get("integerRounds",0))
            for key,rows in stats.items()}

def main():
    rel.setup();items={};data=read("shifts");extra=read("shift-flow")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=rel.previous(w)
        for k in ("startDrop","delayedWait","backEdge","shared"):
            items[k]=measure(w,old,k,examples()[k][0].replace("const local value:1","const local value:1+0"),data["recovered"][k])
        for k,text,*_ in groups():
            if k in ("sum","lower","pair2","pair128"):
                items[k]=measure(w,old,k,text,extra["programs"][k])
    for key,pair in items.items():
        print(key,[(v["states"],v["ms"],v["peakWorkingSet"]) for v in pair.values()])
    save("timings",dict(toolSha256=tools(),prior=digest(PRIOR),cases=items))
if __name__=="__main__":main()
