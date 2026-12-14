"""Post-hoc counterfactual using the already recorded direct retries, with no AI calls."""
from tempfile import TemporaryDirectory
from trial_guard import h,BASE,LOG,OUT,GUARD,PROJECTS,read,lines,digest,seal
from bound_review import BoundReview
from guard_review import Reject


def check():
    scores = read(OUT/"scores.json")
    assert scores["log"]==digest(LOG)
    projects = read(PROJECTS)["projects"]
    events = []
    for s,r in zip(scores["sessions"],lines(LOG),strict=True):
        if s["arm"]!="split" or "edit" not in s["actions"]:
            continue
        root = BASE/str(r["project"])
        p = projects[r["project"]]
        with TemporaryDirectory() as tmp:
            editor = BoundReview(h.EXE,h.LIB,h.WITNESS,root/"app.ons",p["revision"],
                    root/"public.examples",p["files"]["public.examples"],tmp,image=h.FILTER,
                    by_condition=True,writable=h.public_settings(root/"app.ons"),guard=GUARD)
            blocked = False
            for step in r["history"]:
                action = step["action"]
                try:
                    reply = editor.act(action)
                except Reject as err:
                    if str(err)=="E_GOAL_MISMATCH":
                        assert action["tool"]=="edit" and step["response"]["후보"]
                        assert not editor._choices and not editor.destination.exists()
                        blocked = True
                        break  # No simulated model decisions after the first difference.
                    reply = dict(error=str(err))
                original = step.get("response",{k:v for k,v in step.items() if k!="action"})
                assert reply==original,(s["case"],action["tool"])
            editor.engine.current()
            events.append(dict(case=s["case"],seed=s["seed"],group=s["group"],
                               prior=s["status"],priorCorrect=s["ok"],blocked=blocked))
    assert len(events)==sum(x["stats"]["retries"]>0 and "edit" in x["actions"]
                            for x in scores["sessions"] if x["arm"]=="split")
    return dict(log=digest(LOG),postHoc=True,modelCalls=0,priorScoresChanged=False,events=events)


if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    result = check()
    seal(OUT/"retry.json",result)
    print(result)
