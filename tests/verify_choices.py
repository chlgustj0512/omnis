"""Re-evaluate the evidence, preserving prior bytes. No new model calls."""
from trial_choices import *
import regress_choices as regression
import check_choices as checks
import requests_choices as requests
import audit_choices as audit
import projects_choices as registration
import map_choices as screen
import package_choices as kit
from verify_portable import hashes
from pypdf import PdfReader
DOC=PLAN.with_name("CHOICES.md")
VER=OUT/"verification.json"

def controls():
    # An actual opposite-side change must fail the old oracle despite a
    # buildable package and correct combined totals on all held-out inputs.
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        w=Path(d);p=w/"control"
        c=build(p,example())
        n=c["amount"]
        c.update(request=DEV[0].replace("급속","완속"),side=0,index=1,new=33,group="open",question=None)
        r=episode(p,w,c,"search","dev",None)
        check=r["check"]
        assert check["saved"]and not check["scopeOK"]and not check["complete"]
        observed=check["observed"]
        totals=[]
        for j,(x,y)in enumerate(INPUTS):
            actual=observed[j]+observed[j+len(INPUTS)]
            assert actual==sum(expected(c,i,x,y)for i in (0,1))
            totals.append(actual)
        return dict(equalTotals=totals,correctScope=False,complete=check["complete"],oldAmount=n)
def replay():
    previous()
    assert read(SUITE)==requests.data()
    assert run()==read(OUT/"trial.json")
    assert audit.audit()==read(OUT/"audit.json")
    assert registration.configs()==[{k:v for k,v in c.items()if k not in ("files","setup")} for c in read(PROJECTS)["projects"]]
    print("PASS original schedules, contracts, prior model replies and generator")
def validate():
    prior=previous()
    assert regression.audit()==39
    expected=read(earlier.OUT/"compatibility.json")
    assert read(OUT/"compatibility.json")==dict(expected,binary=digest(EXE))
    regression.goals()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as work:
        r=checks.test(Path(work))
        r["priorChecks"]=checks.legacy(Path(work))
        assert r==read(OUT/"checks.json")
    print("PASS interpreter and prior compatibility",flush=True)
    replay()
    return prior
def finish(prior):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        assert kit.motion.test(Path(d))==read(OUT/"motion.json")
    cfg,cs=inspect_suite()
    assert requests.data()==read(SUITE)
    assert audit.audit()==read(OUT/"audit.json")
    assert report(audit.lines(LOG),cfg,cs)==read(OUT/"trial.json")
    h=digest(screen.PAGE)
    assert screen.render()==screen.PAGE.read_bytes()
    assert read(OUT/("screen-"+h[:10]+".json"))==dict(page=h,episodes=132,widths=[360,1080],external=0)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
        assert kit.inspect(Path(w))==read(OUT/"package.json")
    trial=read(OUT/"trial.json");a=read(OUT/"audit.json")
    pages=[p.extract_text()for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and "단위"in pages[1]
    for s in trial["summary"]["open"].values():
        for item in (f'{s["success"]}/{s["tasks"]}',f'{s["perSuccess"]["ms"]/1000:.2f}'if s["success"]else "산출 불가"):
            assert item in pages[0]and item in DOC.read_text("utf8"),item
    for path in (DOC,PLAN,DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-102")[0]
        assert "2-3-1-103"in s
        for link in re.findall(r"\]\((.*?)\)",s):
            p=(path.parent/link).resolve()
            assert p==VER or p.is_file(),p
    src=[*(ROOT/k for k in prior["sourceSha256"]),*(ROOT/k for k in protocol()["files"]),
         *(ROOT/"tests").glob("*choices*.py"),DOC,kit.PDF,ROOT/"tests/check_motion_units.py",ROOT/"tmp/pdfs/review_choices.py",screen.TEMPLATE,screen.STYLE]
    return dict(format="omnis-choices-verification/1",previous=digest(PREVIOUS),suites=39,
        binary=digest(EXE),image=digest(IMAGE),engine=digest(EXE.parent/"quantities.obc"),
        episodes=trial["episodes"],calls=a["calls"],stages=a["events"],wrongSideControl=controls(),
        pairGroups=a["groups"],heldOut=digest(SUITE),approvalCode=digest(ARBITER),archive=digest(kit.ZIP),
        sourceSha256=hashes(ROOT,src),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]))
if __name__=="__main__":
    assert __debug__
    if "--control"in sys.argv:print(controls());sys.exit()
    if "--replay"in sys.argv:replay();sys.exit()
    result=finish(previous()if "--finish"in sys.argv else validate())
    if "--record"in sys.argv:driver.sealed(VER,result)
    assert result==read(VER)
    print("PASS",digest(VER),len(result["sourceSha256"]),len(result["outputSha256"]))
