"""Apply the existing replay, receipt and independent Omnis cost checks."""
from contextlib import contextmanager
from unittest.mock import patch
import sys
import trial_consent as t
import measure_spaced as previous

@contextmanager
def fixtures():
    with patch.object(previous,"t",t),previous.fixtures(),patch.object(previous.trace,"guard",t.gate.reader):
        yield

def timeline():
    with fixtures():
        history=previous.trace.build()
    projects=t.read(t.PROJECTS)["projects"]
    cases=t.read(t.SUITE)["cases"]
    rows={(r["project"]+1,r["seed"],r["arm"]):r for r in t.lines(t.LOG)}
    assert len(rows)==128
    for task in history["tasks"]:
        i=task["case"]
        c=cases[i-1]
        p=projects[(i-1)%16]
        goal=c["side"]
        task["condition"]=p["condition"]
        task["intended"]=p["roles"][goal] if goal is not None else None
        task["allowed"]=[p["names"][goal]+"::"+p["branches"][goal][j][0] for j in c["allow"]]
        for pair in task["pairs"]:
            for run in pair["rows"]:
                row=rows[i,pair["seed"],run["arm"]]
                run["policy"]=row["policy"]
                run["evidence"]=None
                for turn in row["turns"]:
                    out=turn["result"]
                    if isinstance(out,dict) and "편집후보" in out:
                        run["evidence"]=dict(change=out["변경"],keep=out["보호"],phrases=out["요청근거"])
                        break
                if run["observed"]:
                    samples=row["verdict"]["observed"]["conditional"]
                    assert [x[:2] for x in samples]==[[n,flag] for n in (1,13,10**20+3) for flag in ("false","true")]
                    for n,flag,values in samples:
                        if flag=="false":assert values==[0,0]
                    run["observed"]["samples"]=[[str(n),flag,[str(v) for v in pairValues]] for n,flag,pairValues in samples]
    return history

def verify_costs():
    with fixtures():
        return previous.cost.check(),previous.direction.describe()

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    with fixtures():
        if sys.argv[1:]==["--replay"]:
            previous.record("replay",previous.replay.record())
        elif sys.argv[1:]==["--record"]:
            previous.record("trace",timeline())
            previous.record("direction",previous.direction.describe())
            previous.record("native",previous.cost.check(record=True))
        else:raise ValueError("Expected --record or --replay")
