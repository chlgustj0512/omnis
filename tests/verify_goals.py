"""Release evidence for the portable goal VM and the paired semantic-choice trial."""
from run_goals import *
from verify_portable import hashes
from pypdf import PdfReader
import check_goals as native
import regress_goals as regression
import audit_goals as audit
import diagnose_goals as diagnostic
import projects_goals as project_data
import requests_goals as instructions
import package_goals as kit
import check_goals_map as display

VER=OUT/"verification.json"
DOC=PLAN.with_name("GOALS.md")
def previous():
    assert digest(PRIOR_MANIFEST)=="fbaacbdb70b4ba692c558776952e55b9b9cd92c881848f783c612382ef8c6d0e"
    prev=read(PRIOR_MANIFEST)
    for root,category in ((ROOT,"sourceSha256"),(PRIOR_MANIFEST.parent,"outputSha256")):
        for name,h in prev[category].items():assert digest(root/name)==h,name
    assert set(prev["outputSha256"])=={p.relative_to(PRIOR_MANIFEST.parent).as_posix()
            for p in PRIOR_MANIFEST.parent.rglob("*")if p.is_file()and p!=PRIOR_MANIFEST}
    assert digest(EXE)==digest(OUT/"omnis.exe")
    assert read(OUT/"compatibility.json")==dict(binary=digest(EXE),suites=regression.audit(),
            probes=digest(regression.probes.OUT/"proof.json"),units=digest(regression.units.OUT/"checks.json"))
    assert regression.audit()==39
    return prev

def validate():
    prior=previous()
    assert read(BASE/"launch.json")==launch()
    assert read(SUITE)==instructions.data()
    print("PASS previous manifest, 39 suites, frozen trial inputs",flush=True)
    project_data.create()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        folder=Path(d)
        assert native.tests(folder)==read(OUT/"proof.json")
    print("PASS rebuild, search, approval, state, effects and limits",flush=True)
    assert run_trial()==read(OUT/"trial.json")
    assert audit.calculate()==read(OUT/"audit.json")
    print("PASS replay, independent reconstruction, event and cost audit",flush=True)
    # Recorded diagnostic replies retain both the raw label and the translated
    # position. Feed the model's actual label into the adapter on replay.
    original=diagnostic.explain
    def labelled(p,w,c,arm,model,respond):
        def raw(*args):
            reply=respond(*args)
            return dict(reply,answer=reply["rawAnswer"])
        return original(p,w,c,arm,model,raw)
    with patch.object(diagnostic,"explain",labelled):
        assert diagnostic.rerun()==read(OUT/"diagnostic.json")
    print("PASS post-hoc answer replay",flush=True)
    return prior

def finish(prior):
    audit_record=read(OUT/"audit.json")
    trial=read(OUT/"trial.json")
    assert display.render()==display.PAGE.read_bytes()
    h=digest(display.PAGE)
    assert read(OUT/("screen-"+h[:10]+".json"))==dict(page=h,episodes=48,widths=[360,1080],external=0)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
        assert kit.inspect(Path(w))==read(OUT/"package.json")
    pages=[p.extract_text()for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and all(s in pages[1]for s in ("288원","128점"))
    doc=DOC.read_text("utf8")
    for stat in trial["summary"]["open"]["pool"].values():
        for item in (f'{stat["success"]}/{stat["tasks"]}',f'{stat["perSuccess"]["tokens"]:.2f}'if stat["success"]else "산출 불가"):
            assert item in doc and item in pages[0],item
    for path in (DOC,PLAN,DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-98")[0]
        assert "2-3-1-99"in s
        for link in re.findall(r"\]\((.*?)\)",s):
            p=(path.parent/link).resolve()
            assert p==VER or p.is_file(),p
    src=[*(ROOT/k for k in prior["sourceSha256"]),*(ROOT/k for k in protocol()["files"]),kit.PDF,DOC,
        ROOT/"tmp/pdfs/review_goals.py",display.TEMPLATE,*(ROOT/"tests").glob("*goals*.py")]
    return dict(format="omnis-goals-verification/1",binary=digest(EXE),previous=digest(PRIOR_MANIFEST),
        previousSources=len(prior["sourceSha256"]),previousOutputs=len(prior["outputSha256"]),
        regression=regression.audit(),episodes=trial["episodes"],events=audit_record["events"],
        postHoc=read(OUT/"diagnostic.json")["modelCalls"],
        calls=sum(x["modelCalls"]for x in audit_record["rows"]),suite=digest(SUITE),logs=digest(LOG),
        archive=digest(kit.ARCHIVE),sourceSha256=hashes(ROOT,src),
        outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]))
if __name__=="__main__":
    assert __debug__
    result=finish(validate())
    if "--record"in sys.argv:save("verification",result)
    assert result==read(VER)
    print("PASS",digest(VER),len(result["sourceSha256"]),len(result["outputSha256"]))
