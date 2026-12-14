"""A complete scan of an inert shorter loop must agree with every positive result."""
from statistics import median
import isolation_release as rel
from test_build_isolation import (ROOT,TOOL,examples,tools,Path,tempfile,previous,read,save,packed,ok,
                                  json,digest,labels)
from review_fold_file import sample

def identity(site):
    start=site["start"]
    return start["function"],start["path"],start["pc"],site["operation"],site["target"]["function"]

def run():
    rel.setup()
    pairs={};cost={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w)
        results=read("isolation")["programs"]
        for k,(source,want,canRun) in examples(1).items():
            if k in ("depth","depthReturn"):continue
            d=w/k;d.mkdir()
            p=packed(d,k,source);b=d/"base.obc"
            small=json.loads(ok(TOOL,"build",p,b,"--review-tasks"))["taskFlow"]
            assert small["scanComplete"] and small==json.loads(ok(old,"check-tasks",b))
            exact={identity(s):s["status"] for s in small["sites"]}
            v=results[k]["flow"]
            retained={identity(s):s["status"] for s in v["sites"] if s["status"]!="review"}
            assert all(exact.get(key)==status for key,status in retained.items())
            assert set(exact)<={identity(s) for s in v["sites"]}
            pairs[k]=dict(source=digest(p),complete=small,matched=len(retained))
            if k not in ("startDrop","shared","delayedWait","backEdge"):continue
            p=packed(w,k,examples()[k][0]);b=w/(k+".obc")
            ok(TOOL,"build",p,b)
            measures={"before":[],"flow":[]}
            for j in range(12):
                for key,tool in [("before",old),("flow",TOOL)][::1 if j%2 else -1]:
                    rc,raw,err,stats=sample([tool,"check-tasks",b])
                    assert not rc and not err and json.loads(raw)==results[k][key]
                    measures[key].append(stats)
            cost[k]={key:dict(samples=series,ms=round(median(s["ms"] for s in series),3),
                         peakWorkingSet=median(s["peakWorkingSet"] for s in series)) for key,series in measures.items()}
    return dict(toolSha256=tools(),pairs=pairs,cost=cost)

if __name__=="__main__":
    data=run();save("paired-limits",data)
    print("PASS",len(data["pairs"]),sum(x["matched"] for x in data["pairs"].values()))
    for name,d in data["cost"].items():print(name,[(i["ms"],i["peakWorkingSet"]) for i in d.values()])
