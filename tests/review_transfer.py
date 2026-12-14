"""Time the optional check on identical bytecode with both generations."""
import transfer_release as rel
from test_build_transfer import *
from test_transfer_contract import rotate,swap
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
                states=reference[key]["scanStates"],copyRounds=reference[key].get("copyRounds",0))
            for key,rows in stats.items()}

def main():
    rel.setup();items={};data=read("transfer");extra=read("contract")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=rel.previous(w)
        for k in ("startDrop","delayedWait","backEdge","shared"):
            items[k]=measure(w,old,k,examples()[k][0],data["fixed"][k])
        for k,text in [("swap2",swap(2)),("swap128",swap(128)),("rotate127",rotate(127))]:
            items[k]=measure(w,old,k,text,extra["programs"][k])
        d=w/"fallback";d.mkdir()
        items["arithmetic"]=measure(d,old,"delayedWait",examples()["delayedWait"][0].replace(
                "const local value:1","const local value:1+0"),data["fallback"]["delayedWait"])
    for key,pair in items.items():
        print(key,[(v["states"],v["ms"],v["peakWorkingSet"]) for v in pair.values()])
    save("timings",dict(toolSha256=tools(),prior=digest(PRIOR),cases=items))
if __name__=="__main__":main()
