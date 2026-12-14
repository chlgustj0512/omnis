"""Reproduce, replay, reconcile and check the actual distribution."""
from run_callflow import *
from verify_portable import hashes
from pypdf import PdfReader
import projects_callflow as projects
import requests_callflow as prompts
import package_callflow as kit
import audit_callflow as audit
import check_callflow as checker
import check_guarded_callflow as guarded
import re
DOC=PLAN.with_name("CALLFLOW.md")
VER=OUT/"verification.json"

def prior():
    prior=read(PRIOR)
    assert digest(PRIOR)=="b08d349a9f7929ed20936f156b34c82e5096afce092a0d9316037f61a01797dd"
    for where,k in ((ROOT,"sourceSha256"),(PRIOR.parent,"outputSha256")):
        for name,sha in prior[k].items():assert digest(where/name)==sha,name
    assert {p.relative_to(PRIOR.parent).as_posix()for p in PRIOR.parent.rglob("*")if p.is_file()and p!=PRIOR}==set(prior["outputSha256"])
    assert prior["binary"]==digest(EXE)
    return prior

def engineering():
    old=prior()
    assert read(SUITE)==prompts.payload()
    print("PASS original manifests and held-out cases",flush=True)
    projects.verify()
    print("PASS rebuilt inputs",flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
        assert checker.controls(Path(w))==get("controls")
    print("PASS polynomial controls and negative tests",flush=True)
    assert replay()==get("trial")
    print("PASS replay and rebuild of all results",flush=True)
    assert audit.calculate()==get("audit")
    print("PASS independent grading and cost reconciliation",flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:assert guarded.inspect(Path(w))==get("guard")
    print("PASS held answer replay of post-trial veto",flush=True)
    return old

def complete(old):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:assert kit.inspect(Path(w))==get("package")
    pages=[p.extract_text()for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and all(s in pages[1]for s in ("121원","81원","남은반"))
    doc=DOC.read_text("utf8")
    for stat in get("trial")["summary"]["open"]["pool"].values():
        for item in [f'{stat["success"]}/{stat["tasks"]}',f'{stat["perSuccess"]["tokens"]:.2f}',f'{stat["perSuccess"]["ms"]/1000:.2f}']:
            assert item in doc and item in pages[0],item
    for p in (DOC,PLAN,PLAN.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=p.read_text("utf8")
        if p.name=="README.md":s=s.split("## ",2)[1]
        if p.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-97")[0]
        assert "2-3-1-98"in s
        for n in re.findall(r"\]\((.*?)\)",s):
            target=(p.parent/n).resolve()
            if target!=VER:assert target.is_file(),target
    sources=[*(ROOT/k for k in old["sourceSha256"]),*(ROOT/k for k in protocol()["inputs"]),
             DOC,kit.PDF,guarded.SOURCE_GUARD,ROOT/"tmp/pdfs/review_callflow.py",*(ROOT/"tests").glob("*callflow*.py")]
    return dict(format="omnis-callflow/1",previous=digest(PRIOR),binary=digest(EXE),calculator=digest(IMAGE),
            priorSource=len(old["sourceSha256"]),priorOutput=len(old["outputSha256"]),
            sourceSha256=hashes(ROOT,sources),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]),
            suite=digest(SUITE),raw=digest(LOG),archive=digest(kit.ARCHIVE),episodes=get("trial")["episodes"],
            modelCalls=get("trial")["calls"],probes=get("audit")["probes"],renumbered=get("audit")["renumbered"])

if __name__=="__main__":
    assert __debug__
    v=complete(engineering())
    if "--record"in sys.argv:save("verification",v)
    assert v==read(VER)
    print("PASS",digest(VER),len(v["sourceSha256"]),len(v["outputSha256"]))
