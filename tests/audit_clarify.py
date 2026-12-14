"""Compatibility for an auxiliary counter. No change to raw rows, cost, or grades."""
from trial_clarify import guard,sys,patch,json,get,save,Counter
import clarify_costs as frozen

def diagnostics(rows):
    # menu_costs assumed a single literal error when a name was absent. A
    # previously checked proposal can now stop even before that lookup.
    counts=Counter()
    for r in rows:
        offered=set()
        unknown=False
        for i,t in enumerate(r["turns"]):
            a=t["action"]or{}
            out=t["result"]
            if t["event"]=="목록확인":offered={v["target"]for v in out}
            if t["event"]=="목록미확인":offered=set()
            if a.get("tool")!="edit"or not offered or a["target"]in offered:continue
            if r["arm"]=="direct":
                assert out=={"error":"list에서 target을 확인해"}
            elif out.get("status")=="ask":
                assert r["arm"]=="check"and i==len(r["turns"])-1 and not r["check"]["saved"]
                assert out["origin"]=="omnis"and out["question"]==guard.QUESTIONS[out["field"]]
            else:
                assert r["arm"]=="check"and out==dict(error=guard.RETRIES["target"],origin="omnis",field="target")
            counts["unknownTargetCommands"]+=1
            unknown=True
        if unknown:
            counts["unknownTargetCases"]+=1
            if r["check"]["complete"]:counts["completedAfterUnknownTarget"]+=1
        if r["status"]=="ask"and r["turns"][-1]["result"].get("origin")!="omnis":
            if set(json.loads(r["turns"][-1]["reply"]["answer"]))!={"tool"}:
                counts["deferredWithIgnoredFields"]+=1
    return {k:counts[k]for k in ("unknownTargetCommands","unknownTargetCases",
        "completedAfterUnknownTarget","deferredWithIgnoredFields")}

def recompute():
    with patch.object(frozen.costs,"diagnostics",diagnostics):
        return frozen.recompute()

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=recompute()
    if "--record"in sys.argv:save("costs",r)
    assert r==get("costs")
    print("PASS",r["episodes"],r["modelCalls"],r["totals"])
