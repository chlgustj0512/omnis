"""Validate inherited manifests and both user-first evaluations without any live model call."""
from run_spans import t
from trial_spans import *
import lookup_spans as follow
import audit_spans as audit
import regress_spans as regression
import check_spans as kernel
import check_anchors as guards
import package_spans as kit
import map_spans as page
from verify_portable import hashes
from pypdf import PdfReader
from zipfile import ZipFile
VER=OUT/"verification.json"
DOC=PLAN.with_name("SPANS.md")
def check(deep=False):
    parent=read(PREV)
    assert digest(PREV)=="4418c5ca50f627ade1e0db5148d8a7f9699a991c70b69645f7130f3ac1fed5b1"
    for folder,key in ((ROOT,"sourceSha256"),(before.OUT,"outputSha256"),(ROOT/"output/batch-0.23","batchSha256")):
        for f,h in parent[key].items():
            assert digest(folder/f)==h,f
    assert digest(EXE)==digest(regression.EXE) and regression.audit()==39
    assert read(OUT/"compatibility.json")==dict(read(old.OUT/"compatibility.json"),binary=digest(EXE))
    assert read(OUT/"legacy.json")==dict(binary=digest(EXE),earlier=digest(old.OUT/"legacy.json"),
        copies=digest(old.OUT/"checks.json"),phrases=digest(before.OUT/"checks.json"))
    assert read(OUT/"checks.json")["kernel"]==digest(kernel.OBC)
    assert read(OUT/"anchors.json")["binary"]==read(OUT/"checks.json")["binary"]==digest(EXE)
    assert digest(LOCK)=="073cffba3a745b96cc54bb9be583cbee9fe7335dd75a774d93fdbcedaf0a7e49"
    assert digest(follow.LOCK)=="c4b2ec53f7d8b2603c757c91ca7a7304471eeeac30e006d7985de90b34913af7"
    assert digest(SUITE)=="6c3177532a6213f1930e14d5d006452ad63c49513d9df0b1079af47d1681d0f8"
    assert digest(follow.SUITE)=="5dafabd501c2fdb57e5285a99d06f6edff11d7b12a42ea8fabb4699173dd8ab5"
    prior=read(OUT/"trial.json")
    latest=read(follow.OUT/"trial.json")
    assert (prior["episodes"],latest["episodes"])==(22,22)
    assert (prior["actualModelCalls"],latest["actualModelCalls"])==(11,22)
    report=audit.verify()
    assert report==read(OUT/"audit.json")
    assert all(s["perSuccess"] is None for s in prior["summary"]["single"].values())
    assert len(report["batch"]["records"])==7 and report["batch"]["images"]==5
    assert all(r["matchedStates"]==7 for r in report["batch"]["records"])
    assert kit.guide()==kit.GUIDE.read_bytes()
    assert digest(kit.ZIP)==read(OUT/"package.json")["archive"]
    with ZipFile(kit.ZIP)as z:
        contents=kit.files()
        assert z.testzip() is None and len(z.namelist())==len(contents)
        for name,data in contents.items():assert z.read(name)==data
    assert page.PAGE.read_bytes()==page.render()
    h=digest(page.PAGE)
    assert read(OUT/("screen-"+h[:10]+".json"))==dict(page=h,widths=[360,1080],requests=22,responses=33,external=0)
    pages=[p.extract_text()for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and all(x in pages[1] for x in ("묘목 하나에","557ml","81 감소","16,079"))
    for item in latest["summary"]["single"].values():
        for label in (str(item["success"])+"/8",f'{item["perSuccess"]["includingSetupMs"]/1000:.2f}'):
            assert label in pages[0] and label in DOC.read_text("utf8")
    for path in (PLAN,follow.PLAN,DOC,PLAN.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-105")[0]
        assert "2-3-1-106" in s
        for link in re.findall(r"\]\((.*?)\)",s):
            f=(path.parent/link).resolve()
            assert f==VER or f.is_file(),f
    if deep:
        t.play(False)
        with follow.shared():t.play(False)
        for test,name in ((kernel.tests,"checks"),(guards.tests,"anchors"),(kit.inspect,"package")):
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:assert test(Path(d))==read(OUT/(name+".json"))
        import legacy_batch
        with patch.object(legacy_batch,"BATCH",EXE):
            assert legacy_batch.run()==read(OUT/"legacy.json")
        regression.goals()
    src=[*(ROOT/k for k in parent["sourceSha256"]),*(ROOT/k for k in read(follow.LOCK)["files"]),
         *(ROOT/"tests").glob("*spans*.py"),ROOT/"tests/check_anchors.py",ROOT/"build-spans.ps1",
         ROOT/"src/bootstrap/portable/spans.c",ROOT/"src/bootstrap/portable/span_data.c",
         kernel.MODULE,TOOLS/"omnis_anchors.py",PLAN,follow.PLAN,DOC,kit.PDF,ROOT/"tmp/pdfs/review_spans.py"]
    return dict(format="omnis-spans-verification/1",previous=digest(PREV),binary=digest(EXE),kernel=digest(kernel.OBC),
                suites=39,episodes=44,actualModelCalls=33,first=digest(LOCK),lookup=digest(follow.LOCK),
                firstCases=digest(SUITE),lookupCases=digest(follow.SUITE),audit=digest(OUT/"audit.json"),
                archive=digest(kit.ZIP),sourceSha256=hashes(ROOT,src),
                outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]))
if __name__=="__main__":
    assert __debug__
    state=check("--deep" in sys.argv)
    if "--record"in sys.argv:driver.sealed(VER,state)
    assert read(VER)==state
    print("PASS",digest(VER),len(state["sourceSha256"]),len(state["outputSha256"]))
