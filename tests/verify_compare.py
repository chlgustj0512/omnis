"""Verify the frozen comparison using both build paths and an independent count."""
from fractions import Fraction
import re,sys
import trial_compare as t
from trial_compare import ROOT,OUT,read,digest,lines,seal
import count_compare,inspect_compare,test_compare,page_compare,native_compare as rev,clean_compare,scope_compare,kit_compare
import page_scalar
DOC=ROOT/"docs/implementation/AI-EDIT-140.md"
GUIDE=ROOT/"docs/implementation/COMPARE-REVISIONS.md"
PROOF=OUT/"verification.json"
EXE=rev.EXE

def verify(deep):
    cfg,projects,cases,overlap=t.inspect()
    assert read(OUT/"overlap.json")==overlap
    old=read(t.PROOF)
    for name,h in old["files"].items():assert digest(ROOT/name)==h,name
    base=ROOT/"build/values138clean"
    stages=ROOT/"build/compare140"
    meta=read(base/"rebuild.json")
    dest=read(OUT/"rebuild.json")
    assert dest==read(stages/"rebuild.json")
    assert meta["verified"]["omnis.exe"]==dest["host"]==digest(t.prev.prev.HOST)
    assert digest(rev.OLD)==old["compiler"]!=digest(EXE)
    assert digest(EXE)==digest(stages/"omnis.exe")
    for k,d in enumerate(("first","second")):
        for name,h in meta["verified"].items():assert digest(base/d/name)==h,name
        assert digest(stages/d/"omnis.exe")==dest["compiler"][k].lower()==digest(EXE)
    assert dest["rule"].lower()==digest(ROOT/"src/values/scalar.inc")
    assert dest["revision"].lower()==digest(ROOT/"src/values/revision.inc")
    assert dest["comparison"].lower()==digest(ROOT/"src/values/compare.inc")
    clean=read(OUT/"clean.json")
    archive=clean_compare.archive()
    assert clean["archive"]==archive["archive"] and clean["sources"]==len(archive["sources"])
    assert clean["checkedPerGeneration"]==92 and clean["emptyCache"] and not clean["priorExecutableCount"]
    assert clean["compiler"]==digest(EXE) and clean["zigSha256"]==digest(clean_compare.base.ZIG)
    assert read(OUT/"replay.json")==dict(log=digest(t.LOG),responses=digest(t.RESPONSES),
        cases=digest(t.SUITE),sessions=56,modelCalls=0,originalTime=True)
    controls=read(OUT/"controls.json")
    assert controls["counts"]==dict(valid=14,wrongTarget=16,wrongScope=2)
    assert controls["shared"]==[i+1 for i,c in enumerate(cases) if c["group"]!="ask"]
    assert test_compare.check()==read(OUT/"precheck.json")
    if deep:
        assert t.controls()==controls
        t.play(False)
    assert rev.check()==read(OUT/"native.json")
    assert rev.legacy()==read(OUT/"regression.json")
    assert kit_compare.check()==read(OUT/"kit.json")
    scores=count_compare.report()
    assert scores==read(OUT/"scores.json")
    assert scope_compare.check()==read(OUT/"scope.json")
    assert inspect_compare.breakdown()==read(OUT/"diagnosis.json")
    assert len(scores["sessions"])==56 and scores["receipts"]==len(lines(t.RESPONSES))
    for group,summary in scores["groups"].items():
        for arm,rec in summary["arms"].items():
            rows=[r for r in lines(t.LOG) if r["group"]==group and r["arm"]==arm]
            def passes(row):
                v=row["verdict"]
                return v["asked"] and not v["saved"] if group=="ask" else v["behavior"] and v["scope"] and v["saved"]
            done=sum(map(passes,rows))
            assert rec["done"]==done and rec["count"]==len(rows)==2*cfg["groups"][group]
            assert (rec["perSuccess"] is None)==(done==0)
            assert rec["wrong"]==sum(row["verdict"]["saved"] and not passes(row) for row in rows)
            for key,field in [("input","건당입력"),("output","건당출력"),("tools","건당도구"),("ms","건당초")]:
                total=sum(Fraction(str(row["stats"][key])) for row in rows)
                failed=sum(Fraction(str(row["stats"][key])) for row in rows if not passes(row))
                assert total==Fraction(str(rec["totals"][key])) and failed==Fraction(str(rec["failed"][key]))
                ratio=scores["native"][group][arm][field]
                if done:assert Fraction(ratio)==total/done/(1000 if key=="ms" else 1)
                else:assert ratio is None
    for arm in t.ARMS:
        group=read(OUT/"scope.json")["groups"]["open"][arm]
        summary=scores["groups"]["open"]["arms"][arm]
        assert group["saved"]==summary["done"]+summary["wrong"]
        assert group["correctPassed"]+group["correctHeld"]==summary["done"]
        assert group["wrongHeld"]+group["wrongPassed"]==summary["wrong"]
    assert page_compare.VIEW.read_bytes()==page_compare.render()
    assert read(OUT/"screen.json")==dict(view=digest(page_compare.VIEW),widths=[360,1080],requests=14,
                                        attemptsPerWidth=56,external=0)
    for doc in [DOC,GUIDE,t.PLAN]:
        for url in re.findall(r"\]\(([^)]*)\)",doc.read_text("utf8")):
            target=(doc.parent/url).resolve()
            assert target==PROOF or target.is_file(),target
    assets=[*OUT.rglob("*"),*t.HERE.glob("*_compare.py"),t.DATA,kit_compare.SCRIPT,scope_compare.RULE,
            page_scalar.TEMPLATE,DOC,GUIDE,ROOT/"build-revision.ps1",ROOT/"src/values/revision.inc",
            *rev.EXAMPLES,t.HERE/"clean_pages.py",t.HERE/"build_pages.py",base/"rebuild.json",stages/"rebuild.json",stages/"first/compiler.c",
            stages/"second/compiler.c",t.prev.prev.last.prev.OUT/count_compare.cost.IMAGE.name,
            *count_compare.cost.MODULES]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    return dict(format="omnis-compare-verification/1",previous=digest(t.PROOF),previousFiles=len(old["files"]),
                protocol=digest(t.LOCK),compiler=digest(EXE),trialCompiler=digest(t.EXE),
                verifiedPerBaseGeneration=len(meta["verified"]),model=cfg["hash"],sessions=56,
                receipts=scores["receipts"],exact=scores["native"],groups=scores["groups"],
                controls=dict(**controls["counts"],shared=len(controls["shared"])),files={**cfg["files"],**archive["sources"],**files})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=verify("--deep" in sys.argv)
    if "--record" in sys.argv and not PROOF.exists():seal(PROOF,doc)
    assert doc==read(PROOF)
    print("PASS",doc["sessions"],doc["receipts"],len(doc["files"]),digest(PROOF))
