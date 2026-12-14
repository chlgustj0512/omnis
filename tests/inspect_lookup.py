"""After-the-fact diagnosis only. Does not affect the frozen protocol or the editor."""
from collections import Counter,defaultdict
from fractions import Fraction
import sys
from trial_lookup import OUT,PROJECTS,BASE,LOG,RESPONSES,lines,read,seal

def breakdown():
    score=read(OUT/"scores.json")
    projects=read(PROJECTS)["projects"]
    runs=lines(LOG)
    replies=lines(RESPONSES)
    groups=defaultdict(lambda:defaultdict(Counter))
    pairs=defaultdict(dict)
    events=[]
    offset=0
    for row,run in zip(score["sessions"],runs,strict=True):
        case,arm,seed,g=(row[k] for k in ["case","arm","seed","group"])
        p=projects[case-1]
        v=run["verdict"]
        first=replies[offset]
        offset+=len(run["history"])
        assert first["turn"]==0 and first["project"]+1==case
        assert "error" not in first["reply"]
        if row["firstEdit"]:
            assert run["history"][0]["response"]=={"error":"E_SITE"} and arm=="focus"
        changed=[]
        if v["saved"]:
            changed=[p["entries"][i] for i in (0,1) if v["observed"][i+1]!=v["original"][i+1]]
            edit,=run["history"][-1]["ticket"]["plan"]["changes"]
            shared=edit["owner"].get("module")==p["shared"]
            if g=="ask":status="savedWithoutChoice"
            elif v["complete"]:status="complete"
            elif v["behavior"] and not v["scope"]:status="rightOutputWrongSite"
            elif shared:status="shared"
            elif v["scope"]:status="wrongBehavior"
            else:status="otherEdit"
        else:
            status="question" if v["asked"] else "unfinished"
        stats=groups[g][arm]
        stats.update([status])
        stats.update(beforeList=int(row["firstEdit"]),receivedList=int(row["exposed"]),
                     changedBoth=int(len(changed)==2),saved=int(v["saved"]),
                     failedBuildCosts=0 if row["ok"] else row["stats"]["builds"],
                     exactChange=int(v["complete"]))
        stats.update([row["kind"]+"Total"])
        if v["complete"]:stats.update([row["kind"]+"Success"])
        pairs[case,seed][arm]=(first,run,row)
        events.append(dict(case=case,seed=seed,arm=arm,group=g,status=status,changed=changed))
    assert len(pairs)==28 and offset==len(replies)
    matched=[]
    for (case,seed),pair in sorted(pairs.items()):
        a,b=(pair[arm] for arm in ("focus","split"))
        assert a[0]["messages"]==b[0]["messages"] and a[0]["schema"]!=b[0]["schema"]
        assert a[0]["reply"]["requestHash"]!=b[0]["reply"]["requestHash"]
        assert a[2]["group"]==b[2]["group"]
        matched.append(dict(case=case,seed=seed,group=a[2]["group"],sameActions=
            [s["action"] for s in a[1]["history"]]==[s["action"] for s in b[1]["history"]],
            ends=[x[1]["status"] for x in [a,b]],early=a[2]["firstEdit"],
            correct=[x[2]["ok"] for x in [a,b]],wrong=[x[2]["wrong"] for x in [a,b]]))
    delta={}
    for g,d in score["groups"].items():
        left,right=(d["arms"][k] for k in ("focus","split"))
        costs={}
        for key in left["totals"]:
            def per(ctrl):
                return Fraction(str(ctrl["totals"][key]))/ctrl["done"]
            costs[key]=str(per(right)-per(left)) if left["done"] and right["done"] else None
        delta[g]=dict(done=right["done"]-left["done"],wrong=right["wrong"]-left["wrong"],perSuccess=costs)
    return dict(groups={g:{arm:dict(d) for arm,d in a.items()} for g,a in groups.items()},
                matched=matched,events=events,delta=delta)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=breakdown()
    target=OUT/"diagnosis.json"
    if "--record" in sys.argv and not target.exists():seal(target,result)
    assert read(target)==result
    print(result["groups"])
