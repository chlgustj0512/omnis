"""Replay every archived answer without a model and verify the messages, edits and verdicts."""
import sys,io
from contextlib import redirect_stdout
from unittest.mock import patch
import trial_approval as t

def record():
    lines=t.lines(t.LOG)
    s=io.StringIO()
    with patch.object(t.meter,"capture",side_effect=AssertionError("No inference during replay")) as request:
        with redirect_stdout(s):
            t.play(False)
        assert request.call_count==0
    output=s.getvalue().splitlines()
    assert len(output)==len(lines)==128
    for j,(line,r) in enumerate(zip(output,lines,strict=True)):
        assert line.split()==list(map(str,[j+1,r["seed"],r["project"]+1,r["arm"],r["status"],r["verdict"]["complete"]]))
    return dict(binary=t.digest(t.BIN),sessions=len(lines),modelCalls=0,
                historicalTimesOnly=True,log=t.digest(t.LOG),responses=t.digest(t.RESPONSES),
                protocol=t.digest(t.LOCK),cases=t.digest(t.SUITE),records=output)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    data=record()
    path=t.OUT/"replay.json"
    if "--record" in sys.argv: t.seal(path,data)
    assert t.read(path)==data
    print("PASS",data["sessions"],t.digest(path))
