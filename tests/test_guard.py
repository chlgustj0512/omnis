"""Post-hoc replay on old requests. Not an AI trial or a new success count."""
from pathlib import Path
from tempfile import TemporaryDirectory

import checked_where as signed
import trial_where as h
from trial_where import ROOT, read, digest
from guard_review import GuardReview, Reject, GUARD_SHA

OUT = ROOT / "output/guard-0.23"
GUARD = OUT / "유지계약.obc"
SOURCE = ROOT / "src/stdlib/contracts/유지계약.omni"


def historical():
    assert digest(GUARD) == GUARD_SHA
    results = []
    data = read(h.OUT/"unchanged.json")
    assert digest(h.LOG) == data["log"]
    logs = {(r["project"]+1, r["seed"], r["arm"]): r for r in h.lines(h.LOG)}
    with signed.checked(), h.environment():
        for record in data["attempts"]:
            n, seed, arm = record["case"], record["seed"], record["arm"]
            entry = logs[n,seed,arm]["history"][record["turn"]-1]
            assert entry["response"] == {"error":"E_UNCHANGED"}
            p, c = read(h.PROJECTS)["projects"][n-1], read(h.SUITE)["cases"][n-1]
            path = h.BASE / str(n-1)
            package = path / "app.ons"
            r = dict(case=n, seed=seed, arm=arm, turn=record["turn"], group=c["group"], candidates=0, passed=0)
            with TemporaryDirectory() as work:
                def new(folder):
                    return GuardReview(h.EXE,h.LIB,h.WITNESS,package,p["revision"],path/"public.examples",
                        p["files"]["public.examples"],folder,image=h.FILTER,by_condition=arm=="split",
                        writable=h.public_settings(package),guard=GUARD)
                editor = new(work)
                editor.act(dict(tool="list"))
                try:
                    offer = editor.act(entry["action"])
                except Reject as exc:
                    r["reject"] = str(exc)
                    assert r["reject"] in ("E_KEEP_ONLY","E_DUPLICATE_CASE","E_EMPTY")
                else:
                    assert offer.get("유지예시") == sorted(i for i,_ in record["keep"])
                    for candidate in offer["후보"]:
                        assert sorted(offer["바뀐예시"]) == sorted(record["change"])
                        with TemporaryDirectory() as folder:
                            copy = new(folder)
                            copy.act(dict(tool="list"))
                            assert copy.act(entry["action"]) == offer
                            copy.act(dict(tool="apply",candidate=candidate["candidate"]))
                            verdict = h.judge.grade(copy.engine,copy.destination,p,c)
                            r["passed"] += int(verdict["complete"])
                            r["candidates"] += 1
                assert not editor.destination.exists() and digest(package)==p["files"]["app.ons"]
            results.append(r)
    matched = [r for r in results if r["group"]=="open" and r["passed"]]
    assert len(matched) == 5 and len({(r["case"],r["seed"]) for r in matched}) == 4
    return dict(previous=digest(h.LOG), modelCalls=0, postHoc=True, independentRequests=False,
                attempts=results, passedOpenAttempts=len(matched))

if __name__ == "__main__":
    if not __debug__: raise ValueError("Assertions required")
    data = historical()
    h.seal(OUT/"historical.json",data)
    print(data["passedOpenAttempts"],len(data["attempts"]))
