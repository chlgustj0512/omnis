"""Re-evaluate the evidence, preserving prior bytes. No new model calls."""
from trial_quantities import *
import regress_quantities as regression
import check_quantities as checks
import requests_quantities as requests
import audit_quantities as audit
import replay_quantities as cross
import map_quantities as screen
import package_quantities as kit
from verify_portable import hashes
from pypdf import PdfReader
DOC=PLAN.with_name("QUANTITIES.md")
VER=OUT/"verification.json"

def controls():
    # An actual opposite-side change must fail the old oracle despite a
    # buildable package and correct combined totals on all held-out inputs.
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        w=Path(d);p=w/"control"
        c=counterexample(p)
        n=c["amount"]
        assert c["side"]==0
        c["request"]=c["request"].replace("보관","운송")
        r=episode(p,w,c,"units","dev",None)
        check=r["check"]
        assert check["saved"]and not check["scopeOK"]and not check["complete"]
        observed=check["observed"]
        totals=[]
        for j,(x,y)in enumerate(INPUTS):
            actual=observed[j]+observed[j+len(INPUTS)]
            assert actual==sum(prev.expected(c,i,x,y)for i in (0,1))
            totals.append(actual)
        return dict(equalTotals=totals,correctScope=False,complete=check["complete"],oldAmount=n)
def replay():
    previous()
    assert read(SUITE)==requests.data()
    assert run()==read(OUT/"trial.json")
    assert audit.audit()==read(OUT/"audit.json")
    assert cross.crossover()==read(OUT/"crossover.json")
    print("PASS original schedules, all independent checks and answer crossover")
def validate():
    prior=previous()
    assert regression.audit()==39
    expected=read(last.OUT/"compatibility.json")
    assert read(OUT/"compatibility.json")==dict(expected,binary=digest(EXE))
    regression.goals()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as work:
        r=checks.test(Path(work))
        r["equivalence"]=checks.old(Path(work))
        assert r==read(OUT/"checks.json")
    print("PASS interpreter and prior compatibility",flush=True)
    replay()
    return prior
def finish(prior):
    cfg,cs=inspect_suite()
    assert requests.data()==read(SUITE)
    assert audit.audit()==read(OUT/"audit.json")
    assert report(audit.lines(LOG),cfg,cs)==read(OUT/"trial.json")
    crossdata=read(OUT/"crossover.json")
    assert crossdata["log"]==digest(LOG)and len(crossdata["checks"])==80
    h=digest(screen.PAGE)
    assert screen.render()==screen.PAGE.read_bytes()
    assert read(OUT/("screen-"+h[:10]+".json"))==dict(page=h,episodes=120,widths=[360,1080],external=0)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
        assert kit.inspect(Path(w))==read(OUT/"package.json")
    trial=read(OUT/"trial.json");a=read(OUT/"audit.json")
    pages=[p.extract_text()for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and "상자"in pages[1]
    for s in trial["summary"]["open"].values():
        for item in (f'{s["success"]}/{s["tasks"]}',f'{s["perSuccess"]["ms"]/1000:.2f}'if s["success"]else "산출 불가"):
            assert item in pages[0]and item in DOC.read_text("utf8"),item
    for path in (DOC,PLAN,DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-101")[0]
        assert "2-3-1-102"in s
        for link in re.findall(r"\]\((.*?)\)",s):
            p=(path.parent/link).resolve()
            assert p==VER or p.is_file(),p
    src=[*(ROOT/k for k in prior["sourceSha256"]),*(ROOT/k for k in protocol()["files"]),
         *(ROOT/"tests").glob("*quantities*.py"),DOC,kit.PDF,ROOT/"tmp/pdfs/review_quantities.py",screen.TEMPLATE,screen.STYLE]
    return dict(format="omnis-quantities-verification/1",previous=digest(PREVIOUS),suites=39,
        binary=digest(EXE),image=digest(IMAGE),engine=digest(EXE.parent/"quantities.obc"),
        episodes=trial["episodes"],calls=a["calls"],stages=a["events"],wrongSideControl=controls(),
        pairGroups=a["groups"],heldOut=digest(SUITE),postHoc=digest(OUT/"crossover.json"),archive=digest(kit.ZIP),
        sourceSha256=hashes(ROOT,src),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]))
if __name__=="__main__":
    assert __debug__
    if "--control"in sys.argv:print(controls());sys.exit()
    if "--replay"in sys.argv:replay();sys.exit()
    result=finish(previous()if "--finish"in sys.argv else validate())
    if "--record"in sys.argv:driver.sealed(VER,result)
    assert result==read(VER)
    print("PASS",digest(VER),len(result["sourceSha256"]),len(result["outputSha256"]))
