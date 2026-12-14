"""Verify exactly what was built, run and reported. --deep replays without inference."""
from pathlib import Path
from fractions import Fraction
import sys,re,json,subprocess
from tempfile import TemporaryDirectory
import trial_scalar as t
from trial_scalar import ROOT,OUT,EXE,read,digest,lines,seal
import count_scalar,inspect_scalar,regress_scalar,package_scalar,page_scalar,review_scalar

DOC=ROOT/"docs/implementation/AI-EDIT-138.md"
GUIDE=ROOT/"docs/implementation/SCALAR-EDIT.md"
PROOF=OUT/"verification.json"

def tutorial():
    blocks=re.findall(r"""\x60{3}powershell\n(.*?)\x60{3}""",GUIDE.read_text("utf8"),re.S)
    assert len(blocks)==2
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        home=Path(tmp)
        for p in (EXE,t.DEMO):(home/p.name).write_bytes(p.read_bytes())
        run=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-Command","\n".join(blocks)],
                            cwd=home,capture_output=True,timeout=40)
        assert not run.returncode and not run.stderr,run.stderr.decode()[:450]
        assert run.stdout.decode().strip().endswith("[참, 거짓]")
        assert digest(home/t.DEMO.name)==digest(t.DEMO)
    return True

def verify(deep):
    cfg,projects,cases,overlap=t.inspect()
    assert read(t.OUT/"overlap.json")==overlap
    old=read(t.PROOF)
    for name,h in old["files"].items():assert digest(ROOT/name)==h,name
    base=ROOT/"build/values138clean"
    stages=ROOT/"build/values138"
    meta=read(base/"rebuild.json")
    dest=read(OUT/"rebuild.json")
    assert meta["verified"]["omnis.exe"]==dest["host"]==digest(t.HOST)
    for k,d in enumerate(("first","second")):
        for name,h in meta["verified"].items():assert digest(base/d/name)==h,name
        assert digest(stages/d/"omnis.exe")==dest["compiler"][k].lower()==digest(EXE)
    assert dest["rule"].lower()==digest(ROOT/"src/values/scalar.inc")
    assert read(OUT/"replay.json")==dict(log=digest(t.LOG),responses=digest(t.RESPONSES),
        cases=digest(t.SUITE),sessions=56,modelCalls=0,originalTime=True)
    controls=read(OUT/"controls.json")
    assert controls["counts"]==dict(valid=14,wrongTarget=16,wrongScope=2)
    if deep:
        assert t.controls()==controls
        t.play(False)
    assert regress_scalar.execute_regressions()==read(OUT/"regression.json")
    assert package_scalar.check()==read(OUT/"kit.json")
    assert tutorial()
    assert review_scalar.check()==read(OUT/'review.json')
    scores=count_scalar.report()
    assert scores==read(OUT/"scores.json")
    assert inspect_scalar.breakdown()==read(OUT/"diagnosis.json")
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
    assert page_scalar.VIEW.read_bytes()==page_scalar.render()
    assert read(OUT/"screen.json")==dict(view=digest(page_scalar.VIEW),widths=[360,1080],requests=14,
                                        attemptsPerWidth=56,external=0)
    for doc in [DOC,GUIDE,t.PLAN]:
        for url in re.findall(r"\]\(([^)]*)\)",doc.read_text("utf8")):
            target=(doc.parent/url).resolve()
            assert target==PROOF or target.is_file(),target
    assets=[*OUT.rglob("*"),*t.HERE.glob("*_scalar.py"),t.DATA,package_scalar.SCRIPT,page_scalar.TEMPLATE,
            DOC,GUIDE,review_scalar.RULE,ROOT/'src/tools/value_review.py',base/"rebuild.json",stages/"rebuild.json",t.last.prev.OUT/count_scalar.cost.IMAGE.name,
            *count_scalar.cost.MODULES]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    return dict(format="omnis-values-verification/1",previous=digest(t.PROOF),previousFiles=len(old["files"]),
                protocol=digest(t.LOCK),compiler=digest(EXE),verifiedPerBaseGeneration=len(meta["verified"]),
                model=cfg["hash"],sessions=56,receipts=scores["receipts"],exact=scores["native"],
                groups=scores["groups"],controls=controls["counts"],files={**cfg["files"],**files})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=verify("--deep" in sys.argv)
    if "--record" in sys.argv and not PROOF.exists():seal(PROOF,doc)
    assert doc==read(PROOF)
    print("PASS",doc["sessions"],doc["receipts"],len(doc["files"]),digest(PROOF))
