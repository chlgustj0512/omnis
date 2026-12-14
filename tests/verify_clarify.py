"""Rebuild the Omnis utility and replay each model reply through a fresh temporary transaction."""
from trial_clarify import *
from pypdf import PdfReader
from verify_portable import hashes
from zipfile import ZipFile
import holdout_clarify as unseen
import package_clarify as bundle
import check_clarify as direct
import check_clarify_map as web
import audit_clarify as target_costs
import audit_targets as old_costs
import regress_actions as historic
import clarify_pairs
import re

PDF=ROOT/"output/pdf/OMNIS_변경확인_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/CLARIFY.md"
OUTPUT=OUT/"verification.json"

def pinned():
    assert digest(PRIOR/"verification.json")=="b0c182a9cfdf13dbafd4d9cb3fb05e389130fe3ee87f50415a6a5f0c1408efef"
    v=read(PRIOR/"verification.json")
    assert digest(EXE)==digest(PRIOR/"omnis.exe")==v["binary"]
    for base,field in [(ROOT,"sourceSha256"),(PRIOR,"outputSha256")]:
        for k,h in v[field].items():assert digest(base/k)==h,k
    assert set(v["outputSha256"])=={p.relative_to(PRIOR).as_posix()for p in PRIOR.rglob("*")if p.is_file()and p!=PRIOR/"verification.json"}
    assert historic.audit()==v["regressionEvidenceRechecked"]==39
    assert old_costs.recompute()==prior.get("costs")
    return v

def check(w):
    def work(n):
        p=w/n;p.mkdir();return p
    old=pinned()
    assert direct.check(work("uses"))==get("controls")
    assert controls(work("gold"))==13
    print("PASS unchanged engine, prior evidence, intent constraints and human dialogue",flush=True)
    unseen.prepare()
    assert play(False)==get("trial")
    evidence=target_costs.recompute()
    assert evidence==get("costs")and clarify_pairs.pairs()==get("pairs")
    print("PASS replay and request-body audit",evidence["episodes"],evidence["modelCalls"],flush=True)
    assert bundle.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],episodes=64,tasks=16,externalRequests=0,page=digest(bundle.PAGE))
    package=bundle.inspect(work("release"))
    assert package==get("package")and package["numberPairs"]==48 and len(package["files"])==117
    with ZipFile(bundle.ARCHIVE)as z:
        assert z.testzip()is None
        assert all(z.read(k)==p.read_bytes()for k,p in bundle.sources().items())
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2 and all(s in pages[0]for s in bundle.steps()[:8])and "2-3-1-91"in pages[1]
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
          *(ROOT/"tests"/(k+".py")for k in ("verify_clarify","package_clarify","check_clarify","clarify_costs","audit_clarify",
            "check_clarify_map","holdout_clarify","clarify_pairs")),DOC,PDF,ROOT/"tmp/pdfs/review_clarify.py",web.TEMPLATE,web.CSS,
          ROOT/"src/tools/omnis_question.py",ROOT/"src/tools/답변계획.omni"]
    return dict(format="omnis-clarify/1",binary=digest(EXE),archive=digest(bundle.ARCHIVE),
        previous=digest(PRIOR/"verification.json"),priorSources=len(old["sourceSha256"]),priorOutputs=len(old["outputSha256"]),
        regressionEvidenceRechecked=old["regressionEvidenceRechecked"],trial={k:v for k,v in evidence.items()if k!="groups"},
        sourceSha256=hashes(ROOT,code),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:v=check(Path(d))
    if "--record"in sys.argv:save("verification",v)
    assert v==get("verification")
    print("PASS",digest(OUTPUT),len(v["sourceSha256"]),len(v["outputSha256"]))
