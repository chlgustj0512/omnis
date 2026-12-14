"""Reconstruct the paired accounting and the link between additional reads and outcomes."""
from pathlib import Path
from collections import Counter
import sys,re
import trial_repeat as t
from trial_repeat import OUT,ROOT,read,digest,seal
import analysis_recall as analysis
import page_repeat as page
import package_repeat as kit
import check_recall as grading
from unittest.mock import patch
import pending_repeat as pending

PROOF=OUT/"verification.json"
DOC=ROOT/"docs/implementation/AI-EDIT-123.md"


def verify():
    cfg=t.protocol()
    assert cfg==read(t.LOCK)
    data=t.count()
    assert data==read(OUT/"accounting.json")
    assert len(data["sessions"])==80 and len(data["paired"])==40
    assert data["responses"]==len(t.lines(t.RESPONSES))
    with patch.object(analysis,"t",t):
        results=analysis.inspect()
    assert results==read(OUT/"analysis.json")
    cases=read(t.SUITE)["cases"]
    assert sum(len(c["allow"])>1 and c["group"]=="open" for c in cases)==6
    # Cross-count received evidence in the actual prompts, only once per run.
    received=set()
    for r in t.lines(t.RESPONSES):
        if r["turn"] and "앞서확인한후보" in r["messages"][-1]["content"]:
            assert r["arm"]=="split"
            received.add((r["project"]+1,r["seed"]))
    assert received=={(p["case"],p["seed"]) for p in results["pairs"] if p["received"]}
    control=read(OUT/"controls.json")
    if "--deep" in sys.argv:
        with patch.object(grading,"t",t):
            assert control==grading.controls()
    assert control["modelCalls"]==0 and [x["case"] for x in control["cases"]]==list(range(1,13))
    projects=read(t.PROJECTS)["projects"]
    for row in control["cases"]:
        c=cases[row["case"]-1]
        p=projects[row["case"]-1]
        side=c["side"]
        good=row["allowed"]
        assert [g["function"] for g in good]==[p["names"][side]+"::"+p["branches"][side][j][0] for j in c["allow"]]
        wrong=row["wrongRole"]
        assert not wrong["scope"] and not wrong["ok"] and not wrong["behavior"]
        assert wrong["function"].split("::")[0]==p["names"][1-side]
        assert wrong["function"].split("::")[1] in {g["function"].split("::")[1] for g in good}
        for g in good:
            assert g["ok"] and g["behavior"] and g["scope"] and g["jobs"]==wrong["jobs"]
            assert len(g["jobs"])==3 and g["samples"]==good[0]["samples"]!=wrong["samples"]
            for a,b in zip(g["samples"],wrong["samples"],strict=True):
                assert sum(a[0])==sum(b[0]) and a[1]==b[1]
        strict=row["wrongSite"]
        if len(good)>1:
            assert strict["behavior"] and not strict["ok"] and not strict["scope"]
            assert strict["image"]==good[0]["image"] and strict["jobs"]==good[0]["jobs"]
        else:
            assert strict is None
    assert sum(len(r["allowed"]) for r in control["cases"])==control["allowed"]==18
    assert control["contractTests"]==6 and control["wrongRole"]==12
    assert page.render()==page.VIEW.read_bytes()
    assert read(OUT/"screen.json")==dict(cases=20,sessions=80,widths=[360,1080],external=0,view=digest(page.VIEW))
    assert pending.check()==read(pending.REPORT)
    demo=kit.check()
    assert demo["developmentOnly"] and demo["modelCalls"]==0 and not demo["review"]["saved"]
    for doc in [DOC,t.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            target=(doc.parent/link).resolve()
            assert target==PROOF or target.is_file(),target
    assert all(p["matched"] and (p["received"] or p["firstDifference"] is None) for p in results["pairs"])
    assert all(not p["received"] or (p["firstExtraTokens"] is not None and p["firstExtraTokens"]>0) for p in results["pairs"])
    assert cfg["bindings"]==read(t.prior.LOCK)["bindings"]
    for key in ["options","model","hash","split","prompt","schema","seeds","turns","edits"]:
        assert cfg[key]==read(t.prior.LOCK)[key]
    assets=[DOC,kit.SOURCE,ROOT/"tests/page_recall.py",ROOT/"tests/screen_clauses.py",
            ROOT/"tests/package_temporal.py",*Path(__file__).parent.glob("*_repeat.py"),*OUT.rglob("*")]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    return dict(format="omnis-repeat-evidence/1",files={**cfg["files"],**files},sessions=80,
                model=cfg["hash"],responses=data["responses"],accounting=data["groups"],
                outcomes=results["summary"],preview=digest(kit.ZIP))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        seal(PROOF,data)
    assert data==read(PROOF)
    print("PASS",data["sessions"],data["responses"],len(data["files"]),digest(PROOF))
