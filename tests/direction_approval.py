"""Inspect observable attempts, without guessing the model's intention."""
from collections import Counter
from trial_approval import SUITE,LOG,OUT,ARMS,read,lines,seal
import sys


def describe():
    cases=read(SUITE)["cases"]
    detail=[]
    failure={}
    for row in lines(LOG):
        case=cases[row["project"]]
        refs={}
        rejects=[]
        for turn in row["turns"]:
            out=turn["result"]
            if isinstance(out,dict) and "편집후보" in out:
                refs={v["target"]:v for v in out["편집후보"]}
            if turn["event"]!="편집거절":
                continue
            action=turn["action"]
            assert action and action["tool"]=="edit"
            loc=refs.get(action["target"])
            at=action["at"]
            observed=(loc["values"][at-1] if loc and type(at)==int and 0<at<=len(loc["values"]) else None)
            reverse=observed is not None and int(observed)==action["new"] and action["old"]==case["new"] and action["old"]!=action["new"]
            rejects.append(dict(observed=observed,submitted=[action["old"],action["new"]],
                                requested=case["new"],reverse=reverse,error=out.get("error","")))
        assert len(rejects)==row["stats"]["denied"]
        v=row["verdict"]
        success=v["asked"] if case["group"]=="ask" else v["complete"]
        if success: label="ok"
        elif v["saved"]: label="wrongWrite"
        elif row["initialQuestion"]: label="preflight"
        elif v["asked"]: label="question"
        elif rejects: label="rejected"
        else: label="unfinished"
        detail.append(dict(case=row["project"]+1,seed=row["seed"],group=case["group"],arm=row["arm"],
                           terminal=label,denied=rejects,retries=row["stats"]["retries"],ms=row["stats"]["ms"]))
    account=read(OUT/"accounting.json")
    for g in ("open","located","ask"):
        byArm=failure[g]={}
        for arm in ARMS:
            batch=[r for r in detail if (r["group"],r["arm"])==(g,arm)]
            counts=Counter(r["terminal"] for r in batch)
            reference=account["groups"][g][arm]
            assert counts["ok"]==reference["done"] and counts["wrongWrite"]==reference["wrong"]
            assert sum(counts.values())==reference["count"]
            totals=reference["totals"]
            assert sum(r["retries"] for r in batch)==totals["retries"]
            denied=[x for r in batch for x in r["denied"]]
            assert len(denied)==totals["denied"]
            affected=[r for r in batch if any(v["reverse"] for v in r["denied"])]
            lost=[r for r in affected if r["terminal"]!="ok"]
            byArm[arm]=dict(outcomes=dict(counts),denials=len(denied),reversed=sum(x["reverse"] for x in denied),
                            affected=len(affected),failed=len(lost),failedMs=round(sum(r["ms"] for r in lost),3),
                            cases=sorted({r["case"] for r in affected}),retries=totals["retries"])
    return dict(summary=failure,rows=detail)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    path=OUT/"direction.json"
    data=describe()
    if "--record" in sys.argv: seal(path,data)
    assert read(path)==data
    print(data["summary"])
