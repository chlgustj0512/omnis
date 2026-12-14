"""End-to-end wire and process samples for one reviewed task, with independent controls."""
import json
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter
from test_build_fills import (ROOT,OUT,FILES,TOOL,EXE,STAGE,PRIOR,EXAMPLE,previous,digest,revision,
                              ok,uid,change,POINTS,BONUS,FINAL)
from review_build_members import baseline,wide,fixture,ORDERS
from review_build_types import Counts,compare_builds,sample,wire

def trial(work,pkg,tag,n,style,exe,c):
    work.mkdir()
    stamp=revision(pkg); snapshot=digest(pkg)
    calls=[]
    events=[{"base":stamp,"caller":"주함수","targets":[["결승","field","기록","점수","기본",90],
             ["결승","input","집계","가산","추가",7]],"probe":[[uid("1-2",tag),80],[uid("1-3",tag),3]]}]
    def invoke(*args):
        rc,out,err,stats=sample([exe,*args])
        assert not rc and not err,(args,err)
        reply=out.decode().strip()
        events.append({"args":[exe.name,*[a.name if isinstance(a,Path) else a for a in args]],"reply":reply})
        calls.append(stats)
        return reply
    dest=work/"edit.ons";later=work/"probe.ons"
    t=perf_counter()
    if style=="integrated":
        changes=[*POINTS,"기본","int","90",*FINAL,"--and",*BONUS,"추가","int","7",*FINAL]
        op="members"
    else:
        if style=="python": answers=baseline(pkg,stamp,invoke)
        else:
            report=json.loads(invoke("find-reads",pkg,stamp,*POINTS,*FINAL,"--and",*BONUS,*FINAL))
            assert report["revision"]==stamp
            answers=report["queries"]
        assert [v["from"] for v in answers]==["기본","추가"]
        assert all(x["count"]==1 and x["status"]=="unique" and x["type"]=="integer" for x in answers)
        changes=change(answers[0],90)+change(answers[1],7)
        if changes[0]==changes[5]: changes[5]="="
        op="reads"
    request=[pkg,stamp,dest,*changes]
    new=invoke("edit-"+op,*request)
    assert json.loads(invoke("verify-"+op,*request))=={"revision":new,"count":2,"verified":True}
    edit_ms=round(1000*(perf_counter()-t),3)
    end=len(events)
    invoke("patch",dest,new,later,uid("1-2",tag),"value","80",uid("1-3",tag),"value","3")
    outputs=[]
    for path,x in ((dest,100),(later,80)):
        image=path.with_suffix(".obc")
        invoke("build",path,image);invoke("check",image)
        actual=json.loads(invoke("run",image))
        assert actual==[97 if k==2 else x for k in ORDERS[n]]
        outputs.append([digest(path),digest(image)])
    total=round(1000*(perf_counter()-t),3)
    assert digest(pkg)==snapshot
    events.append({"verified":True,"revision":new})
    return {"events":events,"calls":calls,"ms":total,"editMs":edit_ms,
            "peak":max(x["peakWorkingSet"] for x in calls),"tokens":c(wire(events)),
            "edit":c(wire(events[1:end])),"outputs":outputs}

def summarize(groups):
    return {k:{**{key:round(median(x[key] for x in runs),3) for key in ("ms","editMs","peak")},
               "calls":len(runs[0]["calls"]),"tokens":runs[0]["tokens"],"edit":runs[0]["edit"]}
            for k,runs in groups.items()}

def main():
    c=Counts()
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder);old=previous(work)
        report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"prior":digest(PRIOR),"modelCalls":0,"retries":0,"sizes":{}}
        large=[wide(work,n) for n in (16,128,512)]
        for path in large:
            image=path.with_suffix(".obc")
            stats=json.loads(ok(TOOL,"build",path,image,"--stats"))
            assert stats["fillPlans"]==1 and stats["fillReuses"]==95 and stats["requiredVisits"]==96
            assert int(ok(TOOL,"run",image))==3
        report["builds"]=compare_builds(work,old,EXAMPLE,large)
        for n in ORDERS:
            d=work/str(n);d.mkdir()
            pkg,tag=fixture(d,n)
            modes={"python":old,"previous":old,"separate":TOOL,"integrated":TOOL}
            groups={k:[] for k in modes}
            orders=[]
            for i in range(4):
                order=list(groups)[i:]+list(groups)[:i]
                orders.append(order)
                for k in order:
                    row=trial(d/(k+str(i)),pkg,tag,n,k,modes[k],c)
                    if groups[k]: assert row.pop("events")==groups[k][0]["events"]
                    groups[k].append(row)
            ref=groups["python"][0]
            assert all(r["outputs"]==ref["outputs"] for rows in groups.values() for r in rows)
            assert groups["separate"][0]["events"]==groups["previous"][0]["events"]
            assert groups["integrated"][0]["events"][3:]==ref["events"][4:]
            report["sizes"][n]={"sha256":digest(pkg),"raw":c(pkg.read_text(encoding="utf8")),
                                "orders":orders,"runs":groups,"summary":summarize(groups)}
            print(n,{k:(r["ms"],r["editMs"],r["tokens"]["o200k_base"]) for k,r in summarize(groups).items()},flush=True)
        (OUT/"cost.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
