"""No fresh model calls. Rebuild previous applications and replay all five routes."""
from trial_equivalence import *
import regress_equivalence as regression
import check_equivalence as checks
import projects_equivalence as projects_data
import requests_equivalence as requests
import audit_equivalence as audit
import post_equivalence as guarded
import map_equivalence as screen
from verify_portable import hashes
from pypdf import PdfReader
VER=OUT/"verification.json"
DOC=PLAN.with_name("EQUIVALENCE.md")
def validate():
    prior=previous()
    assert regression.audit()==39
    expected=read(prev.old.OUT/"compatibility.json")
    assert read(OUT/"compatibility.json")==dict(expected,binary=digest(EXE))
    regression.goals()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as work:
        assert checks.test(Path(work))==read(OUT/"checks.json")
    print("PASS native comparison, permissions, stale revisions and compatibility",flush=True)
    assert projects_data.create()==read(PROJECTS)
    assert requests.data()==read(SUITE)
    print("PASS project and request regeneration",flush=True)
    assert run()==read(OUT/"trial.json")
    assert audit.audit()==read(OUT/"audit.json")
    print("PASS episode replay, independent audit and matching of inputs",flush=True)
    assert guarded.test()==read(OUT/"guard.json")
    print("PASS post hoc guard replay",flush=True)
    return prior
def finish(prior):
    import package_equivalence as kit
    h=digest(screen.PAGE)
    assert screen.render()==screen.PAGE.read_bytes()
    assert read(OUT/("screen-"+h[:10]+".json"))==dict(page=h,episodes=115,widths=[360,1080],external=0)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
        assert kit.inspect(Path(w))==read(OUT/"package.json")
    trial=read(OUT/"trial.json");a=read(OUT/"audit.json")
    pages=[p.extract_text()for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and "27"in pages[1]
    for s in trial["summary"]["open"].values():
        for item in (f'{s["success"]}/{s["tasks"]}',f'{s["perSuccess"]["ms"]/1000:.2f}'):
            assert item in pages[0]and item in DOC.read_text("utf8"),item
    for path in (DOC,PLAN,DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-100")[0]
        assert "2-3-1-101"in s
        for link in re.findall(r"\]\((.*?)\)",s):
            p=(path.parent/link).resolve()
            assert p==VER or p.is_file(),p
    src=[*(ROOT/k for k in prior["sourceSha256"]),*(ROOT/k for k in protocol()["files"]),
         *(ROOT/"tests").glob("*equivalence*.py"),TOOLS/"omnis_checked_alternatives.py",DOC,kit.PDF,
         ROOT/"tmp/pdfs/review_equivalence.py",screen.TEMPLATE,screen.STYLE]
    return dict(format="omnis-equivalence-verification/1",previous=digest(PREVIOUS),suites=39,
        binary=digest(EXE),image=digest(IMAGE),episodes=trial["episodes"],calls=a["calls"],stages=a["events"],
        pairGroups=a["groups"],heldOut=digest(SUITE),postHoc=digest(OUT/"guard.json"),archive=digest(kit.ZIP),
        sourceSha256=hashes(ROOT,src),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]))
if __name__=="__main__":
    assert __debug__
    result=finish(validate())
    if "--record"in sys.argv:save("verification",result)
    assert result==read(VER)
    print("PASS",digest(VER),len(result["sourceSha256"]),len(result["outputSha256"]))
