"""Post-trial checks only. Never fetch another model response or use hidden inputs for editing."""
from collections import Counter
from unittest.mock import patch
import sys,json
import trial_route as t
from delivery_route import corrected
from trial_route import read,lines,OUT,digest,seal
import contrast_side,post_side,path_side,judge_public
from omnis_values import Session

def first_difference(left,right):
    for j,(x,y) in enumerate(zip(left,right),1):
        if x["reply"]["requestHash"]!=y["reply"]["requestHash"]:
            assert j>1 and x["schema"]==y["schema"] and x["messages"][:-1]==y["messages"][:-1]
            baseline,new=[json.loads(r["messages"][-1]["content"]) for r in (x,y)]
            assert new.pop("문장별예시")["행"] and baseline==new and "값목록" in baseline
            return "visits",j
        if x["reply"]["answer"]!=y["reply"]["answer"]:return "reply",j
    assert len(left)==len(right)
    return "identical",None

def contrast():
    with patch.multiple(contrast_side,t=t,OUT=OUT,contrast=first_difference):
        report=contrast_side.check()
    scores=corrected()
    actions={}
    for group,summary in report["groups"].items():
        pairs=[x for x in report["pairs"] if x["group"]==group]
        summary["byFirst"]={kind:dict(Counter(p["wins"] for p in pairs if p["first"]==kind))
                            for kind in ("identical","visits","reply")}
        actions[group]={}
        for arm in t.ARMS:
            rows=[r for r in scores["sessions"] if r["group"]==group and r["arm"]==arm]
            actions[group][arm]=dict(delivered=sum(r["tracesDelivered"]>0 for r in rows),
                    builds=sum(r["traceRuns"] for r in rows),
                    sent=sum(r["tracesDelivered"] for r in rows),edited=sum("edit" in r["actions"] for r in rows),
                    lists=sum("list" in r["actions"] for r in rows))
            summary.setdefault("partition",{})
            for kind in ("identical","visits","reply"):
                subset={(p["case"],p["seed"]) for p in pairs if p["first"]==kind}
                part=[r for r in rows if (r["case"],r["seed"]) in subset]
                if kind=="visits" and arm=="split":assert all(r["tracesDelivered"] for r in part)
                summary["partition"].setdefault(kind,{})[arm]=dict(count=len(part),
                       **{key:sum(r["stats"][key] for r in part) for key in ("input","output","tools","builds")})
            for key in ("input","output","tools","builds"):
                assert sum(x[arm][key] for x in summary["partition"].values())==scores["groups"][group]["arms"][arm]["totals"][key]
    report["actions"]=actions
    return report

def replay():
    # Replay the saved tool invocations. Regrade each proposal, including an abandoned
    # first proposal, on an independent pre-tracing executable.
    runs=lines(t.LOG)
    projects=read(t.PROJECTS)["projects"]
    cases=read(t.SUITE)["cases"]
    original=t.adapter.VisitReview.act
    calls=[(idx,j)for idx,r in enumerate(runs) for j,s in enumerate(r["history"],1) if "확정가능" in s.get("response",{})]
    checked=[]
    def act(self,action):
        view=original(self,action)
        if "확정가능" in view:
            i,j=calls[len(checked)]
            r=runs[i];k=r["project"];s=self.engine
            assert s.path.parent.name==str(k) and self.visits==(r["arm"]=="split")
            assert view==r["history"][j-1]["response"]
            candidate,rev,proof,_,_=self.pending
            independent=Session(t.prior.EXE,s.path)
            verdict=judge_public.grade(independent,candidate,projects[k],cases[k])
            independent.current()
            assert digest(candidate)==proof
            applied=r["verdict"]["saved"] and not any(z["action"].get("tool")=="edit" for z in r["history"][j:])
            if applied:assert verdict==r["verdict"] and rev==r["history"][-1]["revision"]
            checked.append(dict(session=i+1,turn=j,delivered=j<len(r["history"]),applied=applied,
                    candidateCorrect=verdict["complete"],scope=verdict["scope"],behavior=verdict["behavior"],
                    proof=proof,revision=rev,verdict=verdict))
        return view
    with patch.object(t.adapter.VisitReview,"act",act):t.play(False)
    assert len(checked)==len(calls) and sum(x["applied"] for x in checked)==sum(r["verdict"]["saved"] for r in runs)
    return dict(log=digest(t.LOG),cases=digest(t.SUITE),responses=digest(t.RESPONSES),sessions=len(runs),
                originalTime=True,modelCalls=0,trialHost=digest(t.EXE),checkHost=digest(t.prior.EXE),previews=checked)

def report(mode,record=False):
    def keep(name,value):
        post_side.store(name,value,record)
    with patch.multiple(post_side,t=t,OUT=OUT):
        if mode=="--blind":
            questions=post_side.blind()
            keep("blind",questions)
            print("blind",len(questions))
        elif mode=="--replay":
            data=replay()
            keep("replay",data)
            print("replayed",data["sessions"],len(data["previews"]))
        elif mode=="--results":
            keep("holds",post_side.assessed())
            keep("contrast",contrast())
            gates,diagnosis=post_side.audits()
            keep("false-positives",gates)
            keep("diagnosis",diagnosis)
            with patch.multiple(path_side,OUT=OUT,LOG=t.LOG):
                paths=path_side.check()
                keep("paths",paths)
            print("PASS",len(paths["details"]))
        else:raise ValueError(mode)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    report(sys.argv[1],"--record" in sys.argv)
