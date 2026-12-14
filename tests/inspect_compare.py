"""Pair the original sessions. No new inference, no retrospective changes to completion."""
import json,sys
from collections import defaultdict,Counter
from fractions import Fraction
import trial_compare as t
from trial_compare import read,lines,OUT,seal

def breakdown():
    projects=read(t.PROJECTS)["projects"]
    scores=read(OUT/"scores.json")
    calls=lines(t.RESPONSES)
    k=0
    paired=defaultdict(dict)
    stats=defaultdict(lambda:defaultdict(Counter))
    details=[]
    for session,row in zip(lines(t.LOG),scores["sessions"],strict=True):
        project=projects[session["project"]]
        history=session["history"]
        arm,g,seed=row["arm"],row["group"],row["seed"]
        v=session["verdict"]
        group=stats[g][arm]
        requests=[c["reply"]["requestHash"] for c in calls[k:k+len(history)]]
        k+=len(history)
        paired[row["case"],seed][arm]=(requests,row,history)
        group.update(sessions=1,complete=int(v["complete"]),saved=int(v["saved"]),wrong=int(row["wrong"]),
            asked=int(v["asked"]),compares=row["compares"],inspections=row["actions"].count("inspect"),
            retries=row["stats"]["retries"],previews=row["proposals"],responseAfterEvidence=int(row["delivered"]>0))
        if row["ok"] and g!="ask":group.update([row["kind"]+"Success"])
        if row["proposals"] and not v["saved"]:group.update(["previewOnly"])
        if v["saved"]:
            affected=[name for i,name in enumerate(project["entries"],1) if v["original"][i]!=v["observed"][i]]
            verdict="correct" if v["complete"] else ("neededQuestion" if g=="ask" else "sameOutputWrongScope"
                    if v["behavior"] else "both" if len(affected)>1 else "other")
        else:
            affected=[]
            verdict="question" if v["asked"] else "limit"
        seen=False;both=False;retry=False
        for step in history:
            op=step["action"].get("tool")
            if op=="edit":
                retry|=seen
                seen=both=False
            response=step.get("response",{})
            if "바뀜" in response:
                seen=True
                both=len(response["바뀜"])>1
        if v["saved"]:
            if seen:group.update(confirmedAfterEvidence=1,wrongAfterEvidence=int(row["wrong"]))
            if seen and both:
                group.update(confirmedBothAfterEvidence=1)
                assert affected==project["entries"]
            if verdict=="sameOutputWrongScope":group.update(sameOutputWrongScope=1)
        if retry:group.update(["retriedAfterEvidence"])
        details.append(dict(case=row["case"],arm=arm,seed=seed,group=g,verdict=verdict,affected=affected,
            lastPreviewSeen=seen,retriedThenCorrect=bool(retry and v["complete"]),question=row["question"]))
    assert k==len(calls)
    pairs=[]
    for (case,seed),d in sorted(paired.items()):
        (r1,a,h1),(r2,b,h2)=d["focus"],d["split"]
        assert r1[0]==r2[0] and a["request"]==b["request"]
        firstA=next((x["action"] for x in h1 if x["action"].get("tool")=="edit"),None)
        firstB=next((x["action"] for x in h2 if x["action"].get("tool")=="edit"),None)
        pairs.append(dict(case=case,seed=seed,group=a["group"],sameTraffic=r1==r2,
                   sameFirstEdit=firstA==firstB and firstA is not None,
                   sameActions=[x["action"] for x in h1]==[x["action"] for x in h2],
                   outcomes=[a["ok"],b["ok"]],wrong=[a["wrong"],b["wrong"]]))
    delta={}
    for g,group in scores["groups"].items():
        left,right=[group["arms"][arm] for arm in ("focus","split")]
        costs={}
        for key in left["totals"]:
            def unit(data):return Fraction(str(data["totals"][key]))/data["done"]
            costs[key]=str(unit(right)-unit(left)) if left["done"] and right["done"] else None
        delta[g]=dict(done=right["done"]-left["done"],wrong=right["wrong"]-left["wrong"],perSuccess=costs)
    return dict(groups={g:{a:dict(n) for a,n in d.items()} for g,d in stats.items()},matched=pairs,events=details,delta=delta)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=breakdown()
    dest=OUT/"diagnosis.json"
    if "--record" in sys.argv and not dest.exists():seal(dest,doc)
    assert doc==read(dest)
    print(doc["groups"]["open"])
