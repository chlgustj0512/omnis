"""Regenerate the programs, replay real replies and certify the read-only distribution."""
from trial_intent import *
import projects_intent as material
import requests_intent as requests
import check_intent as controls_test
import audit_intent as accounting
import ceiling_intent as ceiling
import package_intent as package
import map_intent as screen
from verify_portable import hashes
from pypdf import PdfReader
import regress_goals as regression

VER=OUT/"verification.json"
DOC=PLAN.with_name("INTENT.md")

def validate():
    prev=previous()
    assert regression.audit()==prev["regression"]==39
    assert read(SUITE)==requests.data()
    change=BASE/"preflight"
    archived=read(change/"cases.json")
    note=read(change/"note.json")
    assert note["original"]==digest(change/"cases.json")and note["current"]==digest(SUITE)
    assert archived["builder"]==note["builder"]==digest(change/"requests_intent.py")
    assert wire(archived["requests"]).replace("20점으로 높이자","20점으로 올리자")==wire(read(SUITE)["requests"])
    assert (change/"requests_intent.py").read_bytes().replace("20점으로 높이자".encode(),"20점으로 올리자".encode())==Path(requests.__file__).read_bytes()
    assert material.create()==read(PROJECTS)
    print("PASS inherited hashes, compatibility and fresh projects",flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        assert controls_test.tests(Path(d))==read(OUT/"checks.json")
    assert diagnostic.test()==read(OUT/"order.json")
    print("PASS controls, order pairs and independent alternatives",flush=True)
    assert run()==read(OUT/"trial.json")
    assert accounting.audit()==read(OUT/"audit.json")
    print("PASS replay, independent review of scope, cost and event sequence",flush=True)
    assert ceiling.check()==read(OUT/"ceiling.json")
    print("PASS post-hoc correct-target isolation",flush=True)
    return prev

def finish(prev):
    assert screen.PAGE.read_bytes()==screen.render()
    h=digest(screen.PAGE)
    assert read(OUT/("screen-"+h[:10]+".json"))==dict(page=h,episodes=90,widths=[360,1080],external=0)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        assert package.inspect(Path(d))==read(OUT/"package.json")
    pdf=[p.extract_text()for p in PdfReader(package.PDF).pages]
    assert len(pdf)==2 and "거리당"in pdf[1]
    audit=read(OUT/"audit.json");t=read(OUT/"trial.json")
    for s in [*t["summary"]["open"]["pool"].values(),t["direct"]["open"]]:
        for item in (f'{s["success"]}/{s["tasks"]}',f'{s["perSuccess"]["tokens"]:,.0f}',f'{s["perSuccess"]["ms"]/1000:.2f}'):
            assert item in pdf[0]and item in DOC.read_text("utf8"),item
    for path in (DOC,PLAN,DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-99")[0]
        assert "2-3-1-100"in s
        for link in re.findall(r"\]\((.*?)\)",s):
            p=(path.parent/link).resolve()
            assert p==VER or p.is_file(),p
    src=[*(ROOT/k for k in prev["sourceSha256"]),*(ROOT/k for k in protocol()["files"]),
         *(ROOT/"tests").glob("*intent*.py"),TOOLS/"omnis_review_intent.py",
         DOC,package.PDF,ROOT/"tmp/pdfs/review_intent.py",ROOT/"tmp/pdfs/review_selected_files.py",screen.TEMPLATE]
    return dict(format="omnis-intent-verification/1",previous=digest(PREVIOUS),regression=prev["regression"],
                executable=digest(EXE),image=digest(IMAGE),suite=digest(SUITE),log=digest(LOG),
                episodes=t["episodes"],direct=t["directEpisodes"],stages=audit["events"],groups=audit["groups"],
                order=len(accounting.lines(diagnostic.DIAG)),postHoc=read(OUT/"ceiling.json")["totals"],
                archive=digest(package.ZIP),sourceSha256=hashes(ROOT,src),
                outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]))
if __name__=="__main__":
    assert __debug__
    r=finish(validate())
    if "--record"in sys.argv:save("verification",r)
    assert read(VER)==r
    print("PASS",digest(VER),len(r["sourceSha256"]),len(r["outputSha256"]))
