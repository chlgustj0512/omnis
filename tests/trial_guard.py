"""Trial 149. Reuse the previous schedule, meter, editor protocol and scorer."""
from contextlib import contextmanager
from unittest.mock import patch
import sys

import checked_where as signed
import trial_where as h
from trial_where import ROOT, HERE, read, lines, digest, seal, t
from test_guard import OUT, GUARD, SOURCE, GuardReview, GUARD_SHA

BASE = OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG = (BASE/f for f in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PREVIOUS = h.LOCK
PROOF = h.OUT/"verification.json"
PLAN = ROOT/"docs/implementation/GUARD-PLAN.md"
DATA = HERE/"layouts_guard.py"
PUBLIC = tuple(range(6))
CHECK = (*PUBLIC,-1,6,8,21)
HISTORY = [*h.HISTORY,h.BASE]
COMMON = h.prompt("split")
CONTEXT = h.environment


def build_protocol():
    assert digest(PROOF)=="3187b608e46286a0cf71f07e68390df4e19f27c6ce0b6e370c445cb3ba9528b5"
    assert digest(GUARD)==GUARD_SHA and len(HISTORY)==58
    cfg = read(PREVIOUS)
    assert all(digest(ROOT/k)==v for k,v in cfg["files"].items())
    for p in (PREVIOUS, PROOF, PLAN, GUARD, SOURCE, ROOT/"src/tools/guard_review.py",
              HERE/"smoke_guard.py", HERE/"trial_guard.py", HERE/"test_guard.py",
              HERE/"checked_where.py", OUT/"historical.json", OUT/"checks.json"):
        cfg["files"][p.relative_to(ROOT).as_posix()] = digest(p)
    cfg.update(format="omnis-guard-trial/1",order=149308,
               prompts={arm:COMMON for arm in cfg["arms"]},public=list(PUBLIC),check=list(CHECK),
               exposure=dict(focus="condition, reject unchanged",split="condition, guard unchanged"))
    return cfg


def make_editor(*args,by=True):
    cls = GuardReview if by else h.WhereReview
    extra = dict(guard=GUARD) if by else {}
    return cls(*args,image=h.FILTER,by_condition=True,writable=h.public_settings(args[3]),**extra)


def validate():
    cfg,projects,cases,overlap = t.inspect()
    assert overlap["previousSuites"]==58
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        package = BASE/str(i)/"app.ons"
        settings = h.public_settings(package)
        assert len(settings)==2
        funcs = [f["attributes"] for f in read(package)["nodes"] if f["id"] in settings]
        assert {f["module"] for f in funcs}==set(p["modules"])
        assert {f["name"] for f in funcs}=={p["leaf"]}
        assert all(k in PUBLIC and k-1 in PUBLIC for k in p["minimum"])
        if c["group"]=="open":
            for v,allowed in zip(c["wanted"],c["allow"],strict=True):
                assert allowed==([] if v==p["old"] else list(range(1,p["width"]+1)))
    return cfg


def prepare():
    import layouts_guard
    with patch.dict(sys.modules,layouts_aim=layouts_guard):
        t.prepare()
    validate()


@contextmanager
def harness():
    # No permanent redirects. The archived protocols and reports remain immutable.
    with patch.multiple(h, OUT=OUT,BASE=BASE,LOCK=LOCK,PROJECTS=PROJECTS,SUITE=SUITE,LOG=LOG,
                        RESPONSES=RESPONSES,DATA=DATA,HISTORY=HISTORY,PUBLIC=PUBLIC,CHECK=CHECK,
                        build_protocol=build_protocol,prompt=lambda arm:COMMON,make_editor=make_editor,
                        prepare=prepare,validate=validate), patch.object(signed.prior,"permitted",signed.permitted):
        yield


@contextmanager
def environment():
    with harness(), CONTEXT():
        yield


if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    action, = sys.argv[1:]
    with harness():
        h.mode(action)
