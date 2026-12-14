"""Recompute behavior gates and audit all paired list responses after the trial."""
from collections import Counter
from unittest.mock import patch
from copy import deepcopy
import sys
import trial_diagnostics as t
from trial_diagnostics import OUT,read,lines,seal
import inspect_public,gates_public

def gates():
    with patch.multiple(gates_public,LOG=t.LOG,OUT=OUT):
        return gates_public.check()

def breakdown():
    with patch.multiple(inspect_public,LOG=t.LOG,SUITE=t.SUITE,PROJECTS=t.PROJECTS,OUT=OUT):
        return inspect_public.breakdown()

def paired():
    logs=lines(t.LOG)
    pairs={}
    for r in logs:pairs.setdefault((r["project"],r["seed"]),{})[r["arm"]]=r
    assert len(pairs)==28
    result=[]
    summary={}
    for (project,seed),pair in pairs.items():
        assert len(pair)==2
        def first(r):
            all_views=[s["response"] for s in r["history"] if "값목록" in s.get("response",{})]
            assert all(x==all_views[0] for x in all_views)
            return deepcopy(all_views[0]) if all_views else None
        a=first(pair["focus"]);b=first(pair["split"])
        labels={}
        if a or b:
            for item in (a or b)["값목록"]:
                labels[item["site"]]=item["역할"]
        if a and b:assert a==b
        group=pair["focus"]["group"]
        def changes(r):
            return [step["action"]["changes"] for step in r["history"] if step["action"].get("tool")=="edit"]
        entry=dict(case=project+1,seed=seed,group=group,pairedLists=bool(a and b),sites=len(labels))
        for arm,r in pair.items():
            trials=changes(r)
            first_change=trials[0] if trials else []
            keys=[item["site"] for item in first_change]
            no_ops=sum(any(v["old"]==v["new"] for v in items) for items in trials)
            entry[arm]=dict(first=keys,role=[labels.get(k) for k in keys],edits=len(trials),noOpProposals=no_ops,
                hasCondition=any("조건식" in labels.get(k,"") for k in keys) if labels else None,
                errors=[x["response"]["error"] for x in r["history"] if "error" in x.get("response",{})])
        result.append(entry)
    for g in ("open","located","ask"):
        sel=[p for p in result if p["group"]==g]
        summary[g]=dict(pairedLists=sum(r["pairedLists"] for r in sel),
            sameFirstNonempty=sum(bool(r["focus"]["first"]) and r["focus"]["first"]==r["split"]["first"] for r in sel))
        for arm in t.ARMS:
            rows=[x[arm] for x in sel]
            summary[g][arm]=dict(proposals=sum(r["edits"] for r in rows),
                withUnchanged=sum(r["noOpProposals"] for r in rows),
                firstCondition=sum(r["hasCondition"] is True for r in rows),
                errors=dict(Counter(err for r in rows for err in r["errors"])))
    return dict(groups=summary,pairs=result)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    for key,fn in [("diagnosis",breakdown),("false-positives",gates),("paired",paired)]:
        doc=fn()
        dest=OUT/(key+".json")
        if "--record" in sys.argv and not dest.exists():seal(dest,doc)
        assert doc==read(dest)
        print("PASS",key)
