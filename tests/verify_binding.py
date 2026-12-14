"""Verify frozen inputs, actual transcripts, independent cost calculations and portable artifacts."""
from pathlib import Path
from fractions import Fraction
import json,sys,re
import trial_binding as t
from trial_binding import OUT,ROOT,digest,seal,read,lines
import count_binding as score
import preview_binding as preview
import package_binding as kit
import page_binding as page
import text_binding as text
import test_binding as development
import contrast_binding as contrast

DOC=ROOT/"docs/implementation/AI-EDIT-137.md"
PROOF=OUT/"verification.json"

def verify():
    cfg,projects,cases,overlap=t.inspect()
    assert cfg==read(t.LOCK) and overlap==read(OUT/"overlap.json")
    last=read(t.prev.LOCK)
    for k in ("model","prompt","hash","options","turns","edits","seeds","schema","split","arms"):
        assert cfg[k]==last[k]
    assert len(set(map(t.shapes.layout,projects)))==16 and not overlap["repeatedLayouts"]
    assert t.binding.POLICY==digest(t.IMG)!=digest(t.prev.IMAGE)==t.prev.amount.POLICY
    controls=read(OUT/"controls.json")
    assert controls["modelCalls"]==0
    if "--deep" in sys.argv:
        assert t.controls()==controls
        t.play(False)
    assert len(controls["cases"])==controls["wrongRole"]==10
    for row in controls["cases"]:
        assert len(row["allowed"])==len(cases[row["case"]-1]["allow"])
        assert all(x["ok"] and x["behavior"] and x["scope"] for x in row["allowed"])
        assert not any(row["wrongRole"][k] for k in ("ok","behavior","scope"))
        if row["wrongSite"]:assert not row["wrongSite"]["ok"] and row["wrongSite"]["behavior"]
    assert read(OUT/"regression.json")==development.check()
    assert read(OUT/"replay.json")==dict(log=digest(t.LOG),responses=digest(t.RESPONSES),
        cases=digest(t.SUITE),sessions=64,modelCalls=0,originalTime=True)
    result=score.report()
    assert read(OUT/"scores.json")==result
    assert result["receipts"]==len(lines(t.RESPONSES))
    assert len(result["sessions"])==64 and len(result["matched"])==32
    for g,data in result["groups"].items():
        for arm,summary in data["arms"].items():
            batch=[v for v in lines(t.LOG) if v["group"]==g and v["arm"]==arm]
            assert len(batch)==summary["count"]==2*cfg["groups"][g]
            def ok(r):
                v=r["verdict"]
                return (v["asked"] and not v["saved"]) if g=="ask" else (
                    v["saved"] and v["scope"] and v["behavior"])
            successes=sum(ok(v) for v in batch)
            assert successes==summary["done"]
            assert (summary["perSuccess"] is None)==(not successes)
            for key,name in [("input","건당입력"),("output","건당출력"),("tools","건당도구"),("ms","건당초")]:
                def total(rows):return sum(Fraction(str(x["stats"][key])) for x in rows)
                amount=total(batch)
                assert amount==Fraction(str(summary["totals"][key]))
                assert total(x for x in batch if not ok(x))==Fraction(str(summary["failed"][key]))
                value=result["native"][g][arm][name]
                if successes:
                    assert amount/successes==Fraction(value)*(1000 if key=="ms" else 1)
                    assert abs(amount/successes-Fraction(str(summary["perSuccess"][key])))<=Fraction(1,20000)
                else:assert value is None
    assert len(contrast.check()["submitted"])==sum(bool(r["checks"]) for r in result["sessions"])
    assert read(OUT/"text.json")==text.check()
    assert read(OUT/"preview.json")==preview.check()
    assert read(OUT/"kit.json")==kit.check()
    assert page.VIEW.read_bytes()==page.render()
    assert read(OUT/"screen.json")==dict(view=digest(page.VIEW),widths=[360,1080],requests=16,attemptsPerWidth=64,external=0)
    for p in [DOC,t.PLAN]:
        for url in re.findall(r"\]\(([^)]*)\)",p.read_text("utf8")):
            target=(p.parent/url).resolve()
            assert target==PROOF or target.is_file(),target
    assets=[*OUT.rglob("*"),*t.HERE.glob("*_binding.py"),t.DATA,page.TEMPLATE,kit.SCRIPT,DOC,
            text.EXAMPLE,t.HERE/"package_approval.py",*score.cost.MODULES]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p!=PROOF and p.is_file()}
    for key,h in cfg["files"].items():assert digest(ROOT/key)==h
    return dict(format="omnis-binding-verification/1",previous=digest(t.PROOF),protocol=digest(t.LOCK),
                compiler=digest(t.BIN),model=cfg["hash"],receipts=result["receipts"],sessions=len(result["sessions"]),
                exact=result["native"],groups=result["groups"],controls=[controls[k] for k in ("allowed","wrongRole","contractTests")],
                changed=read(OUT/"build.json")["changed"],files={**cfg["files"],**files})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=verify()
    if "--record" in sys.argv and not PROOF.exists():seal(PROOF,doc)
    assert doc==read(PROOF)
    assert read(PROOF)["groups"]==read(OUT/"scores.json")["groups"]
    print("PASS",doc["sessions"],doc["receipts"],len(doc["files"]),digest(PROOF))
