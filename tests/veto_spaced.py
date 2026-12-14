"""After-the-fact audit of two *existing* approval probes, never a live score.

The absence of a match is not authorization. No requests, model responses,
timings, task assignments, or verdicts are rewritten.
"""
from pathlib import Path
import sys
import trial_spaced as t
import development_approval as dev

def compare():
    account=t.read(t.OUT/"accounting.json")
    assert len(account["sessions"])==128
    assert t.digest(t.LOG)==account["log"] and t.digest(t.SUITE)==t.read(t.BASE/"started.json")["suite"]
    cases=t.read(t.SUITE)["cases"]
    proof=t.read(t.PROOF)["files"]
    for path in [dev.PROBE,t.last.kit.SOURCE]:
        assert t.digest(path)==proof[path.relative_to(t.ROOT).as_posix()]
    original=t.last.guard.question
    extended=lambda q:dev.future.question(q,dev.approved)
    out={}
    for name,probe in [("approval",original),("future",extended)]:
        holds={i for i,c in enumerate(cases,1) if probe(c["steps"][0]["request"])}
        byArm={}
        for arm in t.ARMS:
            ref=[r for r in account["sessions"] if r["arm"]==arm]
            assert len(ref)==64
            def ids(rows): return sorted([[r["case"],r["seed"]] for r in rows])
            def group(role):
                rows=[r for r in ref if r["group"]==role]
                blocked=[r for r in rows if r["case"] in holds]
                return dict(flags=ids(blocked),correctAlsoFlagged=ids(r for r in blocked if r["ok"]),
                    wrongAlsoFlagged=ids(r for r in blocked if r["wrong"]),
                    wrongNotFlagged=ids(r for r in rows if r["wrong"] and r["case"] not in holds))
            byArm[arm]={k:group(k) for k in t.GROUPS}
            for g,groupData in byArm[arm].items():
                total=account["groups"][g][arm]["wrong"]
                assert total==sum(len(groupData[k]) for k in ("wrongAlsoFlagged","wrongNotFlagged"))
        counterexample=t.read(t.last.OUT/"development.json")["scopeFalsePositive"]
        out[name]=dict(held=sorted(holds),byArm=byArm,previousCounterexample=counterexample,
                       incorrectHoldOnCounterexample=bool(probe(counterexample)))
    assert set(out["approval"]["held"])<=set(out["future"]["held"])
    return dict(postTrialOnly=True,modelCalls=0,costEstimate=None,trialLog=t.digest(t.LOG),
                approval=t.digest(t.last.kit.SOURCE),future=t.digest(dev.PROBE),checks=out)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    result=compare()
    dest=t.OUT/"veto.json"
    if "--record" in sys.argv:t.seal(dest,result)
    assert t.read(dest)==result
    for k,row in result["checks"].items():
        print(k,row["held"],row["byArm"]["split"]["ask"]["wrongNotFlagged"])
