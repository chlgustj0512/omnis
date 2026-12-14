"""Retain the frozen post-hoc stage definitions. No changes to scoring."""
from unittest.mock import patch
import sys
import trial_amount as t
import stages_retry

def report():
    with patch.object(stages_retry,"t",t):
        return stages_retry.report()

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    path=t.OUT/"stages.json"
    data=report()
    if "--record" in sys.argv and not path.exists():t.seal(path,data)
    assert t.read(path)==data
    print("PASS",len(data["sessions"]))
