"""Matched source-evidence experiment. Inherit the complete driver and pricing."""
from collections import Counter
from pathlib import Path
import sys
from unittest.mock import patch
from zipfile import ZipFile
import trial_temporal as before
import package_temporal as kit
from trial_temporal import ROOT, GROUPS, ARMS, SEEDS, MODEL, f, meter, digest, read, seal, lines, literal, schedule
from trial_temporal import old, costs, revised

OUT=ROOT/"output/recall-0.23"
BASE=OUT/"trial"
PLAN=ROOT/"docs/implementation/RECALL-PLAN.md"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PROOF=before.OUT/"verification.json"
recall=f.module("recall_option",kit.RECALL)


class Evidence(recall.SourceEvidence,before.Revised):
    pass


def protocol():
    assert digest(PROOF)=="595bcd1b2e1e8e9dbd76e912078fd3ca010455865158e6992a6dcfc1c747c54b"
    cfg=before.protocol()
    assert cfg==read(before.LOCK)
    for rel,h in read(PROOF)["files"].items():
        assert digest(ROOT/rel)==h,rel
    with ZipFile(kit.ZIP) as z:
        assert z.read("recall.py")==kit.RECALL.read_bytes()
        assert z.read("phrases.py")==before.deployed.adjusted()
    inputs=[PLAN,Path(__file__),PROOF,kit.RECALL,ROOT/"tests/check_recall.py",
            ROOT/"tests/test_source_evidence.py",ROOT/"tests/analysis_recall.py"]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in inputs})
    cfg.update(format="omnis-recall/1",order=12263,bindings={"focus":"temporal","split":"temporal+source-evidence"})
    return cfg


def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for key,doc in [("projects",batch),("requests",suite)]:
        assert doc["builder"]==digest(ROOT/f"tests/{key}_recall.py")
    projects,cases=batch["projects"],suite["cases"]
    assert len(cases)==len(projects)==len({c["steps"][0]["request"] for c in cases})==20
    assert Counter(c["group"] for c in cases)==GROUPS
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    assert Counter(c["reason"] for c in cases if c["group"]=="open" and len(c["allow"])>1)==dict(early=2,late=2,both=2)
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
            elif i==18:
                assert "취소" in q
            else:
                assert "할 때" in q and any(s in q for s in p["labels"])
            continue
        assert a in (0,1)
        valid=set(range(len(p["branches"][a])))-{p["shared"][a]}
        if i<12:
            assert c["group"]=="open" and set(c["allow"])==valid and valid-{p["shared"][1-a]}
            assert all(w not in q for w in [*p["names"],p["func"],p["audit"],".omni","::","@id",
                       *(s for branches in p["branches"] for b in branches for s in b)])
            s=p["labels"][a]
            assert s in q
            if i<4:
                assert c["reason"]=="early" and q.startswith(s)
            elif i<8:
                assert c["reason"]=="late" and "줘" in q[:q.index(s)]
            else:
                assert c["reason"]=="both" and p["labels"][1-a] in q
        else:
            j,=c["allow"]
            assert c["group"]=="located" and c["reason"]=="named" and j in valid
            assert p["names"][a]+"::"+p["branches"][a][j][0] in q
    overlap=old.run.overlap.compare(BASE,[*old.HISTORY,old.BASE,before.BASE])
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    return cfg,projects,cases,overlap


def execute(p,home,project,case,arm,request):
    # The same separated tool grammar on both arms, including the same source tool.
    def fetch(messages,schema,j):
        assert schema==old.base.SCHEMA
        return old.prev.adapter("split",request(messages,old.strict.schema(schema),j),schema)
    with patch.object(f,"Editor",before.Revised if arm=="focus" else Evidence):
        return f.evaluate(p,home,project,case,arm,fetch)


def play(live):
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
        assert all(not Path(__file__).with_name(k+"_recall.py").exists() for k in ("projects","requests"))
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
