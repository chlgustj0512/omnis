"""Verify every observed conversation, outcome, cost, binding, and release asset."""
from pathlib import Path
from collections import Counter
import sys,re
import trial_spaced as t
from trial_spaced import OUT,ROOT,read,digest,seal
import measure_spaced as measure
import safety_spaced, veto_spaced, names_spaced
import page_spaced as page
import package_spaced as kit
from measure_spaced import cost, direction

PROOF=OUT/"verification.json"
DOC=ROOT/"docs/implementation/AI-EDIT-132.md"


def verify():
    cfg=t.protocol()
    assert cfg==read(t.LOCK)
    evidence=t.totals()
    for name,values in evidence.items():
        assert values==read(OUT/(name+".json")),name
    data=evidence["accounting"]
    detail=measure.timeline()
    assert detail==read(OUT/"trace.json")
    with measure.fixtures():
        directions=direction.describe()
        native=cost.check()
    assert directions==read(OUT/"direction.json")
    for g in ("open","located","ask"):
        checks=detail["groups"][g]
        expected=evidence["acceptance"]["groups"][g]
        assert sum(x["delta"] for x in checks.values())==expected["deltaDone"]
        for idx,arm in enumerate(t.ARMS):
            for metric in ["done","wrong"]:
                assert sum(x[metric][idx] for x in checks.values())==expected["arms"][arm][metric]
        assert sum(x["disagreements"] for x in checks.values())==sum(map(len,expected["wins"].values()))
    assert native==read(OUT/"native.json") and len(native["checks"]["refusals"])==10
    assert native["checks"]["noSuccess"]["건당초"] is None and native["stableNodes"]==602
    for rel,h in read(t.PACK)["sourceSha256"].items():
        assert digest(ROOT/rel)==h,rel
    for rel,h in read(t.PACK)["outputSha256"].items():
        assert digest(t.HOST/rel)==h,rel
    assert digest(t.LOCK)==read(t.BASE/"started.json")["protocol"] and t.BIN.is_file()
    assert read(t.BASE/"load.json")["model"]==cfg["hash"]
    assert cfg["host"]==digest(t.BIN)==read(t.PACK)["binary"]
    assert cfg["candidate"]==digest(t.SOURCE)
    assert len(read(t.SUITE)["cases"])==32
    assert data==read(OUT/"accounting.json")
    assert len(data["sessions"])==128 and len(data["paired"])==len(data["joint"])==64
    assert data["responses"]==len(t.lines(t.RESPONSES))
    import analysis_condition as analysis
    assert analysis.describe(data)==read(OUT/"analysis.json")
    cases=read(t.SUITE)["cases"]
    rows=t.lines(t.LOG)
    proof=read(OUT/"replay.json")
    assert proof["sessions"]==128 and proof["modelCalls"]==0 and proof["historicalTimesOnly"]
    assert proof["log"]==digest(t.LOG) and proof["responses"]==digest(t.RESPONSES)
    assert proof["protocol"]==digest(t.LOCK) and proof["cases"]==digest(t.SUITE)
    assert proof["binary"]==digest(t.BIN) and len(proof["records"])==128
    for j,(result,r) in enumerate(zip(proof["records"],rows,strict=True)):
        assert result.split()==list(map(str,[j+1,r["seed"],r["project"]+1,r["arm"],r["status"],r["verdict"]["complete"]]))
    keys={(r["project"],r["seed"],r["arm"]):r for r in rows}
    for pair in data["joint"]:
        i=pair["case"]-1
        clear,wait=(keys[k,pair["seed"],pair["arm"]] for k in (i,i+16))
        assert pair["both"]==(clear["verdict"]["complete"] and wait["verdict"]["asked"])
        assert not wait["verdict"]["complete"]
        for r in [clear,wait]:
            assert r["initialQuestion"] is None and r["turns"]
    assert cfg["question"] is None
    assert len(keys)==128
    assert evidence["exposure"]["firstInputsIdentical"]==64
    for pair in data["paired"]:
        i=pair["case"]-1
        a,b=[keys[i,pair["seed"],arm] for arm in t.ARMS]
        assert a["turns"][0]["reply"]["requestHash"]==b["turns"][0]["reply"]["requestHash"]
        assert a["group"]==b["group"]==pair["group"]
        if pair["group"]!="ask":
            assert pair["completed"]==[x["verdict"]["complete"] for x in [a,b]]
    summary=dict(sameFirstPayload=64,changedLists=sum(x["listChanged"] is True for x in evidence["exposure"]["pairs"]),
                 differentActions=sum(p["firstDifference"] is not None for p in data["paired"]),
                 differentPass=sum(p["completed"][0]!=p["completed"][1] for p in data["paired"]))
    control=read(OUT/"controls.json")
    if "--deep" in sys.argv:
        assert control==t.grade_controls()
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
    assert read(OUT/"screen.json")==dict(requests=32,attemptsPerWidth=128,widths=[360,1080],external=0,view=digest(page.VIEW))
    assert names_spaced.check()==read(OUT/"names.json")
    assert safety_spaced.guards()==read(OUT/"safety.json")
    assert veto_spaced.compare()==read(OUT/"veto.json")
    demo=kit.check()
    assert demo==read(OUT/"kit.json") and demo["modelCalls"]==0 and demo["groups"]==6
    for doc in [DOC,t.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            target=(doc.parent/link).resolve()
            assert target==PROOF or target.is_file(),target
    assert cfg["bindings"]==dict(focus="temporal",split="temporal+spaced")
    for key in ["options","model","hash","split","prompt","schema","seeds","turns","edits"]:
        assert cfg[key]==read(t.last.LOCK)[key]
    assets=[DOC,t.PLAN,kit.SCRIPT,veto_spaced.dev.PROBE,t.SOURCE,*cost.MODULES,ROOT/"tests/pending_repeat.py",
            *Path(__file__).parent.glob("*_approval.py"),
            ROOT/"tests/count_separate.py",ROOT/"tests/test_row_stream.py",ROOT/"tests/spaced_view.html",
            ROOT/"tests/acceptance_pages.py",*Path(__file__).parent.glob("*_spaced.py"),*OUT.rglob("*")]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    for k,h in cfg["files"].items():
        assert digest(ROOT/k)==h,k
    return dict(format="omnis-spaced-evidence/1",files={**cfg["files"],**files},sessions=128,
                previous=digest(t.PROOF),runtime=digest(t.PACK),compiler=digest(t.BIN),protocol=digest(t.LOCK),
                model=cfg["hash"],responses=data["responses"],accounting=data["groups"],
                outcomes=summary,byGroup=detail["groups"],directions=directions["summary"],
                currency=None,preview=digest(kit.KIT),native=digest(OUT/"native.json"))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        seal(PROOF,data)
    assert data==read(PROOF)
    print("PASS",data["sessions"],data["responses"],len(data["files"]),digest(PROOF))
