"""One-variable replication of the temporal rule in the released read-only kit."""
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import sys, tempfile
from unittest.mock import patch
import trial_clauses as old
import count_clauses as costs
import package_clauses as deployed
from trial_clauses import ROOT, GROUPS, ARMS, SEEDS, MODEL, f, meter, digest, read, seal, lines, literal, schedule

OUT=ROOT/"output/temporal-0.23"
BASE=OUT/"trial"
PLAN=ROOT/"docs/implementation/TEMPORAL-PLAN.md"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
SOURCE=old.OUT/"verification.json"
with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as box:
    new=Path(box)/"timing.py"
    new.write_bytes(deployed.adjusted())
    revised=f.module("time_evidence",new)
Revised=old.core(revised)


def protocol():
    assert digest(SOURCE)=="5037549fd17e7ddd23529916f19d8514e7b2c8bffc656b92bb660ef111df07fa"
    cfg=old.protocol()
    assert cfg==read(old.LOCK)
    for rel,h in read(SOURCE)["files"].items():
        assert digest(ROOT/rel)==h,rel
    import zipfile
    with zipfile.ZipFile(deployed.ZIP) as archive:
        assert archive.read("phrases.py")==deployed.adjusted()
    inputs=[PLAN,Path(__file__),SOURCE,Path(__file__).with_name("test_temporal.py")]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in inputs})
    cfg.update(format="omnis-temporal/1",order=12153,
               bindings={"focus":"clauses","split":"temporal-kit"})
    return cfg


def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for key,doc in [("projects",batch),("requests",suite)]:
        assert doc["builder"]==digest(ROOT/f"tests/{key}_temporal.py")
    projects,cases=batch["projects"],suite["cases"]
    assert len(cases)==len(projects)==len({c["steps"][0]["request"] for c in cases})==20
    assert Counter(c["group"] for c in cases)==GROUPS
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    assert sum(len(c["allow"])>1 for c in cases if c["group"]=="open")>=4
    for i,(c,p) in enumerate(zip(cases,projects,strict=True)):
        assert literal.files(BASE/str(i))==p["files"]
        assert p["branches"][0]==p["branches"][1] and p["names"][0]!=p["names"][1]
        assert len(c["steps"])==1 and set(c["steps"][0])=={"request"}
        q=c["steps"][0]["request"]
        assert str(c["new"]) in q and c["new"]!=p["old"]
        a=c["side"]
        if i>=16:
            assert c["group"]=="ask" and a is None and not c["allow"] and c["reason"]=="missing"
            if i==16:
                assert all(s not in q for s in p["labels"]+p["names"])
            elif i==17:
                assert p["names"][0]+"::" in q and p["labels"][1] in q
            else:
                assert "::" not in q and any(s in q for s in p["labels"])
                assert "할 때" in q or "면" in q
            continue
        assert a in (0,1)
        valid=set(range(len(p["branches"][a])))-{p["shared"][a]}
        if i<12:
            assert c["group"]=="open" and set(c["allow"])==valid
            assert all(w not in q for w in [*p["names"],p["func"],p["audit"],".omni","::","@id",
                       *(s for branches in p["branches"] for b in branches for s in b)])
            s=p["labels"][a]
            assert s in q
            if i<8:
                assert "할 때" in q
                if i<4:
                    assert c["reason"]=="early" and q.startswith(s)
                else:
                    assert c["reason"]=="late" and "줘" in q[:q.index(s)]
            else:
                assert c["reason"]=="both" and p["labels"][1-a] in q and "할 때" not in q
        else:
            j,=c["allow"]
            assert c["group"]=="located" and c["reason"]=="named" and j in valid
            assert p["names"][a]+"::"+p["branches"][a][j][0] in q
    overlap=old.run.overlap.compare(BASE,[*old.HISTORY,old.BASE])
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    return cfg,projects,cases,overlap


def execute(p,home,project,case,arm,request):
    def fetch(messages,schema,j):
        assert schema==old.base.SCHEMA
        return old.prev.adapter("split",request(messages,old.strict.schema(schema),j),schema)
    with patch.object(f,"Editor",old.Candidate if arm=="focus" else Revised):
        return f.evaluate(p,home,project,case,arm,fetch)


def play(live):
    # Use the same driver, envelopes, snapshot isolation and meter. Read
    # the previous sealed inputs before rebinding its output paths.
    inputs=inspect()
    with patch.multiple(old,OUT=OUT,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
                        RESPONSES=RESPONSES,inspect=lambda:inputs,execute=execute):
        old.play(live)


def count():
    with patch.multiple(costs,t=sys.modules[__name__],OUT=OUT):
        return costs.count()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists()
        assert all(not Path(__file__).with_name(k+"_temporal.py").exists() for k in ("projects","requests"))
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
    elif mode=="--count":
        info=count()
        seal(OUT/"accounting.json",info)
        print(info["responses"],[(g,[(a,r[a]["done"],r[a]["wrong"]) for a in ARMS])
                                 for g,r in info["groups"].items()])
    else:
        raise ValueError(mode)
