"""A separate prospective comparison. Use the frozen previous harness and scorer."""
from contextlib import contextmanager
from pathlib import Path
import sys
from unittest.mock import patch
import score_reconsider as score
import trial_reconsider as run
from trial_reconsider import ROOT, TOOLS, prior, digest, driver, read

with patch.object(sys, "path", [str(TOOLS), *sys.path]), patch.object(sys, "dont_write_bytecode", True):
    import project_labels

OUT = ROOT / "output/labels-0.23"
BASE = OUT / "trial"
PLAN = ROOT / "docs/implementation/ROLE-LABELS-PLAN.md"
ARMS = ("names", "labels")
GROUPS = {"single": [8, 1], "located": [2, 1], "ask": [2, 1]}
LOCK, PROJECTS, SUITE, LOG, RESPONSES = (
    BASE / f for f in ("protocol.json", "projects.json", "cases.json", "trials.jsonl", "responses.jsonl")
)
HISTORY = [*run.HISTORY, run.BASE]
parent_protocol = run.protocol
parent_evaluate = run.evaluate
PARENT = run.OUT


def protocol():
    cfg = parent_protocol()
    cfg.update(routes=list(ARMS), groups=GROUPS, order=10917, examples=False, suffix=project_labels.SUFFIX)
    paths = [Path(__file__), Path(project_labels.__file__), PLAN, PARENT / "trial.json",
             PARENT / "trial/protocol.json", PARENT / "trial/cases.json", PARENT / "recheck.json",
             Path(__file__).with_name("projects_reconsider.py"), Path(__file__).with_name("test_labels.py")]
    cfg["files"].update({p.relative_to(ROOT).as_posix(): digest(p) for p in paths})
    return cfg


def evaluate(i, project, case, lib, folder, fetch, arm):
    if arm == "names":
        return parent_evaluate(i, project, case, lib, folder, fetch, arm)
    assert arm == "labels"
    original = run.anchor.core.signals

    def recognize(request, meta, index):
        return project_labels.recognize(original, request, meta, index)

    # Trial processes are single-threaded. Restore the frozen adapter after every task.
    with patch.object(run.anchor.core, "signals", recognize):
        return parent_evaluate(i, project, case, lib, folder, fetch, arm)


@contextmanager
def experiment():
    import projects_labels as projects
    import requests_labels as requests
    paths = dict(ARMS=ARMS, BASE=BASE, GROUPS=GROUPS, LOCK=LOCK, LOG=LOG, OUT=OUT, PROJECTS=PROJECTS,
                 RESPONSES=RESPONSES, SUITE=SUITE)
    with patch.multiple(run, **paths, HISTORY=HISTORY, protocol=protocol, evaluate=evaluate), \
         patch.multiple(score, **paths), \
         patch.dict(sys.modules, projects_reconsider=projects, requests_reconsider=requests):
        yield


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    mode, = sys.argv[1:]
    if mode == "--freeze":
        assert not BASE.exists()
        cfg = protocol()
        BASE.mkdir(parents=True)
        driver.sealed(LOCK, cfg)
        print("FROZEN", digest(LOCK))
    else:
        with experiment():
            if mode == "--screen":
                _, projects, cases, _ = run.data()
                main = [p for p, c in zip(projects, cases, strict=True) if c["group"] == "single"]
                assert sum(all(x.endswith(project_labels.SUFFIX) for x in p["roles"]) for p in main) == 6
                print(run.overlap.compare(BASE, HISTORY))
            elif mode in ("--record", "--verify"):
                for name, fn in (("trial", score.score), ("recheck", score.recheck)):
                    summary = fn()
                    path = OUT / (name + ".json")
                    if mode == "--record":
                        driver.sealed(path, summary)
                    assert read(path) == summary
                    print("PASS", name, summary.get("modelCalls"), summary.get("images"))
            else:
                assert mode in ("--live", "--replay")
                run.play(mode == "--live")
