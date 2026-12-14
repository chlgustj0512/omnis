"""Reconcile original payloads and replay each attempted edit, including discarded candidates."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from unittest.mock import patch
from pathlib import Path
import sys,json
import trial_echo as t
import judge_public,post_side,contrast_side,path_side,count_echo
import native_echo as native
from trial_echo import ROOT,OUT,read,seal,digest,lines
from omnis_values import Session

def reminder(left,right):
    for turn,(a,b) in enumerate(zip(left,right),1):
        if a["reply"]["requestHash"]!=b["reply"]["requestHash"]:
            assert turn>1 and a["schema"]==b["schema"]
            assert a["messages"][:-1]==b["messages"][:-1]
            x,y=[json.loads(r["messages"][-1]["content"]) for r in (a,b)]
            assert list(x)==["원문"] and list(y)==["원문","사용자요청"]
            assert x["원문"]==y["원문"] and y["사용자요청"]==b["messages"][1]["content"]
            return "request",turn
        if a["reply"]["answer"]!=b["reply"]["answer"]:return "reply",turn
    assert len(left)==len(right)
    return "identical",None

def compare():
    with patch.multiple(contrast_side,t=t,OUT=OUT,contrast=reminder):
        report=contrast_side.check()
    scores=read(OUT/"scores.json")
    sessions=scores["sessions"]
    pos={(s["case"],s["seed"],s["arm"]):s for s in sessions}
    for g,record in report["groups"].items():
        pairs=[p for p in report["pairs"] if p["group"]==g]
        record["byFirst"]={}
        record["partition"]={}
        names=["input","output","tools","ms","builds"]
        for k in ("identical","reply","request"):
            subset=[p for p in pairs if p["first"]==k]
            record["byFirst"][k]=dict(Counter(p["wins"] for p in subset))
            parts=record["partition"][k]={}
            for arm in t.ARMS:
                rows=[pos[p["case"],p["seed"],arm] for p in subset]
                if k=="request":assert all(s["sourcesDelivered"] for s in rows)
                def total(field):
                    n=sum(Decimal(str(s["stats"][field])) for s in rows)
                    return float(n) if field=="ms" else int(n)
                parts[arm]=dict(count=len(rows),**{n:total(n)for n in names})
        for arm in t.ARMS:
            totals=scores["groups"][g]["arms"][arm]["totals"]
            for k in names:assert sum(Decimal(str(d[arm][k])) for d in record["partition"].values())==Decimal(str(totals[k]))
    report["actions"]={}
    for g in report["groups"]:
        result=report["actions"][g]={}
        for arm in t.ARMS:
            rows=[s for s in sessions if (s["group"],s["arm"])==(g,arm)]
            actions=Counter(tuple(s["actions"]) for s in rows)
            result[arm]=dict(requested=sum(s["sources"]>0 for s in rows),delivered=sum(s["sourcesDelivered"]>0 for s in rows),
                reads=sum(s["sources"] for s in rows),sent=sum(s["sourcesDelivered"] for s in rows),
                edited=sum("edit" in s["actions"] for s in rows),
                afterSource=dict(Counter(s["actions"][s["actions"].index("source")+1]for s in rows if s["sourcesDelivered"])),
                paths=[dict(actions=list(a),count=n)for a,n in sorted(actions.items())])
    return report

def replay():
    runs=lines(t.LOG)
    projects=read(t.PROJECTS)["projects"]
    cases=read(t.SUITE)["cases"]
    original=t.adapter.RequestReview.act
    calls=[(idx,j)for idx,r in enumerate(runs) for j,s in enumerate(r["history"],1) if "확정가능" in s.get("response",{})]
    checked=[]
    public=[]
    for k,p in enumerate(projects):
        directory=t.BASE/str(k)
        trace=native.checked(directory/"app.ons",directory/"public.examples")
        public.append(dict(case=k+1,report=trace,examples=len(trace["results"])))
    def act(self,action):
        view=original(self,action)
        if action["tool"]=="edit" and "error" not in view:
            i,j=calls[len(checked)]
            r=runs[i];k=r["project"];s=self.engine
            assert s.path.parent.name==str(k) and (self._request is not None)==(r["arm"]=="split")
            assert view==r["history"][j-1]["response"]
            candidate,rev,proof,receipt,args=self.pending
            report=native.checked(candidate,s.examples)
            raw=native.run("group-examples",s.path,s.revision,candidate,rev,s.examples,s.sha)
            pair=json.loads(raw)
            assert pair["afterRevision"]==report["revision"]==rev and digest(candidate)==proof
            assert pair["revision"]==s.revision and pair["examplesSha256"]==s.sha
            assert pair["afterImageSha256"]==report["imageSha256"]
            assert pair["changedEntries"]==view["바뀐기능수"] and pair["changedCases"]==view["바뀐예시수"]
            assert [ [x["entry"],x["args"],x["before"],x["after"]] for x in pair["results"] if x["changed"] ]==view["바뀜"]
            assert [ [x["entry"],x["args"]] for x in pair["results"] if not x["changed"] ]==view["유지"]
            for a,b,c in zip(public[k]["report"]["results"],pair["results"],report["results"],strict=True):
                for key in ("id","entry","args","type"):assert a[key]==b[key]==c[key]
                assert a["beforeState"]==b["beforeState"] and c["beforeState"]==b["afterState"]
            independent=Session(native.EXE,s.path)
            v=judge_public.grade(independent,candidate,projects[k],cases[k])
            independent.current()
            assert digest(candidate)==proof
            applied=r["verdict"]["saved"] and not any(z["action"].get("tool")=="edit" for z in r["history"][j:])
            if applied:assert v==r["verdict"] and rev==r["history"][-1]["revision"]
            checked.append(dict(session=i+1,turn=j,delivered=j<len(r["history"]),applied=applied,
                    candidateCorrect=v["complete"],scope=v["scope"],behavior=v["behavior"],proof=proof,
                    revision=rev,rows=len(report["results"]),comparison=sha256(raw).hexdigest(),report=report))
        return view
    with patch.object(t.adapter.RequestReview,"act",act):t.play(False)
    assert len(checked)==len(calls) and sum(x["applied"] for x in checked)==sum(r["verdict"]["saved"]for r in runs)
    return dict(log=digest(t.LOG),cases=digest(t.SUITE),responses=digest(t.RESPONSES),
        sessions=len(runs),originalTime=True,modelCalls=0,trialHost=digest(t.EXE),releaseHost=digest(native.EXE),
        public=public,previews=checked,rows=sum(x["rows"] for x in checked))

def report(mode,record):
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
            print("replayed",data["sessions"],len(data["previews"]),data["rows"])
        elif mode=="--results":
            keep("holds",post_side.assessed())
            keep("contrast",compare())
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
