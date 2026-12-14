"""Check the original receipts, paired outcomes, both conditional paths and local kits."""
from pathlib import Path
from collections import Counter
import re,sys,json
import trial_draft as t
import wording_draft,actual_draft,cost_draft,controls_draft,stages_draft,challenge_draft,transfer_draft,test_amount
import test_draft,measure_draft as meter,preview_draft as preview
import package_draft as kit,page_draft as page
from trial_draft import ROOT,OUT,read,seal,digest

PROOF=OUT/"verification.json"
DOC=ROOT/"docs/implementation/AI-EDIT-136.md"

def audit_controls():
    checks=read(OUT/"controls.json")
    if "--deep" in sys.argv: assert checks==t.grade_controls()
    assert checks["modelCalls"]==0 and [x["case"] for x in checks["cases"]]==list(range(1,13))
    projects=read(t.PROJECTS)["projects"]
    cases=read(t.SUITE)["cases"]
    for example in checks["cases"]:
        n=example["case"]-1
        c,p=cases[n],projects[n]
        side=c["side"]
        expected=[p["names"][side]+"::"+p["branches"][side][j][0] for j in c["allow"]]
        assert [g["function"] for g in example["allowed"]]==expected
        wrong=example["wrongRole"]
        assert wrong["function"].split("::")[0]==p["names"][1-side]
        assert wrong["function"].split("::")[1] in [k.split("::")[1] for k in expected]
        assert not any(wrong[k] for k in ("ok","behavior","scope"))
        for good in example["allowed"]:
            assert all(good[k] for k in ("ok","behavior","scope"))
            assert len(good["jobs"])==3 and good["jobs"]==wrong["jobs"]
            assert len(good["samples"])==7 and good["samples"]!=wrong["samples"]
            for a,b in zip(good["samples"],wrong["samples"],strict=True):
                assert sum(a[0])==sum(b[0]) and a[1]==b[1]
        strict=example["wrongSite"]
        if len(expected)>1:
            assert strict["behavior"] and not strict["ok"] and not strict["scope"]
            assert strict["image"]==example["allowed"][0]["image"]
        else:assert strict is None
    assert checks["allowed"]==18 and checks["wrongRole"]==12 and checks["contractTests"]==6

def verify():
    cfg=t.protocol()
    assert cfg==read(t.LOCK)
    assert cfg["bindings"]==dict(focus="amount",split="amount+draft")
    assert cfg["rule"]==digest(t.gate.IMAGE) and cfg["host"]==digest(t.BIN)
    assert cfg["candidate"]==digest(t.SOURCE) and cfg["comparison"]==digest(t.IMAGE)==t.amount.POLICY
    for key in ("options","model","hash","split","prompt","schema","seeds","turns","edits"):
        assert cfg[key]==read(t.last.LOCK)[key]
    for name,h in read(t.PACK)["sourceSha256"].items():assert digest(ROOT/name)==h,name
    for name,h in read(t.PACK)["outputSha256"].items():assert digest(t.HOST/name)==h,name
    audit_controls()
    assert test_draft.check()==read(OUT/"regression.json")

    evidence=t.totals()
    total_costs=actual_draft.check()
    for name,v in evidence.items():assert read(OUT/(name+".json"))==v,name
    a=evidence["accounting"]
    assert len(a["sessions"])==128 and len(a["paired"])==len(a["joint"])==64
    assert len(t.lines(t.RESPONSES))==a["responses"]
    rows=t.lines(t.LOG)
    assert len(rows)==128
    replay=read(OUT/"replay.json")
    assert replay["binary"]==digest(t.BIN) and replay["protocol"]==digest(t.LOCK)
    assert replay["sessions"]==128 and replay["modelCalls"]==0 and replay["historicalTimesOnly"]
    assert replay["cases"]==digest(t.SUITE) and replay["log"]==digest(t.LOG)
    assert replay["responses"]==digest(t.RESPONSES)
    conditional=0
    for j,(line,r) in enumerate(zip(replay["records"],rows,strict=True)):
        v=r["verdict"]
        assert line.split()==list(map(str,[j+1,r["seed"],r["project"]+1,r["arm"],r["status"],v["complete"]]))
        if r["initialQuestion"]:
            assert r["initialQuestion"]==cfg["question"] and v["asked"]
            assert not any((r["commands"],r["turns"],v["saved"]))
        if v["saved"]:
            samples=v["observed"]["conditional"]
            project=read(t.PROJECTS)["projects"][r["project"]%16]
            assert len(samples)==6
            for n,flag,values in samples:
                actual=t.f.expected(project,*v["actual"],n)[0] if flag=="true" else [0,0]
                assert values==actual
                conditional+=1
    decisions=evidence["differences"]["pairs"]
    assert len(decisions)==64 and all(r["policy"]["code"]!=4 for r in rows)
    raw={(r["project"]+1,r["seed"],r["arm"],r["turn"]):r for r in t.lines(t.RESPONSES)}
    assert len(raw)==a["responses"]
    for p in decisions:
        def reply(arm,j):
            return raw[p["case"],p["seed"],arm,j]
        case=read(t.SUITE)["cases"][p["case"]-1]
        for arm,checks in enumerate(p["checks"]):
            for note in checks:
                q=case["steps"][0]["request"]
                result=test_amount.probe(q,note["old"],note["new"])
                assert dict(result,turn=note["turn"],old=note["old"],new=note["new"])==note
                assert p["saved"][arm]==(note["code"]==0)
                assert note["turn"]==sum(1 for k in raw if k[:3]==(p["case"],p["seed"],t.ARMS[arm]))
                if note["code"]!=8:
                    assert note["quotes"]["goal"]["value"]==case["new"]
                    if case["group"]=="ask":assert note["quotes"]["prior"]["value"]==case["expected"]
        for note in p["notes"]:
            j=note["turn"]-1
            record=reply("split",j)
            assert json.loads(record["reply"]["answer"])==dict(tool="list")
            if note["delivered"]:
                incoming=json.loads(reply("split",j+1)["messages"][-1]["content"])
                assert incoming["검토안"]==note["action"] and incoming["편집후보"][0]["함수"]==note["site"]
            if note["copied"]:assert note["delivered"]
        if p["matched"]:
            assert p["generated"]
            for j in range(p["notes"][0]["turn"]):
                x,y=[reply(arm,j) for arm in t.ARMS]
                assert x["messages"]==y["messages"] and x["reply"]["answer"]==y["reply"]["answer"]
    assert sum(bool(r["initialQuestion"]) for r in rows)==evidence["differences"]["preflight"]
    detail=meter.timeline()
    assert detail==read(OUT/"trace.json")
    for group,counts in detail["groups"].items():
        subset=[p for p in decisions if p["group"]==group and p["early"]]
        scores=evidence["acceptance"]["groups"][group]
        assert len(subset)==scores["arms"]["split"]["beforeModel"]==counts["counts"].get("early",0)
        assert len(subset)==scores["arms"]["focus"]["beforeModel"] and counts["deltaBeforeModel"]==0
        assert counts["matched"]["n"]+counts["unmatched"]["n"]==counts["generated"]["n"]
        assert counts["delivered"]["n"]+counts["unexposed"]["n"]==scores["attemptsPerArm"]
        for i,arm in enumerate(t.ARMS):
            for k,aKey in [("ok","done"),("wrong","wrong")]:
                assert sum(counts[name][k][i] for name in ("delivered","unexposed"))==scores["arms"][arm][aKey]
        assert scores["deltaDone"]==counts["deltaBeforeModel"]+counts["deltaSameFirstRequest"]
    assert stages_draft.report()==read(OUT/"stages.json")
    native,directions=meter.verify_costs()
    assert native==read(OUT/"native.json") and directions==read(OUT/"direction.json")
    assert native["checks"]["noSuccess"]["건당초"] is None and len(native["checks"]["refusals"])==10
    assert native["stableNodes"]==602
    assert digest(test_amount.PACKAGE)==read(t.last.OUT/"regression.json")["native"]["package"]
    assert preview.check()==read(OUT/"preview.json")
    challenge=challenge_draft.run(False)
    assert controls_draft.check()==read(controls_draft.PATH)
    transfer_draft.play(False)
    transfer=transfer_draft.report()
    assert transfer==read(transfer_draft.RESULT)
    cost_draft.check()
    wording_draft.probe()
    assert len(transfer["records"])==16 and len(challenge["attempts"])==12
    assert kit.check()==read(OUT/"kit.json")
    assert page.render()==page.VIEW.read_bytes()
    assert read(OUT/"screen.json")==dict(requests=32,attemptsPerWidth=128,widths=[360,1080],external=0,view=digest(page.VIEW))
    for doc in (DOC,t.PLAN):
        for link in re.findall(r"\]\(([^)]*)\)",doc.read_text("utf8")):
            target=(doc.parent/link).resolve()
            assert target==PROOF or target.is_file(),target
    extras=[DOC,preview.DEMO,preview.GUIDE,t.PLAN.with_name("DRAFT-TRANSFER.md"),t.last.PLAN,t.last.SOURCE,kit.SCRIPT,*meter.previous.cost.MODULES,
            ROOT/"tests/draft_view.html",ROOT/"tests/test_reach.py",ROOT/"tests/source_fixture.py",
            *[p for ext in ("*_draft.py","*_amount.py","*_retry.py","*_consent.py","*_spaced.py","*_approval.py") for p in t.HERE.glob(ext)],
            *OUT.rglob("*")]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in extras if p.is_file() and p!=PROOF}
    for key,h in cfg["files"].items():assert digest(ROOT/key)==h,key
    return dict(format="omnis-draft-evidence/1",previous=digest(t.PROOF),protocol=digest(t.LOCK),
                compiler=digest(t.BIN),runtime=digest(t.PACK),model=cfg["hash"],files={**cfg["files"],**files},
                sessions=len(rows),responses=a["responses"],verifiedConditionalRunsAfterSave=conditional,
                verdicts=detail["groups"],results=total_costs,policy=cfg["rule"],
                preview=digest(preview.KIT),native=digest(OUT/"native.json"),archive=digest(kit.KIT),amount=digest(test_amount.PACKAGE),
                transfer=transfer["arms"],challenge=challenge["groups"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    report=verify()
    assert report["results"]==read(actual_draft.PATH)
    if "--record" in sys.argv:seal(PROOF,report)
    assert read(PROOF)==report
    assert read(PROOF)["results"]==read(actual_draft.PATH)
    print("PASS",report["sessions"],report["responses"],report["verifiedConditionalRunsAfterSave"],len(report["files"]),digest(PROOF))
