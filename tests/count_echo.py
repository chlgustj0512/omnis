"""Re-use receipt and native cost checks from 143 with additional exact source assertions."""
from unittest.mock import patch
import sys
import trial_echo as t
import count_diagnostics as counter
from count_diagnostics import cost
from trial_echo import read,seal,lines,OUT

def report(record=False):
    with patch.multiple(counter,t=t,OUT=OUT):
        scores=counter.report(record)
    for s,r in zip(scores["sessions"],lines(t.LOG),strict=True):
        hits=delivered=0
        for j,step in enumerate(r["history"]):
            view=step.get("response",{})
            assert "이유" not in view and "기능별" not in view
            source=step["action"].get("tool")=="source" and "error" not in view
            assert ("원문" in view)==source
            assert ("사용자요청" in view)==(source and s["arm"]=="split")
            if source:
                hits+=1
                delivered+=j+1<len(r["history"])
                keys=["원문"]
                if s["arm"]=="split":
                    keys+=["사용자요청"]
                    assert view["사용자요청"].encode()==s["request"].encode()
                assert list(view)==keys
        s.update(sources=hits,sourcesDelivered=delivered)
    return scores

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=report(record)
    if record:seal(OUT/"scores.json",doc)
    assert read(OUT/"scores.json")==doc
    print("PASS",doc["receipts"])
