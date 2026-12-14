"""Read-only attribution. This does not rerun inference, change any prompt or regrade a sample."""
import sys
from collections import Counter
from trial_separate import OUT,ARMS,SUITE,PROJECTS,LOG,prior,read,lines,digest,seal


def inspect():
    data=read(OUT/"accounting.json")
    cases=read(SUITE)["cases"]
    projects=read(PROJECTS)["projects"]
    records=lines(LOG)
    assert digest(LOG)==data["log"]
    failure={}
    direct=Counter()
    same=Counter()
    for arm in ARMS:
        counts=Counter()
        missing=[]
        for r,x in zip(records,data["sessions"],strict=True):
            if r["arm"]!=arm or r["group"]!="open":
                continue
            i=r["project"]
            q=cases[i]["steps"][0]["request"]
            p=projects[i]
            roles=["앱::"+name for name in p["roles"]]
            choice=prior.focus.resolve(q,roles,[])
            calls=[s["result"] for s in r["turns"] if s["action"]==dict(tool="list")]
            choices=[s for s in calls if "편집후보" in s]
            if not calls:
                cause="noList"
            elif not choices:
                cause="noBinding" if choice is None else "noCandidate"
                missing.append([i+1,r["seed"]])
            elif x["ok"]:
                cause="complete"
            elif x["wrong"]:
                cause="wrongSave"
            elif x["listOnly"]:
                cause="listOnly"
            else:
                cause=r["status"]
            counts[cause]+=1
            if choices:
                assert choice is not None and all(choice[0]==s["변경"] for s in choices)
                direct[arm]+=1
        assert sum(counts.values())==24
        failure[arm]=dict(end=counts,missing=sorted(missing))
    for r in data["paired"]:
        if r["group"]!="open":
            continue
        a,b=r["completed"]
        same["both" if a and b else "neither" if not a and not b else "focus" if a else "split"]+=1
    return dict(open=failure,offered=direct,paired=same,log=digest(LOG))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    dest=OUT/"diagnosis.json"
    result=inspect()
    if "--record" in sys.argv:
        seal(dest,result)
    assert read(dest)==result
    print(result)
