"""Rebuild projects, regrade each paired edit, exercise the actual release and check records."""
from trial_rebind import *
from verify_portable import hashes
import check_rebind as controls
import projects_rebind as projects
import requests_rebind as prompts
import check_project_labels as labels
import audit_rebind as audit
import check_rebind_map as screen
import package_rebind as kit
import regress_units
from pypdf import PdfReader
import re
DOC=ROOT/"docs/implementation/REBIND.md"
PLAN=ROOT/"docs/implementation/REBIND-PLAN.md"
VER=OUT/"verification.json"
def verify_previous():
    v=read(PREVIOUS/"verification.json")
    assert digest(PREVIOUS/"verification.json")=="34a8a14b80b09dbef0e6949d3f22e2f5af004d12207cc56962a125f5079b6599"
    for name,folder in (("sourceSha256",ROOT),("outputSha256",PREVIOUS)):
        for path,expected in v[name].items():
            assert digest(folder/path)==expected,path
    assert {p.relative_to(PREVIOUS).as_posix()for p in PREVIOUS.rglob("*")if p.is_file()and p!=PREVIOUS/"verification.json"}==set(v["outputSha256"])
    assert digest(EXE)==v["binary"]and regress_units.audit()==39
    return v
def checks():
    v=verify_previous()
    cfg,cs=inspect_suite()
    assert read(SUITE)==prompts.payload()
    assert digest(LOG)==get("trial")["raw"]
    print("PASS previous sources, receipts and sealed cases",flush=True)
    projects.verify()
    assert controls.controls()==get("controls")
    print("PASS regenerated projects, scope, identity and rollback",flush=True)
    assert play()==get("trial")
    assert audit.calculate()==get("audit")
    print("PASS replay, oracle and raw cost accounting",flush=True)
    assert digest(labels.SOURCE_EXTRA)==digest(OUT/labels.SOURCE_EXTRA.name)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        assert labels.test(Path(d))==get("labels")
        assert kit.inspect(Path(d))==get("package")
    assert kit.PAGE.read_bytes()==screen.render()
    page=digest(kit.PAGE)
    assert get("screen-"+page[:10])==dict(widths=[360,1080],episodes=68,tasks=17,examples=17,externalRequests=0,page=page)
    print("PASS post-trial checks, offline map and extracted release",flush=True)
    pages=[p.extract_text()for p in PdfReader(kit.PDF).pages]
    assert len(pages)==2 and "86원"in pages[1] and "88원"in pages[1]
    doc=DOC.read_text("utf8")
    for s in get("trial")["summary"]["open"]["pool"].values():
        for n in [f'{s["success"]}/{s["tasks"]}',f'{s["perSuccess"]["tokens"]:.2f}',f'{s["perSuccess"]["ms"]/1000:.2f}']:
            assert n in doc and n in pages[0],n
    for path in (DOC,PLAN,DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"README.md"):
        s=path.read_text("utf8")
        if path.name=="README.md":s=s.split("## ",2)[1]
        if path.name=="AI-EDIT-REVIEW.md":s=s.split("## 2-3-1-96")[0]
        assert "2-3-1-97"in s
        for name in re.findall(r"\]\((.*?)\)",s):
            p=(path.parent/name).resolve()
            if p!=VER:assert p.is_file(),p
    sources=[*(ROOT/k for k in v["sourceSha256"]),*(ROOT/k for k in cfg["inputs"]),
             DOC,kit.PDF,screen.TEMPLATE,ROOT/"tmp/pdfs/review_rebind.py",labels.SOURCE_EXTRA,
             *(ROOT/"tests"/(name+".py")for name in ("verify_rebind","projects_rebind","requests_rebind",
                    "audit_rebind","check_rebind_map","check_project_labels","package_rebind"))]
    return dict(format="omnis-rebind/1",previous=digest(PREVIOUS/"verification.json"),binary=digest(EXE),
                priorSource=len(v["sourceSha256"]),priorOutput=len(v["outputSha256"]),previousSuites=39,
                raw=digest(LOG),episodes=get("trial")["episodes"],modelCalls=get("trial")["calls"],
                pairs=len(get("audit")["pairs"]),probes=get("audit")["probes"],archive=digest(kit.ARCHIVE),
                sourceSha256=hashes(ROOT,sources),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    v=checks()
    if "--record"in sys.argv:save("verification",v)
    assert read(VER)==v
    print("PASS",digest(VER),len(v["sourceSha256"]),len(v["outputSha256"]))
