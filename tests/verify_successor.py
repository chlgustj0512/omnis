"""Validate registered inputs, the old compiler, counterexamples and distributed files."""
from trial_successor import *
import audit_successor as audit_log
import check_successor as checks
import regress_successor as regression
import legacy_successor as legacy
import package_successor as kit
import map_successor as screen
from verify_portable import hashes
from pypdf import PdfReader
DOC=PLAN.with_name("SUCCESSOR.md")
VER=OUT/"verification.json"
def validate():
    parent=earlier()
    assert regression.audit()==39
    assert read(OUT/"compatibility.json")==dict(read(prev.OUT/"compatibility.json"),binary=digest(EXE))
    assert read(OUT/"legacy.json")==dict(binary=digest(EXE),controls=digest(prev.OUT/"checks.json"),motion=digest(prev.OUT/"motion.json"))
    assert audit()==read(OUT/"trial.json")
    log=read(OUT/"audit.json")
    assert audit_log.recount()=={k:v for k,v in log.items()if k!="control"}
    assert log["control"]["built"] and not log["control"]["complete"]
    assert screen.render()==screen.PAGE.read_bytes()
    h=digest(screen.PAGE)
    assert read(OUT/("screen-"+h[:10]+".json"))==dict(page=h,episodes=40,widths=[360,1080],external=0)
    assert read(OUT/"package.json")["archive"]==digest(kit.ZIP)
    pages=[p.extract_text() for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and "검토값" in pages[1]
    for arm in read(OUT/"trial.json")["summary"]["open"].values():
        for item in (f'{arm["success"]}/16',f'{arm["perSuccess"]["includingSetupMs"]/1000:.2f}'):
            assert item in pages[0] and item in DOC.read_text("utf8"),item
    for path in (DOC,PLAN,DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-103")[0]
        assert "2-3-1-104" in s
        for link in re.findall(r"\]\((.*?)\)",s):
            p=(path.parent/link).resolve()
            assert p==VER or p.is_file(),p
    src=[*(ROOT/k for k in parent["sourceSha256"]),*(ROOT/k for k in protocol()["files"]),
         *(ROOT/"tests").glob("*successor*.py"),DOC,kit.PDF,ROOT/"tmp/pdfs/review_successor.py",screen.TEMPLATE,screen.STYLE]
    return dict(format="omnis-successor-verification/1",previous=digest(OLD),suites=39,binary=digest(EXE),
        protocol=digest(LOCK),cases=digest(SUITE),episodes=log["episodes"],saved=log["saved"],modelCalls=0,
        acceptedPerArm={a:s["success"] for a,s in read(OUT/"trial.json")["summary"]["open"].items()},
        control=log["control"],archive=digest(kit.ZIP),sourceSha256=hashes(ROOT,src),
        outputSha256=hashes(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=VER]))
def deep():
    regression.goals()
    print("PASS goals",flush=True)
    assert legacy.run()==read(OUT/"legacy.json")
    print("PASS legacy",flush=True)
    assert checks.tests()==read(OUT/"checks.json")
    print("PASS two-stage saves, drift and refusals",flush=True)
    assert audit_log.check()==read(OUT/"audit.json")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
        assert kit.inspect(Path(w))==read(OUT/"package.json")
    print("PASS independent scope test and unpacked kit",flush=True)
if __name__=="__main__":
    assert __debug__
    if "--deep" in sys.argv:deep()
    result=validate()
    if "--record" in sys.argv:driver.sealed(VER,result)
    assert result==read(VER)
    print("PASS",digest(VER),len(result["sourceSha256"]),len(result["outputSha256"]),result["acceptedPerArm"])
