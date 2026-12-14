"""Use the frozen session evaluator, tool budget, independent grader and accounting."""
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from random import Random
from unittest.mock import patch
import sys
import trial_grounding as prior
from trial_grounding import f, ROOT, digest, read, seal, lines, literal, run, driver, MODEL

OUT = ROOT / "output/guide-0.23"
BASE = OUT / "trial"
PLAN = ROOT / "docs/implementation/GUIDE-PLAN.md"
LOCK, PROJECTS, SUITE, RESPONSES, LOG = (BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
HISTORY = [*prior.HISTORY,prior.BASE]
ARMS = ("direct","focus","repeat","name")
GROUPS = dict(open=12,located=4,ask=4)
NAMES = OUT/"names.obc"
SRC = ROOT/"src/tools/guide"
assist = f.module("site_assist",SRC/"assist.py")
ENGINE = ROOT/"output/blocks-0.23/omnis.exe"


class Prompt(assist.RepeatHelp,prior.Filtered):
    pass


class Name(assist.QualifiedName,prior.Filtered):
    names_image = NAMES


READERS = dict(direct=f.Editor,focus=prior.Filtered,repeat=Prompt,name=Name)


def protocol():
    proof = prior.OUT/"verification.json"
    assert digest(proof)=="05f067444b477e53e3d6886bdc834624cb2b3c128012b68f3a0ce93fc9492d9e"
    cfg = prior.protocol()
    assert cfg==read(prior.LOCK) and digest(NAMES)==Name.names_digest
    files=[Path(__file__),Path(__file__).with_name("test_guide.py"),proof,PLAN,
           SRC/"assist.py",SRC/"이름표.omni",NAMES,ENGINE,prior.LOCK]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in files})
    cfg.update(format="guide/1",order=11871,arms=list(ARMS),groups=GROUPS,
               kinds=dict(early=4,late=4,both=4,named=4,missing=4))
    return cfg


def inspect():
    cfg = protocol()
    assert cfg==read(LOCK)
    corpus,suite = read(PROJECTS),read(SUITE)
    assert corpus["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for part,doc in [("projects",corpus),("requests",suite)]:
        assert doc["builder"]==digest(Path(__file__).with_name(part+"_guide.py"))
    projects,cases=corpus["projects"],suite["cases"]
    assert len(projects)==len(cases)==20
    assert Counter(c["group"] for c in cases)==GROUPS
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    assert len({c["steps"][0]["request"] for c in cases})==len(cases)
    assert sum(len(c["allow"])>1 for c in cases if c["group"]=="open")>=4
    for i,(p,c) in enumerate(zip(projects,cases)):
        assert literal.files(BASE/str(i))==p["files"]
        assert p["branches"][0]==p["branches"][1] and p["names"][0]!=p["names"][1]
        assert len(c["steps"])==1 and set(c["steps"][0])=={"request"}
        text=c["steps"][0]["request"]
        side=c["side"]
        if c["group"]=="ask":
            assert side is None and not c["allow"] and c["reason"]=="missing"
            assert all(s not in text for s in p["roles"]+p["names"]+p["labels"])
            continue
        assert side in (0,1) and c["allow"] and c["new"]!=p["old"]
        valid=set(range(len(p["branches"][side])))-{p["shared"][side]}
        if c["group"]=="open":
            assert set(c["allow"])==valid
            assert all(w not in text for w in [*p["names"],p["func"],p["audit"],".omni","::",
                       *(s for branches in p["branches"] for b in branches for s in b)])
            name=p["labels"][side]
            assert name in text
            if c["reason"]=="early":
                assert text.startswith(name)
            elif c["reason"]=="late":
                assert text.index(name)>2
            else:
                assert c["reason"]=="both" and p["labels"][1-side] in text
        else:
            j,=c["allow"]
            assert c["reason"]=="named" and j in valid
            assert p["names"][side]+"::"+p["branches"][side][j][0] in text
    overlap=run.overlap.compare(BASE,HISTORY)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    return cfg,projects,cases,overlap


def schedule(cfg,cases):
    # Balanced orders within each four-project stratum, shuffled across strata.
    rng=Random(cfg["order"])
    orders={}
    for kind in cfg["kinds"]:
        ids=[i for i,c in enumerate(cases) if c["reason"]==kind]
        rng.shuffle(ids)
        labels=rng.sample(ARMS,4)
        for i,offset in zip(ids,range(4),strict=True):
            orders[i]=[labels[(a+offset)%4] for a in (0,1,3,2)]
    for i in rng.sample(range(len(cases)),len(cases)):
        for arm in orders[i]:
            yield i,arm


@contextmanager
def bound():
    frozen=inspect()
    # The old suite and its files are never changed.
    with patch.multiple(prior, OUT=OUT,BASE=BASE,LOCK=LOCK,PROJECTS=PROJECTS,SUITE=SUITE,
                        RESPONSES=RESPONSES,LOG=LOG,ARMS=ARMS,GROUPS=GROUPS,
                        READERS=READERS,inspect=lambda: frozen,schedule=schedule):
        yield


def play(live):
    with bound():
        prior.play(live)


def report():
    with bound():
        return prior.report()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists()
        assert all(not Path(__file__).with_name(k+"_guide.py").exists() for k in ("projects","requests"))
        cfg=protocol()
        BASE.mkdir()
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--screen":
        data=inspect()[3]
        seal(OUT/"overlap.json",data)
        print(data)
    elif mode in ("--live","--replay"):
        play(mode=="--live")
    elif mode=="--record":
        seal(OUT/"accounting.json",report())
    else:
        raise ValueError(mode)
