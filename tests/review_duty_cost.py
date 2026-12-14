"""Counterbalanced CLI measurements including launch. Require byte identity of old/new v1 views."""
import json,tempfile
from pathlib import Path
from statistics import median
from review_build_paths import Counts,sample,SIZES
from review_task_audit import source
from test_build_duty import ROOT,OUT,LAST,TOOL,PRIOR,STAGE,FILES,packed,ok,digest,tools,previous,parsed,save

def commands(old,image):
    return dict(oldRun=[old,"run",image],run=[TOOL,"run",image],
                oldSummary=[old,"audit-tasks",image],summary=[TOOL,"audit-tasks",image],
                oldEvents=[old,"audit-tasks",image,"--events"],events=[TOOL,"audit-tasks",image,"--events"],
                causes=[TOOL,"audit-tasks",image,"--responsibility"],
                detail=[TOOL,"audit-tasks",image,"--responsibility","--events"])

def run(w,old,n,count,ref):
    tag="batch"+str(n);p=packed(w,tag,source(n))
    image=w/(tag+".obc");ok(TOOL,"build",p,image)
    assert digest(p)==ref["package"] and digest(image)==ref["image"]
    options=commands(old,image);order=list(options)
    times={k:[] for k in order};raw={}
    for i in range(2*len(order)):
        seq=order[i%len(order):]+order[:i%len(order)]
        for k in seq[::1 if i<len(order) else -1]:
            code,out,err,stats=sample(options[k])
            assert code==0 and not err and raw.setdefault(k,out)==out
            times[k].append(stats)
    for a,b in (("oldRun","run"),("oldSummary","summary"),("oldEvents","events")):
        assert raw[a]==raw[b]
    v1=json.loads(raw["summary"]);v2=json.loads(raw["causes"])
    assert v1==ref["summary"] and v1["format"]=="omnis-task-audit/1"
    assert all(v2[k]==v for k,v in v1.items() if k!="format")
    a=parsed(raw["detail"],image)
    assert a.review()["unread"]==a.end["unreadByCause"]["failed"]==1
    assert a.review()["distinct"]==1 and a.end["reads"]==n
    path=OUT/f"captures/{tag}.jsonl";path.write_bytes(raw["detail"])
    results={k:dict(samples=t,ms=round(median(x["ms"] for x in t),3),
                    peakWorkingSet=median(x["peakWorkingSet"] for x in t),
                    bytes=len(raw[k]),tokens=count(raw[k].decode().strip())) for k,t in times.items()}
    return dict(image=digest(image),capture=a.digest,package=digest(p),measurements=results,review=a.review())
def main():
    count=Counts()
    refs=json.loads((LAST/"cost.json").read_bytes())
    assert refs["toolSha256"]==json.loads((LAST/"verification.json").read_bytes())["toolSha256"]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w)
        assert {k:digest(old.parent/k) for k in FILES}==refs["toolSha256"]
        data=dict(toolSha256=tools(),prior=digest(PRIOR),modelCalls=0,
                  sizes={k:[(old.parent/k).stat().st_size,(STAGE/k).stat().st_size] for k in FILES},cases={})
        for n in SIZES:
            part=run(w,old,n,count,refs["cases"][str(n)])
            data["cases"][str(n)]=part
            print(n,[(k,v["ms"],v["peakWorkingSet"]) for k,v in part["measurements"].items()],flush=True)
        save("cost",data)
if __name__=="__main__":main()
