"""Score target selection without writes. Log tool text apart from model tokens."""
import re
from collections import Counter
from statistics import median
from project_market import EXE,OUT,DEMO,inputs,save,get,digest,wire,key,json,sys,Path,VALUES,label,TASKS
from trial_project_items import collect,parse,menu,job,MODELS,ARMS
from review_fold_file import sample
from review_value_pairs import small,Counts
from verify_layout import stable
def request(which,*tail):
    cmd=[EXE,which,*inputs(),*map(str,tail)]
    rc,out,err,m=sample(cmd)
    assert (not rc and not err and out)or (rc==2 and not out and err)
    raw=(err if rc else out).decode().strip().replace(str(DEMO)+"\\","")
    if rc:
        status=re.search(r"\] (E_[A-Z_]+):",raw)[1]
        assert status in ("E_PRIOR","E_MISSING","E_MULTIPLE","E_INDEX")
        info=None
    else:status="ok";info=json.loads(raw)
    return status,info,[small(cmd),raw],m

def summary(rows):
    n=sum(v["correct"]for v in rows)
    def metric(fn):
        total=sum(fn(v)for v in rows)
        return dict(total=total,perCorrect=round(total/n,2)if n else None)
    def split(tag):
        return {k:metric(lambda v:v[tag][k])for k in ("o200k_base","cl100k_base","qwen")}
    return dict(tasks=len(rows),correct=n,wrongPlans=sum(v["unwanted"]for v in rows),
        plans=sum(v["status"]=="ok"for v in rows),targeted=sum(v["correct"]and v["status"]=="ok"for v in rows),
        correctHold=sum(v["correct"]and v["status"]=="hold"for v in rows),
        invalid=sum(v["status"]=="invalid"for v in rows),
        retries=sum(len(v["answers"])-1 for v in rows),calls=sum(len(v["steps"])for v in rows),
        model=metric(lambda v:v["actual"]),dialogue=split("dialogue"),transport=split("transport"),
        ms=round(median(sum(x["ms"]for x in v["steps"])for v in rows),3),
        peakWorkingSet=max(x["peakWorkingSet"]for v in rows for x in v["steps"]))
def review():
    rows=[];count=Counts();data=collect()
    gold=get("market")
    assert len(data)==len(TASKS)*len(ARMS)*len(MODELS)*2==96
    assert len(set((r["index"],r["model"],r["seed"],r["arm"])for r in data))==96
    for r in data:
        i,arm,model,seed,c=[r[k]for k in ("index","arm","model","seed","choice")]
        _,old,new,at,expected,action=TASKS[i]
        _,view,first,open_time=request("items")
        assert view==gold["query"]
        by_id={row["site"]:label(row)for row in view["rows"]}
        selected=by_id.get(c)
        trace=[];answers=[];seen=None;actual=0;waiting=0
        for attempt in r["attempts"]:
            assert seen is None or parse(arm,seen)is None
            req=job(i,arm,model,seed,seen);reply=attempt["reply"];seen=reply["answer"]
            answers.append(seen);trace.extend([req,seen]);actual+=reply["input"]+reply["output"];waiting+=reply["ms"]
        packet=[*first,*trace];steps=[open_time]
        status="invalid" if c is None else "hold";signature=None;at_result=None
        if c:
            tail=["--session",view["session"],"--set",c,old,new]
            if at is not None:tail.extend(["--at",at])
            status,plan,log,stats=request("preview-items",*tail)
            steps.append(stats);packet.extend(log)
            values=VALUES[selected]
            check=("E_INDEX" if at and at>len(values)else"E_PRIOR" if at and values[at-1]!=old else"ok" if at else
                   "E_MISSING"if old not in values else"E_MULTIPLE"if values.count(old)>1 else"ok")
            assert status==check
            if plan:
                change,=plan["changes"]
                at_result=change["position"]
                assert label(change)==selected and at_result==(at or values.index(old)+1)
                assert change["old"]==str(old) and change["new"]==str(new)
                signature=plan["ticket"]
        hit=selected==expected and status==action
        rows.append(dict(index=i,arm=arm,model=model,seed=seed,answers=answers,selected=selected,
            expected=expected,choice=c,position=at_result,status=status,ticket=signature,correct=hit,
            unwanted=not hit and status=="ok",actual=actual,modelTime=dict(ms=round(waiting,3)),
            steps=steps,dialogue=count(wire(trace)),transport=count(wire(packet)),sha256=key(wire(packet))))
    assert {p.name:digest(p)for p in DEMO.iterdir()}==gold["files"]
    results={a:{m:summary([r for r in rows if r["arm"]==a and (m=="both"or r["model"]==m)])
             for m in [*MODELS,"both"]}for a in ARMS}
    return dict(binary=digest(EXE),rows=rows,summary=results,modelCalls=sum(len(v["answers"])for v in rows),published=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=review()
    if "--record"in sys.argv:save("selection",r)
    assert stable(r)==stable(get("selection"))
    for a,group in r["summary"].items():
        for m,v in group.items():
            print(a,m,*[v[k]for k in ("tasks","correct","targeted","plans","wrongPlans","retries","invalid")],
                  v["model"]["perCorrect"],v["transport"]["o200k_base"]["perCorrect"])
