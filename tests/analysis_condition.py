"""Keep the true denominators visible when a preflight skips the model."""
from collections import Counter
from trial_condition import OUT,ARMS,GROUPS,SEEDS,SUITE,read,seal
import sys


def describe(a):
    sessions={(r["case"],r["seed"],r["arm"]):r for r in a["sessions"]}
    result={}
    for arm in ARMS:
        groups=result[arm]={}
        for g,n in GROUPS.items():
            rows=[x for x in a["sessions"] if x["arm"]==arm and x["group"]==g]
            assert len(rows)==n*len(SEEDS)
            totals=Counter()
            for r in rows:
                totals.update(r["stats"])
                assert not (r["wrong"] and r["ok"])
                assert not r["early"] or not any(r["stats"][k] for k in ("input","output","modelCalls","tools","builds"))
            totals["ms"]=round(totals["ms"],3)
            roll=a["groups"][g][arm]
            assert dict(totals)==roll["totals"]
            done=sum(x["ok"] for x in rows)
            assert roll["done"]==done and roll["rate"]==done/len(rows)
            assert roll["perSuccess"]==({k:round(v/done,4) for k,v in totals.items()} if done else None)
            joint=[r for r in a["joint"] if r["arm"]==arm and r["group"]==g]
            details=Counter()
            flags={"early":[],"wrong":[],"declined":[],"rejected":[],"both":[]}
            for r in rows:
                key=[r["case"],r["seed"]]
                label="early" if r["early"] else "wrong" if r["wrong"] else "declined" if r["asked"] else "done" if r["ok"] else "rejected"
                details[label]+=1
                if label!="done":
                    flags[label].append(key)
            flags["both"]=[[r["case"],r["seed"]] for r in joint if r["both"]]
            groups[g]=dict(status=dict(details),cases=flags,byType={})
            for reason in sorted({r["reason"] for r in rows}):
                group=[r for r in rows if r["reason"]==reason]
                groups[g]["byType"][reason]=dict(done=sum(r["ok"] for r in group),count=len(group))
    # Pairwise disagreements on cases that reached both models are not a guard effect.
    for r in a["paired"]:
        x,y=(sessions[r["case"],r["seed"],arm] for arm in ARMS)
        assert [x["ok"],y["ok"]]==r["completed"]
    result["unblockedDifferences"]=[(dict(case=r["case"],seed=r["seed"],passed=r["completed"]))
        for r in a["paired"] if r["firstDifference"] and not sessions[r["case"],r["seed"],"split"]["early"]]
    return result


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    info=describe(read(OUT/"accounting.json"))
    path=OUT/"analysis.json"
    if "--record" in sys.argv:
        seal(path,info)
    assert read(path)==info
    print(info["unblockedDifferences"])
