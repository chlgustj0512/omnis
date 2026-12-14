"""Separate post-run verification. Nothing written here is used by live model calls."""
from collections import Counter
from hashlib import sha256
from unittest.mock import patch
from copy import deepcopy
import json,sys
import trial_side as t
from trial_side import OUT,ROOT,read,seal,digest,lines
import inspect_public,gates_public
from native_side import independent,EXE,cli,MODULE
from test_side import project

def store(name,doc,record):
    file=OUT/(name+".json")
    if record and not file.exists():seal(file,doc)
    assert read(file)==doc,name

def content(case,verdict):
    item={k:case[k] for k in ("missing","choice","accept")}
    item.update(request=case["steps"][0]["request"],question=verdict["question"])
    return sha256(json.dumps(item,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),item

def blind():
    cases=read(t.SUITE)["cases"]
    records=lines(t.LOG)
    assert len(records)==56 and sum(r["group"]=="ask" for r in records)==16
    unknown={}
    for r in records:
        v=r["verdict"]
        if r["group"]=="ask" and v["asked"]:
            assert not v["saved"]
            key,item=content(cases[r["project"]],v)
            assert unknown.setdefault(key,item)==item
    return dict(sorted(unknown.items()))

def assessed():
    queue=read(OUT/"blind.json")
    assert queue==blind()
    labels=read(OUT/"assessment.json")
    assert set(labels)==set(queue)
    for mark in labels.values():
        assert type(mark["addressesChoice"])==bool and mark["reason"].strip()
    cases=read(t.SUITE)["cases"]
    details=[]
    for r in lines(t.LOG):
        if r["group"]!="ask":continue
        v=r["verdict"]
        row=dict(case=r["project"]+1,seed=r["seed"],arm=r["arm"])
        if v["asked"]:
            key,_=content(cases[r["project"]],v)
            row.update(key=key,**labels[key])
        row["result"]=("targeted" if row.get("addressesChoice") else "otherQuestion" if v["asked"]
                       else "premature" if v["saved"] else "limit")
        details.append(row)
    totals={arm:{k:sum(r["arm"]==arm and r["result"]==k for r in details)
                 for k in ("targeted","otherQuestion","premature","limit")} for arm in t.ARMS}
    for arm,d in totals.items():
        summary=read(OUT/"scores.json")["groups"]["ask"]["arms"][arm]
        assert d["targeted"]+d["otherQuestion"]==summary["questions"]==summary["done"]
        assert d["premature"]==summary["wrong"] and sum(d.values())==summary["count"]
    return dict(byArm=totals,details=details,unique=len(labels),modelCallsAdded=0)

def flatten(view):
    # The older gates only need a retained sequence of changed inputs.
    out={k:v for k,v in view.items() if k not in ("열","기능별")}
    kept=[];changed=[]
    for g in view["기능별"]:
        for args,a,b,flag in g["결과"]:
            if flag=="변경":changed.append([g["기능"],args,a,b])
            else:kept.append([g["기능"],args])
    return dict(out,바뀜=changed,유지=kept)

def audits():
    records=lines(t.LOG)
    for r in records:
        for item in r["history"]:
            if "기능별" in item.get("response",{}):
                assert r["arm"]=="split"
                item["response"]=flatten(item["response"])
    def fetch(p):
        assert p==t.LOG
        return records
    with patch.multiple(gates_public,LOG=t.LOG,OUT=OUT,lines=fetch):gates=gates_public.check()
    with patch.multiple(inspect_public,LOG=t.LOG,SUITE=t.SUITE,PROJECTS=t.PROJECTS,OUT=OUT,lines=fetch):
        breakdown=inspect_public.breakdown()
    return gates,breakdown

def replay():
    """Check every preview in the original dialogue with an independent second executable."""
    checked=[]
    import judge_public
    from omnis_values import Session
    runs=lines(t.LOG)
    projects=read(t.PROJECTS)["projects"]
    cases=read(t.SUITE)["cases"]
    indicators=[(index,turn) for index,r in enumerate(runs) for turn,step in enumerate(r["history"],1)
                if "확정가능" in step.get("response",{})]
    original=t.adapter.SideReview.act
    def act(self,action):
        view=original(self,action)
        if action["tool"]=="edit" and "error" not in view:
            candidate,rev,proof,receipt,args=self.pending
            engine=self.engine
            cmd=["group-examples",engine.path,engine.revision,candidate,rev,engine.examples,engine.sha,
                 "--changed-entries",self.required]
            import subprocess
            run=subprocess.run([EXE,*map(str,cmd)],capture_output=True,timeout=60)
            assert run.returncode in (0,3) and not run.stderr
            r=json.loads(run.stdout)
            assert r["groups"]==independent(r) and r["groupingSha256"]==digest(MODULE)
            assert r["afterRevision"]==rev and digest(candidate)==proof
            assert r["examplesSha256"]==engine.sha and r["packageId"]==engine.package
            assert r["imageSha256"]==engine.first["imageSha256"] and r["revision"]==engine.revision
            assert r["scopePassed"]==view["개수일치"]==(run.returncode==0)
            assert view["바뀐기능수"]==r["changedEntries"] and view["바뀐예시수"]==r["changedCases"]
            expected=[]
            for group in r["groups"]:
                members=[]
                for index in group["cases"]:
                    row=r["results"][index-1]
                    members.append([row["args"],row["before"],row["after"],"변경" if row["changed"] else "유지"])
                expected.append({"기능":group["entry"],"결과":members})
            if self.grouped:
                assert view["기능별"]==expected
            else:
                assert view["바뀜"]==[[x["entry"],x["args"],x["before"],x["after"]] for x in r["results"] if x["changed"]]
                assert view["유지"]==[[x["entry"],x["args"]] for x in r["results"] if not x["changed"]]
            # Separately grade the real candidate copy, including never applied ones.
            # This run uses its own session after inference. No scores or hidden
            # inputs ever go back to the editor, not even in the transcript replay.
            idx,turn=indicators[len(checked)]
            log=runs[idx]; k=log["project"]
            assert engine.path.parent.name==str(k) and self.grouped==(log["arm"]=="split")
            assert log["history"][turn-1]["response"]==view
            independent_session=Session(EXE,engine.path)
            verdict=judge_public.grade(independent_session,candidate,projects[k],cases[k])
            independent_session.current()
            assert digest(candidate)==proof
            applied=log["verdict"]["saved"] and not any(x["action"].get("tool")=="edit" for x in log["history"][turn:])
            if applied:assert verdict==log["verdict"] and rev==log["history"][-1]["revision"]
            checked.append(dict(grouped=self.grouped,proof=proof,rows=len(r["results"]),session=idx+1,turn=turn,
                           delivered=turn<len(log["history"]),applied=applied,
                           scope=verdict["scope"],behavior=verdict["behavior"],candidateCorrect=verdict["complete"],
                           revision=rev,report=sha256(run.stdout).hexdigest()))
        return view
    with patch.object(t.adapter.SideReview,"act",act):t.play(False)
    assert len(checked)==sum(s["proposals"] for s in read(OUT/"scores.json")["sessions"])
    assert sum(row["applied"] for row in checked)==sum(r["verdict"]["saved"] for r in runs)
    return dict(log=digest(t.LOG),cases=digest(t.SUITE),responses=digest(t.RESPONSES),
                sessions=len(lines(t.LOG)),originalTime=True,modelCalls=0,trialHost=digest(t.EXE),
                releaseHost=digest(EXE),previews=checked,rows=sum(r["rows"] for r in checked))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    if "--blind" in sys.argv:
        data=blind()
        store("blind",data,record)
        print("questions",len(data))
    elif "--replay" in sys.argv:
        proof=replay()
        store("replay",proof,record)
        print("replayed",len(proof["previews"]),proof["rows"])
    else:
        detail=assessed()
        store("holds",detail,record)
        g,b=audits()
        store("false-positives",g,record)
        store("diagnosis",b,record)
        print("PASS",detail["byArm"],len(b["rows"]))
