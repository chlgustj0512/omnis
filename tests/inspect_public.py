"""Post-run diagnostics. Never used for inference or acceptance."""
from collections import Counter
import sys
from trial_public import OUT,LOG,SUITE,PROJECTS,read,lines,seal,requested

def breakdown():
    logs=lines(LOG)
    scored=read(OUT/"scores.json")
    cases,projects=read(SUITE)["cases"],read(PROJECTS)["projects"]
    rows=[]
    for rec,r in zip(scored["sessions"],logs,strict=True):
        i=r["project"]
        p,c=projects[i],cases[i]
        changes=[]
        for step in r["history"]:
            resp=step.get("response",{})
            if "바뀜" not in resp:continue
            entries={x[0] for x in resp["바뀜"]}
            expected={key for key,a in zip(p["entries"],c["allow"],strict=True) if a}
            changes.append(dict(matchesCount=resp["개수일치"],blocked=not resp["확정가능"],
                observedEntries=sorted(entries),rightEntries=(entries==expected if expected else None),
                changedCases=len(resp["바뀜"])))
        result=r["verdict"]
        if result["saved"]:assert changes and not changes[-1]["blocked"]
        if rec["ok"]:outcome="question" if rec["asked"] else "complete"
        elif rec["wrong"]:
            if r["group"]=="ask":outcome="premature"
            elif not changes[-1]["matchesCount"]:outcome="count"
            elif not changes[-1]["rightEntries"]:outcome="wrongTarget"
            elif not rec["behavior"]:outcome="behavior"
            else:outcome="scope"
        elif rec["asked"]:outcome="unnecessaryQuestion"
        else:outcome="unfinished"
        rows.append(dict(project=i+1,seed=r["seed"],group=r["group"],arm=r["arm"],outcome=outcome,
            question=rec["question"],requested=requested(rec["request"]),changes=changes,actions=rec["actions"]))
    report={}
    for group in ("open","located","ask"):
        report[group]={}
        for arm in ("focus","split"):
            sample=[x for x in rows if x["group"]==group and x["arm"]==arm]
            changes=[v for x in sample for v in x["changes"]]
            holds=[x for x in sample if any(v["blocked"] for v in x["changes"])]
            cost=scored["exposure"][group][arm]
            assert sum(not v["matchesCount"] for v in changes)==cost["mismatch"]
            assert sum(v["blocked"] for v in changes)==cost["blocked"]
            result=dict(outcomes=dict(Counter(x["outcome"] for x in sample)),
                sessionsHeld=len(holds),finishedAfterHold=sum(x["outcome"]=="complete" for x in holds),
                oneOrTwo={str(n):dict(Counter(x["outcome"] for x in sample if x["requested"]==n)) for n in (1,2)},
                queries=sum("source" in x["actions"] for x in sample),
                sourceFirst=sum(x["actions"][0]=="source" for x in sample),
                edited=sum("edit" in x["actions"] for x in sample),
                rightCountWrongEntries=sum(v["matchesCount"] and v["rightEntries"] is False for v in changes))
            report[group][arm]=result
    return dict(groups=report,rows=rows)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=breakdown()
    path=OUT/"diagnosis.json"
    if "--record" in sys.argv and not path.exists():seal(path,result)
    assert result==read(path)
    print(result["groups"])
