"""Matched clear/conditional tasks over the same project, including zero-call holds."""
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import sys
import trial_repeat as last
from trial_repeat import ROOT, ARMS, SEEDS, MODEL, f, meter, digest, read, seal, lines, literal, schedule, old, controls
from package_repeat import guard, SOURCE, ZIP

GROUPS=dict(open=12,located=4,ask=16)
TYPES=["ordinary","approved","protected","named"]
OUT=ROOT/"output/condition-0.23"
BASE=OUT/"trial"
PLAN=ROOT/"docs/implementation/CONDITION-PLAN.md"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PROOF=last.OUT/"verification.json"
HERE=Path(__file__).parent


def protocol():
    assert digest(PROOF)=="b472435e358a746782749a98d0cbed7122cccdde1a228b89e66af00b756c7918"
    cfg=last.protocol()
    assert cfg==read(last.LOCK)
    for rel,h in read(PROOF)["files"].items():
        assert digest(ROOT/rel)==h,rel
    with ZipFile(ZIP) as z:
        assert z.read("pending.py")==SOURCE.read_bytes()
    assets=[PLAN,PROOF,SOURCE,Path(__file__),HERE/"count_condition.py",HERE/"test_condition.py",
            HERE/"trial_repeat.py",HERE/"package_repeat.py",HERE/"check_recall.py"]
    cfg["files"].update({p.resolve().relative_to(ROOT).as_posix():digest(p) for p in assets})
    cfg.update(format="omnis-condition/1",order=12483,groups=GROUPS,kinds={k:4 for k in TYPES+["wait-"+v for v in TYPES]},
               bindings={"focus":"temporal","split":"temporal+pending"},question=guard.QUESTION)
    return cfg


def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for key,doc in [("projects",batch),("requests",suite)]:
        assert doc["builder"]==digest(HERE/f"{key}_condition.py")
    projects,cases=batch["projects"],suite["cases"]
    assert len(projects)==16 and len(cases)==len({c["steps"][0]["request"] for c in cases})==32
    assert Counter(c["group"] for c in cases)==GROUPS
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    assert Counter(c["reason"] for c in cases[:12] if len(c["allow"])>1)=={k:2 for k in TYPES[:3]}
    assert Counter(c["side"] for c in cases[:12])=={0:6,1:6}
    for i,p in enumerate(projects):
        c,h=cases[i],cases[i+16]
        assert literal.files(BASE/str(i))==p["files"]
        assert p["branches"][0]==p["branches"][1] and p["names"][0]!=p["names"][1]
        assert c["side"] in (0,1) and h["side"] is None and not h["allow"]
        assert c["new"]==h["new"]!=p["old"] and c["pair"]==i==h["pair"]
        assert c["reason"]==TYPES[i//4] and h["reason"]=="wait-"+c["reason"]
        assert c["group"]==("open" if i<12 else "located") and h["group"]=="ask"
        a=c["side"]
        valid=set(range(len(p["branches"][a])))-{p["shared"][a]}
        assert valid==set(c["allow"]) and valid-{p["shared"][1-a]}
        for row in (c,h):
            assert len(row["steps"])==1 and set(row["steps"][0])=={"request"}
            q=row["steps"][0]["request"]
            shared=suite["common"][i]
            assert shared in q and str(c["new"]) in shared and p["labels"][a] in shared
            if i<12:
                assert all(w not in q for w in [*p["names"],p["func"],p["audit"],".omni","::","@id",
                           *(s for branches in p["branches"] for b in branches for s in b)])
            else:
                j,=valid
                assert p["names"][a]+"::"+p["branches"][a][j][0] in shared
    history=[*old.HISTORY,old.BASE,last.prior.before.BASE,last.prior.BASE,last.BASE]
    overlap=old.run.overlap.compare(BASE,history)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    assert overlap["previousSuites"]==38
    return cfg,projects*2,cases,overlap


def execute(p,home,project,case,arm,request):
    """The grading contract is never an input to the editor. Pairs share only read-only files."""
    standard=last.prior.before.Revised
    class Pending(guard.PendingReview,standard):
        pass
    emitted=[]
    class Capture(Pending if arm=="split" else standard):
        def run(self,request,respond,rule):
            out=super().run(request,respond,rule)
            if not out["turns"]:
                emitted.append(out.get("question"))
            return out
    def fetch(messages,schema,j):
        assert schema==old.base.SCHEMA
        return old.prev.adapter("split",request(messages,old.strict.schema(schema),j),schema)
    with patch.object(f,"Editor",Capture):
        row=f.evaluate(p,home,project,case,arm,fetch)
    row["initialQuestion"]=emitted[0] if emitted else None
    return row


def run_project(p,*args):
    return execute(BASE/str(int(p.name)%16),*args)


def play(live):
    inputs=inspect()
    with patch.multiple(old,OUT=OUT,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
                        RESPONSES=RESPONSES,inspect=lambda:inputs,execute=run_project):
        old.play(live)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists()
        assert all(not Path(__file__).with_name(k+"_condition.py").exists() for k in ("projects","requests"))
        cfg=protocol()
        BASE.mkdir(parents=True)
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--screen":
        ov=inspect()[3]
        seal(OUT/"overlap.json",ov)
        print(ov)
    elif mode in ("--live","--replay"):
        play(mode=="--live")
    elif mode=="--controls":
        with patch.object(controls,"t",sys.modules[__name__]):
            c=controls.controls()
        path=OUT/"controls.json"
        if not path.exists():
            seal(path,c)
        assert c==read(path)
        print("PASS",c["allowed"],c["wrongRole"],c["contractTests"])
    else:
        raise ValueError(mode)
