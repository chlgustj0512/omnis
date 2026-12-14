"""Reuse archived instruments without changing an earlier trial's paths on disk."""
from contextlib import contextmanager
from unittest.mock import patch
import sys
import trial_spaced as t
import replay_approval as replay
import trace_approval as trace
import direction_approval as direction
import cost_approval as cost

@contextmanager
def fixtures():
    files={k:getattr(t,k) for k in ("OUT","SUITE","LOG")}
    with patch.multiple(cost,**files,LOCK=t.LOCK,CSV=t.OUT/cost.CSV.name,
                        PACKAGE=t.OUT/cost.PACKAGE.name,IMAGE=t.OUT/cost.IMAGE.name), \
         patch.multiple(direction,**files),patch.multiple(trace,**files,PROJECTS=t.PROJECTS), \
         patch.object(replay,"t",t):
        yield

def timeline():
    with fixtures():
        result=trace.build()
    rows={(r["project"]+1,r["seed"],r["arm"]):r for r in t.lines(t.LOG)}
    survey=t.read(t.OUT/"exposure.json")
    changes={(r["case"],r["seed"]):r for r in survey["pairs"]}
    assert len(changes)==survey["firstInputsIdentical"]==64
    projects=t.read(t.PROJECTS)["projects"]
    cases=t.read(t.SUITE)["cases"]
    for task in result["tasks"]:
        i=task["case"]
        p=projects[(i-1)%16]
        c=cases[i-1]
        goal=c["side"]
        task["intended"]=p["roles"][goal] if goal is not None else None
        task["allowed"]=[p["names"][goal]+"::"+p["branches"][goal][j][0] for j in c["allow"]]
        for pair in task["pairs"]:
            seed=pair["seed"]
            exposure=changes[i,seed]
            pair["mode"]={True:"changed",False:"unchanged",None:"noPair"}[exposure["listChanged"]]
            for run in pair["rows"]:
                attempt=rows[i,seed,run["arm"]]
                assert run["first"] and not run["asked"] and attempt["initialQuestion"] is None
                first=attempt["turns"][0]
                run["evidence"]=None
                if first["action"]!={"tool":"list"}: continue
                out=first["result"]
                if "편집후보" in out:
                    quotes=out["요청근거"]
                    assert all(s in task["request"] for s in quotes)
                    found={v["함수"] for v in out["편집후보"]}
                    run["evidence"]=dict(change=out["변경"],keep=out["보호"],phrases=quotes,
                        exact=(found==set(task["allowed"])) if goal is not None else None)
    # Net change for a list difference is descriptive. It is not a causal effect.
    result["groups"]={}
    for name in t.GROUPS:
        pairs=[p for x in result["tasks"] if x["group"]==name for p in x["pairs"]]
        summary=result["groups"][name]={}
        for mode in ["changed","unchanged","noPair"]:
            part=[p for p in pairs if p["mode"]==mode]
            def by_arm(predicate):
                return [sum(bool(predicate(p["rows"][a])) for p in part) for a in (0,1)]
            wins=by_arm(lambda r:r["ok"])
            summary[mode]=dict(n=len(part),done=wins,delta=wins[1]-wins[0],
                offered=by_arm(lambda r:r["evidence"]),
                exact=by_arm(lambda r:r["evidence"] and r["evidence"]["exact"]),
                wrong=by_arm(lambda r:r["observed"] and not r["ok"]),
                both=sum(all(r["ok"] for r in p["rows"]) for p in part),
                disagreements=sum(p["rows"][0]["ok"]!=p["rows"][1]["ok"] for p in part))
        assert sum(v["n"] for v in summary.values())==t.GROUPS[name]*len(t.SEEDS)
    return result

def record(name,data):
    path=t.OUT/(name+".json")
    if not path.exists(): t.seal(path,data)
    assert data==t.read(path)
    print("PASS",name,t.digest(path),flush=True)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    with fixtures():
        if sys.argv[1:]==["--replay"]:
            record("replay",replay.record())
        elif sys.argv[1:]==["--record"]:
            record("trace",timeline())
            record("direction",direction.describe())
            record("native",cost.check(record=True))
        else: raise ValueError(sys.argv)
