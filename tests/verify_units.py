"""Audit both the original first-use results and the later opt-in checks."""
from check_units import *
from verify_portable import hashes
from pypdf import PdfReader
import measure_units,check_measured,regress_units,replay_units,package_units
import audit_segments
import re,sys

DOC=ROOT/"docs/implementation/UNITS.md"
PLAN=DOC.with_name("UNITS-PLAN.md")
INDEX=DOC.with_name("AI-EDIT-REVIEW.md")
VER=OUT/"verification.json"
def read(p):return json.loads(p.read_bytes())
def stored(name):return read(OUT/(name+".json"))
def historical():
    ref=PREV/"verification.json"
    assert digest(ref)=="cab48948a2f2a6f2d1b0b26cfebcf6d0ff25f9cc28f001b3c1bd52dfdee9aa2d"
    previous=read(ref)
    for k,folder in (("sourceSha256",ROOT),("outputSha256",PREV)):
        for name,sha in previous[k].items():assert digest(folder/name)==sha,name
    assert {p.relative_to(PREV).as_posix()for p in PREV.rglob("*")if p.is_file()and p!=ref}==set(previous["outputSha256"])
    assert audit_segments.calculate()==read(PREV/"audit.json")
    return previous
def check_doc():
    pages=[x.extract_text()for x in PdfReader(package_units.PDF).pages]
    assert len(pages)==2 and "새계산.obc"in pages[1]
    text=DOC.read_text("utf8")
    summary=read(PREV/"trial.json")["summary"]["open"]["pool"]
    for stat in summary.values():
        for v in (f'{stat["success"]}/{stat["tasks"]}',f'{stat["perSuccess"]["tokens"]:,.2f}',f'{stat["perSuccess"]["ms"]/1000:.2f}'):
            assert v in text and v in pages[0],v
    timing=stored("timing")
    assert timing["summary"]==measure_units.summary(timing["rows"])
    assert timing["binary"]==digest(EXE)
    for v in timing["summary"]["medianMs"].values():
        assert f"{v:.3f}ms"in text and f"{v:.2f}"in pages[1]
    for p in (EXE,PREV/"omnis.exe"):assert f"{p.stat().st_size:,}"in text
    for path in (DOC,PLAN,INDEX,ROOT/"README.md"):
        s=path.read_text("utf8")
        if path in (INDEX,ROOT/"README.md"):
            assert "2-3-1-96"in s
            s=s.split("## ",2)[1]if path.name=="README.md"else s.split("## 2-3-1-95")[0]
        for name in re.findall(r"\]\((.*?)\)",s):
            dst=(path.parent/name).resolve()
            if dst!=VER:assert dst.is_file(),dst
    return summary
def verify_all():
    v=historical()
    assert digest(OUT/"omnis.exe")==digest(EXE)
    assert digest(check_measured.SOURCE)==digest(OUT/check_measured.SOURCE.name)
    print("PASS predecessor and original costs",flush=True)
    summary=check_doc()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        w=Path(d)
        assert verify(w)==stored("checks")
        current=dict(controls=check_measured.controls(w),prior=check_measured.replay(w))
        assert current==stored("contract-review")
        assert current["prior"]==stored("measured")["prior"]
        assert current["controls"]["ticket"]==stored("measured")["controls"]["ticket"]
    print("PASS unit inference, preserved OBC, vocabulary, negative cases",flush=True)
    package_units.prepare()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        assert package_units.inspect(Path(d))==stored("package")
    print("PASS extracted distribution and PDF",flush=True)
    assert replay_units.regression()==stored("replay")
    print("PASS 60 frozen runs + 15 rule checks",flush=True)
    assert regress_units.audit()==39
    print("PASS 39 earlier suites",flush=True)
    sources=[*(ROOT/k for k in v["sourceSha256"]),DOC,PLAN,package_units.PDF,ROOT/"build-units.ps1",
             ROOT/"src/bootstrap/portable/units.inc",ROOT/"src/bootstrap/portable/measured.c",SAMPLE,
             check_measured.SOURCE,ROOT/"tmp/pdfs/review_units.py",ROOT/"tmp/pdfs/review_selected_files.py",
             *(ROOT/"tests"/(name+".py")for name in ("regress_units","check_units","check_measured","measure_units","replay_units","package_units","verify_units"))]
    return dict(format="omnis-units/1",previous=digest(PREV/"verification.json"),binary=digest(EXE),archive=digest(package_units.ARCHIVE),
        priorSources=len(v["sourceSha256"]),priorOutputs=len(v["outputSha256"]),regressions=39,
        recorded=stored("replay"),previousOpen={k:dict(tasks=s["tasks"],exact=s["success"],perSuccess=s["perSuccess"])for k,s in summary.items()},
        firstUseMeasuredForUnits=False,native=stored("checks"),policy=stored("contract-review")["controls"],
        priorExamples=stored("contract-review")["prior"]["counts"],timing=stored("timing")["summary"],
        sourceSha256=hashes(ROOT,sources),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=VER]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    report=verify_all()
    if "--record"in sys.argv:save("verification",report)
    assert report==read(VER)
    print("PASS",digest(VER),len(report["sourceSha256"]),len(report["outputSha256"]))
