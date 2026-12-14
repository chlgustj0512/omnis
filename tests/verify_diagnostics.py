"""Verify the frozen comparison using both build paths and an independent count."""
from fractions import Fraction
import re,sys
import trial_diagnostics as t
from trial_diagnostics import ROOT,OUT,read,digest,lines,seal
import corpus_diagnostics
import count_diagnostics,post_diagnostics,test_diagnostics,page_diagnostics,native_diagnostics as rev,clean_diagnostics,kit_diagnostics
import page_scalar,feedback_diagnostics,contrast_diagnostics
DOC=ROOT/"docs/implementation/AI-EDIT-143.md"
GUIDE=ROOT/"docs/implementation/DIAGNOSTICS.md"
PROOF=OUT/"verification.json"
EXE=rev.EXE

def verify(deep):
    cfg,projects,cases,overlap=t.inspect()
    assert read(OUT/"overlap.json")==overlap
    old=read(t.PROOF)
    for name,h in old["files"].items():assert digest(ROOT/name)==h,name
    base=ROOT/"build/values138clean"
    stages=ROOT/"build/diagnostics143"
    meta=read(base/"rebuild.json")
    dest=read(OUT/"rebuild.json")
    assert dest==read(stages/"rebuild.json")
    assert meta["verified"]["omnis.exe"]==dest["host"]==digest(t.prev.prev.prev.prev.prev.HOST)
    assert digest(rev.OLD)==old["compiler"]!=digest(EXE)
    assert digest(EXE)==digest(stages/"omnis.exe")
    for k,d in enumerate(("first","second")):
        for name,h in meta["verified"].items():assert digest(base/d/name)==h,name
        assert digest(stages/d/"omnis.exe")==dest["compiler"][k].lower()==digest(EXE)
    assert dest["rule"].lower()==digest(ROOT/"src/values/scalar.inc")
    assert dest["revision"].lower()==digest(ROOT/"src/values/revision.inc")
    assert dest["comparison"].lower()==digest(ROOT/"src/values/compare.inc")
    assert dest["examples"].lower()==digest(ROOT/"src/values/examples.inc")
    assert dest["scope"]==digest(t.prev.prev.prev.OUT/"관찰범위.obc")
    for name in ("first","second"):
        assert digest(stages/name/"scope.obc")==dest["scope"]
    clean=read(OUT/"clean.json")
    archive=clean_diagnostics.archive()
    assert clean["archive"]==archive["archive"] and clean["sources"]==len(archive["sources"])
    assert clean["checkedPerGeneration"]==92 and clean["emptyCache"] and not clean["priorExecutableCount"]
    assert clean["compiler"]==digest(EXE) and clean["zigSha256"]==digest(clean_diagnostics.base.ZIG)
    assert read(OUT/"replay.json")==dict(log=digest(t.LOG),responses=digest(t.RESPONSES),
        cases=digest(t.SUITE),sessions=56,modelCalls=0,originalTime=True)
    controls=read(OUT/"controls.json")
    assert controls==dict(counts={"0":10,"-1":4,"wrong":8,"shared":8,"outside":2},suite=digest(t.SUITE),modelCalls=0,
        sites=[7+2*p["width"] for p in projects])
    assert test_diagnostics.check()==read(OUT/"precheck.json")
    if deep:
        assert t.controls()==controls
        t.play(False)
    assert rev.check()==read(OUT/"native.json")
    corpus=corpus_diagnostics.check()
    assert corpus==read(OUT/"corpus.json")
    for name,item in corpus["files"].items():assert digest(ROOT/name)==item["sha256"]
    assert rev.legacy()==read(OUT/"regression.json")
    assert kit_diagnostics.check()==read(OUT/"kit.json")
    scores=count_diagnostics.report()
    assert scores==read(OUT/"scores.json")
    assert post_diagnostics.breakdown()==read(OUT/"diagnosis.json")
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
    assert digest(ROOT/"src/values/roles.inc")==dest["roles"].lower()
    assert digest(ROOT/"src/values/diagnostic.inc")==dest["diagnostic"].lower()
    assert digest(ROOT/"src/values/diagnostic_state.h")==dest["state"].lower()
    assert overlap["previousSuites"]==52 and overlap["priorShapes"]==70
    import layouts_diagnostics
    for i,(code,p,c) in enumerate(layouts_diagnostics.make()):
        assert (t.BASE/str(i)/"app.omni").read_bytes()==code.encode()
        assert c==cases[i] and all(projects[i][k]==v for k,v in p.items())
    gates=post_diagnostics.gates()
    assert post_diagnostics.paired()==read(OUT/"paired.json")
    assert feedback_diagnostics.recover()==read(OUT/"diagnostics.json")
    assert contrast_diagnostics.check()==read(OUT/"contrast.json")
    assert gates==read(OUT/"false-positives.json")
    for group in gates:
        for arm,row in gates[group].items():
            measured=scores["groups"][group]["arms"][arm]
            assert row["passes"]["complete"]==measured["done"] and row["saved"]==measured["done"]+measured["wrong"]
    assert read(OUT/"precheck.json")["invalidEnvelope"]==20
    assert read(OUT/"regression.json")["priorRows"]==274
    for arm in t.ARMS:
        for group in cfg["groups"]:
            out=read(OUT/"diagnosis.json")["groups"][group][arm]["outcomes"]
            summary=scores["groups"][group]["arms"][arm]
            assert sum(out.values())==summary["count"]
            assert out.get("question" if group=="ask" else "complete",0)==summary["done"]
    assert page_diagnostics.VIEW.read_bytes()==page_diagnostics.render()
    assert read(OUT/"screen.json")==dict(view=digest(page_diagnostics.VIEW),widths=[360,1080],requests=14,
                                        attemptsPerWidth=56,external=0,mapChecks=28)
    for doc in [DOC,GUIDE,t.PLAN]:
        for url in re.findall(r"\]\(([^)]*)\)",doc.read_text("utf8")):
            target=(doc.parent/url).resolve()
            assert target==PROOF or target.is_file(),target
    assets=[*OUT.rglob("*"),*t.HERE.glob("*_diagnostics.py"),t.DATA,kit_diagnostics.SCRIPT,ROOT/"src/values/관찰범위.omni",
            page_scalar.TEMPLATE,t.prev.OUT/"전시요금.ons",DOC,GUIDE,ROOT/"build-revision.ps1",ROOT/"src/values/revision.inc",
            *rev.EXAMPLES,t.HERE/"clean_pages.py",t.HERE/"build_pages.py",base/"rebuild.json",stages/"rebuild.json",stages/"first/compiler.c",
            stages/"second/compiler.c",*(stages/k/f for k in ["first","second"] for f in ["omnis.exe","scope.obc","scope_rules.h","scalar.inc","argument_edits.inc"]),ROOT/"output/draft-0.23"/count_diagnostics.cost.IMAGE.name,
            *count_diagnostics.cost.MODULES]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    for source in [cfg["files"],archive["sources"],files]:
        for rel,h in source.items():assert digest(ROOT/rel)==h,rel
    return dict(format="omnis-diagnostics-verification/1",previous=digest(t.PROOF),previousFiles=len(old["files"]),
                protocol=digest(t.LOCK),compiler=digest(EXE),trialCompiler=digest(t.EXE),
                verifiedPerBaseGeneration=len(meta["verified"]),model=cfg["hash"],sessions=56,
                receipts=scores["receipts"],exact=scores["native"],groups=scores["groups"],
                controls=controls["counts"],files={**cfg["files"],**archive["sources"],**files})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=verify("--deep" in sys.argv)
    if "--record" in sys.argv and not PROOF.exists():seal(PROOF,doc)
    assert doc==read(PROOF)
    print("PASS",doc["sessions"],doc["receipts"],len(doc["files"]),digest(PROOF))
