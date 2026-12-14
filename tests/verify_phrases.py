"""Check the persisted trial and the later batch verifier as separate binaries."""
from trial_phrases import *
from verify_portable import hashes
from pypdf import PdfReader
import audit_phrases as independent
import map_phrases as screen
import package_phrases as kit
import check_phrases as checks
import check_batch as batch
import recheck_phrases as post
import regress_batch as legacy
import legacy_batch
VER=OUT/"verification.json"
DOC=PLAN.with_name("PHRASES.md")
NATIVE=DOC.with_name("BATCH.md")
def same_inputs():
    by_hash={}
    counted={}
    for t in lines(RESPONSES):
        k=t["reply"]["requestHash"]
        name=t["model"]
        stats=counted.setdefault(name,dict(pairs=0,different=0))
        if k in by_hash:
            stats["pairs"]+=1
            stats["different"]+=int(by_hash[k]!=t["reply"]["answer"])
        by_hash[k]=t["reply"]["answer"]
    return counted
def verify(deep=False):
    parent=previous()
    build()
    assert independent.audit()==read(OUT/"audit.json")
    assert read(OUT/"audit.json")["correct"]==41
    assert same_inputs()=={MODELS[0]:dict(pairs=8,different=1),MODELS[1]:dict(pairs=8,different=0)}
    assert digest(legacy.EXE)==digest(legacy.OUT/"omnis.exe")
    assert legacy.audit()==39
    assert read(legacy.OUT/"compatibility.json")==dict(read(old.OUT/"compatibility.json"),binary=digest(legacy.EXE))
    history=read(legacy.OUT/"legacy.json")
    assert history==dict(binary=digest(legacy.EXE),earlier=digest(old.OUT/"legacy.json"),
        copies=digest(old.OUT/"checks.json"),phrases=digest(OUT/"checks.json"))
    checked=read(legacy.OUT/"recheck.json")
    assert checked["binary"]==digest(legacy.EXE) and checked["trial"]==digest(LOG)
    assert len(checked["records"])==41 and checked["images"]==14
    assert all(r["matchedStates"]==7 and r["count"]==19 for r in checked["records"])
    t=read(legacy.OUT/"timing.json")
    assert all(len(v)==6 and min(v)>0 for v in t["ms"].values())
    assert {k:round(batch.statistics.median(v),3)for k,v in t["ms"].items()}==t["medianMs"]
    assert read(legacy.OUT/"checks.json")["binary"]==digest(legacy.EXE)
    if deep:
        play(False)
        assert checks.tests()==read(OUT/"checks.json")
        legacy.goals()
        assert legacy_batch.run()==history
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
            w=Path(d)
            assert batch.checks(w)==read(legacy.OUT/"checks.json")
            proof=batch.workload(w)
            assert all(v==t[k] for k,v in proof.items())
            assert kit.inspect(w)==read(OUT/"package.json")
        assert post.run()==checked
        assert screen.screen()["page"]==digest(screen.PAGE)
    assert kit.guide()==kit.GUIDE.read_bytes()
    assert digest(kit.ZIP)==read(OUT/"package.json")["archive"]
    with kit.ZipFile(kit.ZIP)as z:
        assert z.testzip() is None
        for name,path in (("omnis.exe",legacy.EXE),(kit.PDF.name,kit.PDF),(screen.PAGE.name,screen.PAGE),
                          ("구절검사.obc",READER),("먼저읽기.txt",kit.GUIDE)):
            assert z.read(name)==path.read_bytes()
    assert screen.render()==screen.PAGE.read_bytes()
    h=digest(screen.PAGE)
    assert read(OUT/("screen-"+h[:10]+".json"))==dict(page=h,episodes=102,widths=[360,1080],external=0)
    pages=[p.extract_text()for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and "1박" in pages[1]
    for s in read(OUT/"trial.json")["summary"]["single"].values():
        for item in (f'{s["success"]}/8',f'{s["perSuccess"]["includingSetupMs"]/1000:.2f}'):
            assert item in pages[0] and item in DOC.read_text("utf8"),item
    for path in (DOC,NATIVE,PLAN,DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-104")[0]
        assert "2-3-1-105" in s
        for link in re.findall(r"\]\((.*?)\)",s):
            p=(path.parent/link).resolve()
            assert p==VER or p.is_file(),p
    src=[*(ROOT/k for k in parent["sourceSha256"]),*(ROOT/k for k in protocol()["files"]),
         *(ROOT/"tests").glob("*phrases*.py"),*(ROOT/"tests").glob("*batch*.py"),
         DOC,NATIVE,ROOT/"build-batch.ps1",kit.PDF,ROOT/"tmp/pdfs/review_phrases.py",screen.TEMPLATE,
         screen.STYLE,ROOT/"src/bootstrap/portable/batch.c",ROOT/"src/bootstrap/portable/batch.inc",batch.DEMO]
    return dict(format="omnis-phrases-verification/1",previous=digest(PREV),suites=39,
        trialCompiler=digest(EXE),batchCompiler=digest(legacy.EXE),approval=digest(READER),
        protocol=digest(LOCK),cases=digest(SUITE),episodes=102,modelCalls=len(lines(RESPONSES)),
        repeated=same_inputs(),outcomes=read(OUT/"audit.json"),archive=digest(kit.ZIP),
        sourceSha256=hashes(ROOT,src),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]),
        batchSha256=hashes(legacy.OUT,[p for p in legacy.OUT.rglob("*")if p.is_file()]))
if __name__=="__main__":
    assert __debug__
    result=verify("--deep" in sys.argv)
    if "--record" in sys.argv:driver.sealed(VER,result)
    assert read(VER)==result
    print("PASS",digest(VER),len(result["sourceSha256"]),len(result["outputSha256"]),len(result["batchSha256"]))
