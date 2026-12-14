"""Post-run outcome partition. Keep the original denominators. No oracle feedback."""
import sys
from collections import Counter
from trial_side import OUT,ROOT,LOG,read,lines,seal,ARMS

def check():
    replay=read(OUT/"replay.json")
    scores=read(OUT/"scores.json")
    details=[]
    labels=("complete","correctUnsigned","wrongSaved","wrongUnsigned","rejected","neverProposed")
    for n,(run,s) in enumerate(zip(lines(LOG),scores["sessions"],strict=True),1):
        if run["group"]=="ask":continue
        views=[p for p in replay["previews"] if p["session"]==n]
        assert len(views)==s["proposals"] and sum(p["delivered"] for p in views)==s["delivered"]
        assert all(p["candidateCorrect"]==(p["scope"] and p["behavior"]) for p in views)
        assert s["ok"]==any(p["applied"] and p["candidateCorrect"] for p in views)
        if s["ok"]:outcome=labels[0]
        elif any(p["candidateCorrect"] for p in views):outcome=labels[1]
        elif run["verdict"]["saved"]:outcome=labels[2]
        elif views:outcome=labels[3]
        elif "edit" in s["actions"]:outcome=labels[4]
        else:outcome=labels[5]
        steps=s["actions"]
        first=views[0] if views else None
        details.append(dict(case=s["case"],seed=s["seed"],group=s["group"],arm=s["arm"],session=n,
            reason=outcome,seen=bool(s["delivered"]),correctPreview=any(p["candidateCorrect"] for p in views),
            correctSeen=any(p["candidateCorrect"] and p["delivered"] for p in views),
            firstWrongSeen=bool(first and not first["candidateCorrect"] and first["delivered"]),
            editAgain=bool(first and first["delivered"] and "edit" in steps[first["turn"]:]),
            revisedFromWrong=bool(first and not first["candidateCorrect"] and any(p["candidateCorrect"] for p in views[1:])),
            saved=run["verdict"]["saved"],success=s["ok"]))
    groups={}
    for g in ("open","located"):
        groups[g]={}
        for arm in ARMS:
            rows=[x for x in details if (x["group"],x["arm"])==(g,arm)]
            byReason={}
            for label in labels:
                part=[x for x in rows if x["reason"]==label]
                def total(name):
                    items=[scores["sessions"][x["session"]-1]["stats"][name] for x in part]
                    return round(sum(items),3)
                byReason[label]=dict(count=len(part),input=total("input"),output=total("output"),tools=total("tools"),ms=total("ms"))
            prior=scores["groups"][g]["arms"][arm]
            assert sum(k["count"] for k in byReason.values())==prior["count"]
            assert byReason["complete"]["count"]==prior["done"]
            for key in ("input","output","tools","ms"):
                assert round(sum(k[key] for k in byReason.values()),3)==prior["totals"][key]
                assert round(sum(v[key] for k,v in byReason.items() if k!="complete"),3)==prior["failed"][key]
            extra={k:sum(int(r[k]) for r in rows) for k in ("seen","correctPreview","correctSeen","firstWrongSeen",
                                                               "editAgain","revisedFromWrong","saved","success")}
            groups[g][arm]=dict(outcomes=byReason,**extra)
    return dict(modelCalls=0,details=details,groups=groups)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check()
    path=OUT/"paths.json"
    if "--record" in sys.argv and not path.exists():seal(path,doc)
    assert doc==read(path)
    print("PASS",len(doc["details"]))
