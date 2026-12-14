"""Verify the archived predecessor inputs, native tests, replay, human examples and cost ledger."""
from trial_literals import *
from verify_portable import hashes
import audit_clarify
import audit_literals
import trial_literals as frozen
import check_literal_map as web
import check_literals as proof
import holdout_literals as holdout
import package_literals as bundle
import regress_literals as regression
from zipfile import ZipFile
from pypdf import PdfReader
import re

PDF=ROOT/"output/pdf/OMNIS_계산식수정_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/LITERALS.md"
OUTPUT=OUT/"verification.json"
def pinned():
    manifest=get("previous/manifest")
    assert manifest["prior"]==digest(PRIOR/"verification.json")=="39a341d815fd14596668d5d394aa83c35d280baa28da0252a175f3318613e852"
    v=earlier.get("verification")
    assert digest(BEFORE)==v["binary"]!=digest(EXE)==digest(regression.EXE)
    assert set(manifest["files"])=={"build-portable.ps1","src/bootstrap/portable/renew.inc","src/bootstrap/portable/project_items.inc"}
    for k,h in v["sourceSha256"].items():
        target=ROOT/k
        if k in manifest["files"]:
            assert manifest["files"][k]==h
            target=OUT/"previous"/k
        assert digest(target)==h,k
    assert set(v["outputSha256"])=={p.relative_to(PRIOR).as_posix()for p in PRIOR.rglob("*")if p.is_file()and p!=PRIOR/"verification.json"}
    for k,h in v["outputSha256"].items():assert digest(PRIOR/k)==h,k
    return v
def previous(replay):
    # The archived protocol refers to a file with the same relative name.
    # Read those actual preserved bytes only while verifying the old protocol.
    k="src/bootstrap/portable/project_items.inc"
    def at_prior(path):
        return digest(OUT/"previous"/k if path==ROOT/k else path)
    def current(*args):
        with patch.multiple(prev,EXE=EXE,Trial=earlier.Trial),patch.object(earlier.review,"HERE",OUT):
            return prev.episode(*args)
    with patch.object(prev.previous,"digest",at_prior):
        assert audit_clarify.recompute()==earlier.get("costs")
        if replay:
            with patch.object(earlier,"episode",current):
                assert earlier.play(False)==earlier.get("trial")
    return earlier.get("trial")["episodes"]
def verify(w):
    def part(k):
        p=w/k;p.mkdir();return p
    v=pinned()
    assert regression.audit()==39
    assert previous(True)==64
    print("PASS previous artifacts, 39 regression groups and earlier 64 replays",flush=True)
    holdout.prepare()
    assert controls(part("pilot"))==10
    # The frozen play() binds old.report to its own report(), which delegates
    # back to old.report. Collect the replayed records first. Run the identical
    # frozen reducer after that binding is restored. No live inference here.
    with patch.object(frozen, "report", lambda rows: rows):
        rows = frozen.play(False)
    assert rows == [json.loads(line) for line in LOG.read_bytes().splitlines()]
    assert frozen.report(rows)==get("trial")
    costs=audit_literals.calculate()
    assert costs==get("costs")
    print("PASS replay",costs["episodes"],costs["calls"],len(costs["groups"]),flush=True)
    r=proof.check(part("proof"))
    assert r==get("proof")
    assert web.examples(part("examples"))==get("examples")
    assert bundle.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],episodes=64,tasks=16,examples=51,externalRequests=0,page=digest(bundle.PAGE))
    print("PASS expression checks, snapshots, behavior tables and explorer",flush=True)
    pkg=bundle.inspect(part("package"))
    assert pkg==get("package")and pkg["numberPairs"]==48 and len(pkg["files"])==126
    with ZipFile(bundle.ARCHIVE)as z:
        assert z.testzip()is None and len(z.namelist())==126
        assert all(z.read(k)==p.read_bytes()for k,p in bundle.sources().items())
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2 and all(step in pages[0]for step in bundle.steps()+bundle.verify_steps())and "2-3-1-92"in pages[1]
    doc=DOC.read_text("utf8")
    assert "<!--"not in doc
    for link in re.findall(r"\]\((.*?)\)",doc):
        if (DOC.parent/link).resolve()!=OUTPUT:assert (DOC.parent/link).is_file(),link
    for arm in ARMS:
        s=get("trial")["summary"]["open"]["pool"][arm]
        cost=s["perSuccess"]["tokens"]
        for text in (f'{s["success"]}/{s["tasks"]}',f'{cost:,.2f}'if cost is not None else"산출 불가"):
            assert text in pages[1]and text in doc
    print("PASS archive, user commands, PDF and calculations",flush=True)
    code=[*(ROOT/k for k in v["sourceSha256"]),*(ROOT/k for k in read(LOCK)["inputs"]),
          *(ROOT/"tests"/(k+".py")for k in ("verify_literals","regress_literals","audit_literals","holdout_literals",
             "trial_literals","check_literals","check_literal_map","package_literals")),DOC,PDF,
          ROOT/"tmp/pdfs/review_literals.py",ROOT/"src/tools/요금검산.omni",web.TEMPLATE,web.CSS]
    return dict(format="omnis-literals/1",binary=digest(EXE),archive=digest(bundle.ARCHIVE),previous=digest(PRIOR/"verification.json"),
        priorSources=len(v["sourceSha256"]),priorOutputs=len(v["outputSha256"]),regressions=39,previousTrials=64,
        trial={k:costs[k]for k in ("episodes","cases","calls","raw")},sourceSha256=hashes(ROOT,code),
        outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--previous"in sys.argv:
        pinned();print("PASS",previous(True));raise SystemExit()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:v=verify(Path(d))
    if "--record"in sys.argv:save("verification",v)
    assert v==get("verification")
    print("PASS",digest(OUTPUT),len(v["sourceSha256"]),len(v["outputSha256"]))
