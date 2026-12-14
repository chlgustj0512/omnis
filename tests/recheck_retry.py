"""Replay frozen trial 150 locally. Requires the private run directory.
Use this entry point for replay. The original frozen runner compares tuples
with lists on its own --replay path. Only normalize the same pairs as post_aim.
"""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import compare_retry as x
from compare_retry import BASE, CASES, RESULT, ROOT, read, digest, seal, prior, judge

PUBLIC = ROOT/"docs/implementation/RETRY-150.json"


def verify(execute):
    def replay(*args,**kwargs):
        r=execute(*args,**kwargs)
        for audit in r["audits"]:
            pairs=audit["expected"]
            assert all(type(p) is tuple and len(p)==2 and type(p[0]) is int and type(p[1]) is str for p in pairs)
            assert pairs==sorted((i,g["value"]) for g in audit["goals"] for i in g["cases"])
            audit["expected"]=[list(p) for p in pairs]
        return r
    return replay


def retry_without_binding(i,history,suite):
    # Diagnose one rejected action in isolation. No model calls, no promotion.
    p,c=suite["projects"][i],suite["cases"][i]
    with TemporaryDirectory(dir=BASE) as tmp:
        e=x.make(x.EXE,judge.LIB,judge.WITNESS,BASE/str(i)/"app.ons",p["revision"],
                 BASE/str(i)/"public.examples",p["files"]["public.examples"],Path(tmp),by=False)
        for step in history:
            cmd=step["action"]
            try: out=e.act(cmd)
            except judge.Reject as err: out={"error":str(err)}
            if step.get("response",{}).get("error")!="E_GOAL_MISMATCH":
                assert step["response"]==out
                continue
            assert cmd["tool"]=="edit" and len(out["후보"])==1
            e.act(dict(tool="apply",candidate=out["후보"][0]["candidate"]))
            verdict=judge.grade(e.engine,e.destination,p,c)
            e.engine.current()
            return {k:verdict[k] for k in ("behavior","scope","complete")}
    raise AssertionError("missing blocked edit")


def audit():
    assert json.loads(json.dumps(x.protocol()))==read(x.LOCK)
    report=read(RESULT)
    suite=read(CASES)
    seen=set()
    with prior.environment(),patch.object(prior.h,"make_editor",x.make):
        with patch.object(judge,"execute",verify(judge.execute)):
            x.run(False)
        for row in report["rows"]:
            i=row["case"]
            prefix=f"{list(x.MODELS).index(row['model'])}-{i}-{row['arm']}"
            trial=read(BASE/(prefix+".json"))
            stats=row["stats"]
            meters=[]
            for turn in range(stats["modelCalls"]):
                where=BASE/"usage"/(prefix+"-"+str(turn))
                assert where not in seen
                seen.add(where)
                meter=read(where/"meter.json")
                assert meter["sent"] and read(where/"planned.json")==read(where/"dispatch.json")
                assert all(meter[k]==read(where/"raw.json")[k] for k in ("input","output"))
                meters.append([meter["input"],meter["output"]])
            row["tokens"]=meters
            row["commands"]=dict(Counter(trial["commands"]))
            row["tools"]=[s["action"]["tool"] for s in trial["history"]]
            if row["goalBlocks"]:
                assert row["goalBlocks"]==1
                row["rejectedEdit"]=retry_without_binding(i,trial["history"],suite)
            if row["group"]!="ask": row.pop("question")
    assert seen==set((BASE/"usage").iterdir())
    report.update(trial=digest(RESULT),source=digest(Path(x.__file__)),replayModelCalls=0)
    if not PUBLIC.exists():
        PUBLIC.write_bytes((json.dumps(report,indent=2,ensure_ascii=False)+"\n").encode())
    assert read(PUBLIC)==report
    print("Original meters:",len(seen),"Replayed sessions:",len(report["rows"]))


if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    audit()
