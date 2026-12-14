"""Rebuild the Omnis utility and replay each model reply through a fresh temporary transaction."""
from trial_targets import *
from pypdf import PdfReader
from verify_portable import hashes
from zipfile import ZipFile
import holdout_targets as unseen
import package_targets as bundle
import check_consumer as direct
import check_target_map as web
import audit_targets as target_costs
import verify_menu as prior
import re

PDF=ROOT/"output/pdf/OMNIS_대상선택_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/TARGET-CHOICE.md"
OUTPUT=OUT/"verification.json"

def pinned():
    assert digest(PRIOR/"verification.json")=="cfccf6fd15db8410fcd6be086c2c47377c3dc52c8ef14522debeeb4fa642b5c9"
    v=read(PRIOR/"verification.json")
    assert digest(EXE)==digest(PRIOR/"omnis.exe")==v["binary"]
    for base,field in [(ROOT,"sourceSha256"),(PRIOR,"outputSha256")]:
        for k,h in v[field].items():assert digest(base/k)==h,k
    assert set(v["outputSha256"])=={p.relative_to(PRIOR).as_posix()for p in PRIOR.rglob("*")if p.is_file()and p!=PRIOR/"verification.json"}
    assert prior.prior.previous.audit()==v["regressionEvidenceRechecked"]==39
    assert prior.menu_costs.recompute()==prev.get("costs")
    return v

def check(w):
    def work(n):
        p=w/n;p.mkdir();return p
    old=pinned()
    assert direct.check(work("uses"))==get("scope")
    assert controls(work("gold"))==7
    print("PASS unchanged engine, prior evidence, consumer constraints and response adapter",flush=True)
    unseen.prepare()
    assert play(False)==get("trial")
    evidence=target_costs.recompute()
    assert evidence==get("costs")
    print("PASS replay and request-body audit",evidence["episodes"],evidence["modelCalls"],flush=True)
    assert bundle.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],episodes=64,tasks=16,externalRequests=0,page=digest(bundle.PAGE))
    package=bundle.inspect(work("release"))
    assert package==get("package")and package["numberPairs"]==48 and len(package["files"])==109
    with ZipFile(bundle.ARCHIVE)as z:
        assert z.testzip()is None
        assert all(z.read(k)==p.read_bytes()for k,p in bundle.sources().items())
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2 and all(s in pages[0]for s in bundle.steps()[:8])and "2-3-1-90"in pages[1]
    doc=DOC.read_text("utf8")
    assert "<!--"not in doc
    for link in re.findall(r"\]\((.*?)\)",doc):
        if (DOC.parent/link).resolve()!=OUTPUT:assert (DOC.parent/link).is_file(),link
    for arm in ARMS:
        z=get("trial")["summary"]["open"]["pool"][arm]
        for text in (f'{z["success"]}/{z["tasks"]}',f'{z["perSuccess"]["tokens"]:,.2f}'):
            assert text in pages[1]and text in doc
    print("PASS archive, exercises, PDF, controls and offline explorer",flush=True)
    code=[*(ROOT/k for k in old["sourceSha256"]),*(ROOT/k for k in read(LOCK)["inputs"]),
          *(ROOT/"tests"/(k+".py")for k in ("verify_targets","package_targets","check_consumer","target_costs","audit_targets",
            "check_target_map","holdout_targets")),DOC,PDF,ROOT/"tmp/pdfs/review_targets.py",web.TEMPLATE,web.CSS,
          ROOT/"tests/consumer_contract.ps1",ROOT/"src/tools/사용처범위.omni",ROOT/"src/tools/Review-OmnisUse.ps1"]
    return dict(format="omnis-target-choice/1",binary=digest(EXE),archive=digest(bundle.ARCHIVE),
        previous=digest(PRIOR/"verification.json"),priorSources=len(old["sourceSha256"]),priorOutputs=len(old["outputSha256"]),
        regressionEvidenceRechecked=old["regressionEvidenceRechecked"],trial={k:v for k,v in evidence.items()if k!="groups"},
        sourceSha256=hashes(ROOT,code),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:v=check(Path(d))
    if "--record"in sys.argv:save("verification",v)
    assert v==get("verification")
    print("PASS",digest(OUTPUT),len(v["sourceSha256"]),len(v["outputSha256"]))
