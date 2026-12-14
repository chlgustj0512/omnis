"""Run the frozen trial. Scope the inherited loader's temporary LOCK override
to its own project files, so the model digest is still read from the prior trial."""
import trial_spans as t
from unittest.mock import patch
original=t.protocol
prior=t.before.LOCK

def protocol():
    with patch.object(t.before,"LOCK",prior):
        return original()
t.protocol=protocol

if __name__=="__main__":
    assert __debug__ and t.read(t.LOCK)==protocol()
    print("PASS",t.digest(t.SUITE),len(t.data()[2]),flush=True)
    if "--live" in t.sys.argv:
        t.play(True)
        t.driver.sealed(t.OUT/"trial.json",t.report())
    if "--replay" in t.sys.argv:t.play(False)
    if (t.OUT/"trial.json").exists():
        assert t.report()==t.read(t.OUT/"trial.json")
        print("PASS",t.report()["actualModelCalls"])
