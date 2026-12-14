"""Repeat locally, including saved replies, without an inference server."""
from trial_menu import (OUT,EXE,ROOT,PRIOR,review,files,read,wire,json,Path,patch,digest,checked,
                        save,get,sys,tempfile,shutil)
from pypdf import PdfReader
from verify_portable import hashes
from zipfile import ZipFile
import trial_menu as trial
import holdout_menu as unseen
import package_menu as bundle
import check_edit_menu as direct
import check_edit_map as web
import menu_costs
import verify_actions as prior

PDF=ROOT/"output/pdf/OMNIS_조회후편집_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/EDIT-MENU.md"
OUTPUT=OUT/"verification.json"
def pinned():
    assert digest(PRIOR/"verification.json")=="327a8014b2457ee9482a64cb5958329aa679fae2628cfbfea52a1b91ff508789"
    v=read(PRIOR/"verification.json")
    assert digest(EXE)==digest(PRIOR/"omnis.exe")==v["binary"]
    for base,field in [(ROOT,"sourceSha256"),(PRIOR,"outputSha256")]:
        for k,h in v[field].items():assert digest(base/k)==h,k
    assert set(v["outputSha256"])=={p.relative_to(PRIOR).as_posix()for p in PRIOR.rglob("*")if p.is_file()and p!=PRIOR/"verification.json"}
    assert prior.previous.audit()==v["regression"]==39
    assert prior.recompute()==v["trial"]
    return v

def check(w):
    def work(n):
        p=w/n;p.mkdir();return p
    old=pinned()
    assert direct.check(work("order"))==get("controls")
    assert get("controls")["histories"]==2801
    assert trial.controls(work("gold"))==21
    print("PASS unchanged engine, prior results, policy and oracle",flush=True)
    unseen.prepare()
    assert trial.play(False)==get("trial")
    evidence=menu_costs.recompute()
    assert evidence==get("costs")
    print("PASS offline replay and cost audit",evidence["episodes"],evidence["modelCalls"],flush=True)
    assert bundle.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],episodes=64,tasks=16,externalRequests=0,page=digest(bundle.PAGE))
    package=bundle.inspect(work("release"))
    assert package==get("package")and package["numberPairs"]==48 and len(package["files"])==104
    with ZipFile(bundle.ARCHIVE)as z:
        assert z.testzip()is None
        assert all(z.read(k)==p.read_bytes()for k,p in bundle.sources().items())
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2 and all(s in pages[0]for s in bundle.steps())and "2-3-1-89"in pages[1]
    for arm in trial.ARMS:
        z=get("trial")["summary"]["open"]["pool"][arm]
        assert f'{z["success"]}/{z["tasks"]}'in pages[1]
        assert f'{z["perSuccess"]["tokens"]:,.2f}'in pages[1]
    print("PASS archive, guide, PDF and local comparison",flush=True)
    code=[*(ROOT/k for k in old["sourceSha256"]),*(ROOT/k for k in read(trial.LOCK)["inputs"]),
          *(ROOT/"tests"/(k+".py")for k in ("verify_menu","package_menu","check_edit_menu","menu_costs",
            "check_edit_map","holdout_menu")),DOC,PDF,ROOT/"tmp/pdfs/review_edit_menu.py",web.TEMPLATE,web.CSS]
    return dict(format="omnis-edit-menu-review/1",binary=digest(EXE),archive=digest(bundle.ARCHIVE),
             previous=digest(PRIOR/"verification.json"),priorSources=len(old["sourceSha256"]),priorOutputs=len(old["outputSha256"]),
             regressionEvidenceRechecked=old["regression"],trial={k:v for k,v in evidence.items()if k!="groups"},
             sourceSha256=hashes(ROOT,code),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:v=check(Path(d))
    if "--record"in sys.argv:save("verification",v)
    assert v==get("verification")
    print("PASS",digest(OUTPUT),len(v["sourceSha256"]),len(v["outputSha256"]))
