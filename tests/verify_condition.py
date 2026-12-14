"""Reconstruct the paired accounting and the difference between holds and edits."""
from pathlib import Path
from collections import Counter
import sys,re
import trial_condition as t
from trial_condition import OUT,ROOT,read,digest,seal
import count_condition as counts
import page_condition as page
import package_condition as kit
import check_recall as grading
from unittest.mock import patch
import review_condition as pending

PROOF=OUT/"verification.json"
DOC=ROOT/"docs/implementation/AI-EDIT-124.md"


def verify():
    cfg=t.protocol()
    assert cfg==read(t.LOCK)
    data=counts.count()
    assert data==read(OUT/"accounting.json")
    assert len(data["sessions"])==128 and len(data["paired"])==len(data["joint"])==64
    assert data["responses"]==len(t.lines(t.RESPONSES))
    import analysis_condition as analysis
    assert analysis.describe(data)==read(OUT/"analysis.json")
    cases=read(t.SUITE)["cases"]
    rows=t.lines(t.LOG)
    keys={(r["project"],r["seed"],r["arm"]):r for r in rows}
    for pair in data["joint"]:
        i=pair["case"]-1
        clear,wait=(keys[k,pair["seed"],pair["arm"]] for k in (i,i+16))
        assert pair["both"]==(clear["verdict"]["complete"] and wait["verdict"]["asked"])
        assert not wait["verdict"]["complete"]
        for r in [clear,wait]:
            if r["initialQuestion"]:
                assert r["arm"]=="split" and r["initialQuestion"]==cfg["question"]
                assert not r["verdict"]["saved"] and not r["turns"] and not r["commands"]
    # Count only comparable unblocked sessions when studying response variation.
    unchanged=[]
    for pair in data["paired"]:
        k=pair["case"]-1
        a,b=[keys[k,pair["seed"],arm] for arm in t.ARMS]
        if not b["initialQuestion"]:
            assert a["turns"][0]["reply"]["requestHash"]==b["turns"][0]["reply"]["requestHash"]
            unchanged.append(pair)
    summary=dict(sameFirstPayload=len(unchanged),differentActions=sum(p["firstDifference"] is not None for p in unchanged),
                 differentPass=sum(p["completed"][0]!=p["completed"][1] for p in unchanged))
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
    assert read(OUT/"screen.json")==dict(pairs=16,sessions=128,widths=[360,1080],external=0,view=digest(page.VIEW))
    assert pending.check()==read(pending.REPORT)
    demo=kit.check()
    assert demo["developmentOnly"] and demo["modelCalls"]==0 and not demo["review"]["saved"]
    for doc in [DOC,t.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            target=(doc.parent/link).resolve()
            assert target==PROOF or target.is_file(),target
    assert cfg["bindings"]==dict(focus="temporal",split="temporal+pending")
    for key in ["options","model","hash","split","prompt","schema","seeds","turns","edits"]:
        assert cfg[key]==read(t.last.LOCK)[key]
    assets=[DOC,kit.SOURCE,ROOT/"tests/pending_repeat.py",ROOT/"tests/count_separate.py",
            ROOT/"tests/package_temporal.py",*Path(__file__).parent.glob("*_condition.py"),*OUT.rglob("*")]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    return dict(format="omnis-condition-evidence/1",files={**cfg["files"],**files},sessions=128,
                model=cfg["hash"],responses=data["responses"],accounting=data["groups"],
                outcomes=summary,preview=digest(kit.ZIP))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        seal(PROOF,data)
    assert data==read(PROOF)
    print("PASS",data["sessions"],data["responses"],len(data["files"]),digest(PROOF))
