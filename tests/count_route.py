"""Replay the receipt accounting, including the extra build on first trace."""
from unittest.mock import patch
import sys
import trial_route as t
import count_diagnostics as counter
from count_diagnostics import cost
from trial_route import read,seal,lines,OUT

def billable(path):
    rows=lines(path)
    if path==t.LOG:
        for row in rows:
            # The earlier counter charges one native build per run-examples.
            # Only its accounting view changes. Retain the literal command in the raw log.
            row["commands"]=["run-examples" if cmd=="trace-examples" else cmd for cmd in row["commands"]]
    return rows

def report(record=False):
    with patch.multiple(counter,t=t,OUT=OUT,lines=billable):
        scores=counter.report(record)
    lists={}
    for s,r in zip(scores["sessions"],lines(t.LOG),strict=True):
        emitted=received=0
        for j,step in enumerate(r["history"],1):
            view=step.get("response",{})
            assert not {"사용자요청","이유","기능별"}.intersection(view)
            listing="값목록" in view
            shown="문장별예시" in view
            assert shown==(s["arm"]=="split" and listing)
            if listing:
                base={k:v for k,v in view.items() if k!="문장별예시"}
                assert lists.setdefault(s["case"],base)==base
            if shown:
                emitted+=1
                received+=j+1<len(r["history"])
                ids=[i for locs,_,_ in view["문장별예시"]["행"] for i in locs]
                assert sorted(ids)==[v["site"] for v in view["값목록"]]
        cmds=r["commands"]
        n=cmds.count("trace-examples")
        assert n==int(bool(emitted))
        assert len(cmds)==s["stats"]["native"]
        assert s["stats"]["builds"]==sum({"build":1,"compare-examples":2,"run-examples":1,
                                            "trace-examples":1}.get(k,0) for k in cmds)
        s.update(traceRuns=n,traceLists=emitted,tracesDelivered=received)
    return scores

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=report(record)
    if record and not (OUT/"scores.json").exists():seal(OUT/"scores.json",doc)
    assert read(OUT/"scores.json")==doc
    print("PASS",doc["receipts"])
