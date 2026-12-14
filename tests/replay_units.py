"""Replay recorded requests, genuine model answers, edits and grading.
Change the executable during execution only, not the sealed trial definition."""
import trial_segments as trial
from unittest.mock import patch
from check_units import ROOT,PREV,OUT,EXE,digest,save
from regress_units import copy_same

def prepare():
    assert PREV==trial.OUT
    copy_same(EXE,OUT/"omnis.exe")
    for k in ("omnis_review.py","omnis_literals.py","omnis_behavior.py","omnis_segments.py","omnis_intervals.py","segments.obc"):
        copy_same(PREV/k,OUT/k)
def regression():
    prepare()
    original=trial.episode
    def run(*args):
        with patch.multiple(trial,EXE=OUT/"omnis.exe",OUT=OUT),patch.object(trial.app,"HERE",OUT),patch.object(trial.app.beh.ui,"HERE",OUT):
            return original(*args)
    with patch.object(trial,"episode",run):
        history=trial.play()
        assert history==trial.get("trial")
        assert trial.diagnostic()==trial.get("rules")
    return dict(binary=digest(EXE),history=digest(PREV/"trial.json"),episodes=history["episodes"],
                recordedResponses=history["calls"],rules=15,newModelCalls=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=regression()
    save("replay",r)
    print("PASS",r)
