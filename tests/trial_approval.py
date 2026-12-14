"""One opt-in change against the existing default. Use sealed tools in both arms."""
from contextlib import contextmanager
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from zipfile import ZipFile
import sys
import trial_condition as prior
import package_condition as kit
from trial_condition import (ROOT,ARMS,SEEDS,MODEL,f,meter,digest,read,seal,lines,literal,
                             schedule,old,controls,GROUPS,TYPES)
from package_condition import guard
import count_condition
import paired_rom
import acceptance_pages
import analysis_condition

last=prior
ORIGINAL=(f.EXE,f.BEFORE)
HERE=Path(__file__).parent
OUT=ROOT/"output/approval-0.23"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/APPROVAL-PLAN.md"
HOST=ROOT/"output/pages-0.23"
BIN=HOST/"omnis.exe"
PACK=HOST/"verification.json"
PROOF=prior.OUT/"verification.json"
HISTORY=[*old.HISTORY,old.BASE,prior.last.prior.before.BASE,prior.last.prior.BASE,prior.last.BASE,prior.BASE]

def protocol():
    assert digest(PACK)=="04f5f5d0b70073992aa00e8d34525953507c11130aa7f7655557af652ce6cf57"
    assert digest(PROOF)==read(PACK)["aiSource"] and digest(BIN)==read(PACK)["binary"]
    assert len(HISTORY)==len(set(HISTORY))==39
    # Validate the archived protocol against its original toolchain.
    with patch.multiple(f,EXE=ORIGINAL[0],BEFORE=ORIGINAL[1]):
        cfg=prior.protocol()
    assert cfg==read(prior.LOCK)
    for name,h in read(PROOF)["files"].items():
        assert digest(ROOT/name)==h,name
    with ZipFile(kit.ZIP) as z:
        assert z.read("pending.py")==kit.compose()
    assets=[PLAN,PACK,BIN,PROOF,kit.ZIP,kit.SOURCE,Path(__file__),HERE/"test_approval.py",
            HERE/"package_condition.py",HERE/"acceptance_pages.py",HERE/"paired_rom.py",
            HERE/"analysis_condition.py",HERE/"count_condition.py",HERE/"trial_condition.py"]
    cfg["files"].update({p.resolve().relative_to(ROOT).as_posix():digest(p) for p in assets})
    cfg.update(format="omnis-approval/1",order=13133,bindings={"focus":"temporal","split":"temporal+approval"},
               question=guard.QUESTION,host=digest(BIN),candidate=digest(kit.SOURCE))
    return cfg

@contextmanager
def on_host():
    with patch.multiple(f,EXE=BIN,BEFORE=BIN):
        yield

def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for key,doc in [("projects",batch),("requests",suite)]:
        assert doc["builder"]==digest(HERE/f"{key}_approval.py")
    projects,cases=batch["projects"],suite["cases"]
    assert len(projects)==len(suite["common"])==16 and len(cases)==32
    assert len({c["steps"][0]["request"] for c in cases})==32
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
    overlap=old.run.overlap.compare(BASE,HISTORY)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    assert overlap["previousSuites"]==39 and overlap["requests"]==32 and overlap["sources"]==48
    return cfg,projects*2,cases,overlap

def execute(*args):
    with on_host(),patch.object(prior,"guard",guard):
        return prior.execute(*args)

def play(live):
    inputs=inspect()
    with on_host(),patch.multiple(prior,guard=guard,BASE=BASE,OUT=OUT,LOCK=LOCK,SUITE=SUITE,
                                  LOG=LOG,RESPONSES=RESPONSES,inspect=lambda:inputs):
        prior.play(live)

def grade_controls():
    with on_host(),patch.object(controls,"t",sys.modules[__name__]):
        return controls.controls()

def totals():
    with patch.multiple(count_condition,t=sys.modules[__name__],OUT=OUT):
        account=count_condition.count()
    cfg,cases=read(LOCK),read(SUITE)["cases"]
    report=acceptance_pages.compare(cfg,cases,account["sessions"])
    details=paired_rom.paired(account,ARMS)
    analysis=analysis_condition.describe(account)
    # Remove model variance for a diagnostic only. Never replace live data or use
    # a replay time in a live denominator. If blocked, no change was attempted.
    audit={}
    for name in GROUPS:
        rows=[x for x in account["sessions"] if x["group"]==name and x["arm"]==ARMS[0]]
        blocked=[x for x in rows if guard.question(cases[x["case"]-1]["steps"][0]["request"])]
        audit[name]=dict(stopped=len(blocked),originallySuccessful=sum(x["ok"] for x in blocked),
                         originallyWrongSaves=sum(x["wrong"] for x in blocked),
                         stoppedTasks=sorted({x["case"] for x in blocked}))
        assert len(blocked)==report[name]["arms"]["split"]["beforeModel"]
    return {"accounting":account,"acceptance":dict(primary="open",currency=None,groups=report),
            "paired":details,"analysis":analysis,"counterfactual":dict(newModelCalls=0,diagnosticOnly=True,groups=audit)}

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not OUT.exists() and all(not (HERE/(v+"_approval.py")).exists() for v in ("projects","requests"))
        cfg=protocol()
        BASE.mkdir(parents=True)
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--screen":
        ov=inspect()[3]
        seal(OUT/"overlap.json",ov)
        print(ov)
    elif mode=="--controls":
        data=grade_controls()
        seal(OUT/"controls.json",data)
        print("PASS",data["allowed"],data["wrongRole"],data["contractTests"])
    elif mode in ("--live","--replay"):
        assert read(OUT/"controls.json")["contractTests"]==6
        play(mode=="--live")
    elif mode=="--count":
        for name,data in totals().items():
            path=OUT/(name+".json")
            if not path.exists(): seal(path,data)
            assert read(path)==data
        print("PASS accounting and pairing")
    else: raise ValueError(mode)
