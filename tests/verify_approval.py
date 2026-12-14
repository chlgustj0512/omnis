"""Reconstruct the paired accounting and the difference between holds and edits."""
from pathlib import Path
from collections import Counter
import sys,re
import trial_approval as t
from trial_approval import OUT,ROOT,read,digest,seal
import trace_approval,direction_approval,cost_approval
import page_approval as page
import package_approval as kit
import development_approval as development
import spacing_approval as spacing

PROOF=OUT/"verification.json"
DOC=ROOT/"docs/implementation/AI-EDIT-131.md"


def verify():
    cfg=t.protocol()
    assert cfg==read(t.LOCK)
    evidence=t.totals()
    for name,values in evidence.items():
        assert values==read(OUT/(name+".json")),name
    data=evidence["accounting"]
    detail=trace_approval.build()
    assert detail==read(OUT/"trace.json")
    directions=direction_approval.describe()
    assert directions==read(OUT/"direction.json")
    for g in ("open","located","ask"):
        checks=detail["groups"][g]
        initial=evidence["counterfactual"]["groups"][g]
        assert checks["counts"].get("early",0)==initial["stopped"]
        direct=(initial["stopped"] if g=="ask" else 0)-initial["originallySuccessful"]
        assert checks["deltaBeforeModel"]==direct
        assert evidence["acceptance"]["groups"][g]["deltaDone"]==direct+checks["deltaSameFirstRequest"]
    native=cost_approval.check()
    assert native==read(OUT/"native.json") and len(native["checks"]["refusals"])==10
    assert native["checks"]["noSuccess"]["건당초"] is None and native["stableNodes"]==602
    for rel,h in read(t.PACK)["sourceSha256"].items():
        assert digest(ROOT/rel)==h,rel
    for rel,h in read(t.PACK)["outputSha256"].items():
        assert digest(t.HOST/rel)==h,rel
    assert digest(t.LOCK)==read(t.BASE/"started.json")["protocol"] and t.BIN.is_file()
    assert read(t.BASE/"load.json")["model"]==cfg["hash"]
    assert cfg["host"]==digest(t.BIN)==read(t.PACK)["binary"]
    assert cfg["candidate"]==digest(t.kit.SOURCE)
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
    assert spacing.check()==read(OUT/"spacing.json")
    assert development.check()==read(OUT/"development.json")
    demo=kit.check()
    assert demo==read(OUT/"kit.json") and demo["modelCalls"]==0 and demo["groups"]==6
    for doc in [DOC,t.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            target=(doc.parent/link).resolve()
            assert target==PROOF or target.is_file(),target
    assert cfg["bindings"]==dict(focus="temporal",split="temporal+approval")
    for key in ["options","model","hash","split","prompt","schema","seeds","turns","edits"]:
        assert cfg[key]==read(t.last.LOCK)[key]
    assets=[DOC,t.PLAN,kit.SCRIPT,development.PROBE,spacing.SOURCE,*cost_approval.MODULES,ROOT/"tests/pending_repeat.py",
            ROOT/"tests/test_value_feedback.py",ROOT/"src/tools/clauses/value_feedback.py",
            ROOT/"tests/count_separate.py",ROOT/"tests/test_row_stream.py",ROOT/"tests/approval_view.html",
            ROOT/"tests/acceptance_pages.py",*Path(__file__).parent.glob("*_approval.py"),*OUT.rglob("*")]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    for k,h in cfg["files"].items():
        assert digest(ROOT/k)==h,k
    return dict(format="omnis-approval-evidence/1",files={**cfg["files"],**files},sessions=128,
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
