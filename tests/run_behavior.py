"""Keep previous experiment metadata in its own namespace during paired runs.
Only the historical self-check must see the historical arm names."""
from contextlib import contextmanager
import trial_behavior as trial
from trial_behavior import prev,patch,digest,sys

@contextmanager
def isolated_history():
    historical=prev.ARMS
    original=prev.protocol
    assert list(historical)==trial.read(prev.LOCK)["arms"]
    assert trial.protocol()==trial.read(trial.LOCK)
    def protocol():
        with patch.object(prev,"ARMS",historical):return original()
    with patch.object(prev,"protocol",protocol):yield

def play(live=False):
    with isolated_history():return trial.play(live)

def report(rows):
    with isolated_history():return trial.report(rows)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    result=play("--live"in sys.argv)
    if "--record"in sys.argv:trial.save("trial",result)
    assert result==trial.get("trial")
    print("PASS",result["episodes"],result["calls"])
