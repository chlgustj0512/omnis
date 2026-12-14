"""Keep the archive loader independent from the runner's active suite path.
Both the score and the complete history checks are repeated after restoring it."""
import trial_goals as exp
from trial_goals import *

def run_trial(live=False):
    dataset=exp.inspect_suite()
    with patch.object(exp,"inspect_suite",lambda:dataset):
        result=exp.run(live)
    assert dataset==exp.inspect_suite()
    assert result==report([json.loads(row)for row in LOG.read_bytes().splitlines()])
    return result
def launch():
    return dict(implementation=digest(Path(__file__)),suite=digest(SUITE),protocol=digest(PROTOCOL),
                projects=digest(PROJECTS),reason="isolate the historical suite path during driver execution")
if __name__=="__main__":
    assert __debug__
    if "--seal"in sys.argv:
        assert not STAGES.exists()and not LOG.exists()
        cfg,cases=inspect_suite()
        driver.sealed(BASE/"launch.json",launch())
        print("PASS",len(list(schedule(cfg,cases))))
    else:
        assert read(BASE/"launch.json")==launch()
        r=run_trial("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",r)
        assert r==read(OUT/"trial.json")
        print("PASS",r["episodes"],r["pairs"])
