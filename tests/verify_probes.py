"""Cross-check the reference tree, sealed replay, audit, real execution and distribution."""
from trial_probes import *
import check_probe_history as history
import regress_probes as regression
import check_probes as proof
import holdout_probes as holdout
import check_probe_guard as safety
import audit_probes as audit
import check_probe_map as web
import package_probes as bundle
from verify_portable import hashes
from zipfile import ZipFile
from pypdf import PdfReader
import re

PDF=ROOT/"output/pdf/OMNIS_저장전검산_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/PROBES.md"
OUTPUT=OUT/"verification.json"

def verify(w):
    def part(key):
        path=w/key;path.mkdir();return path
    v=history.check()
    assert history.replay()==get("history")
    holdout.prepare()
    assert controls(part("pilot"))==10
    print("PASS 64 previous trials, 210 prior responses, 10 controls",flush=True)
    result=play(False)
    assert result==get("trial")
    ledger=audit.calculate()
    assert ledger==get("audit")
    print("PASS new replay",result["episodes"],result["calls"],len(ledger["totals"]),flush=True)
    assert proof.test(part("proof"))==get("proof")
    assert dict(cli=safety.unit(part("guard")),stale=4,replay=safety.replay())==get("guard")
    assert web.scores()==get("scores") and web.render()==web.PAGE.read_bytes()
    assert get("screen")==dict(widths=[360,1080],episodes=60,tasks=10,examples=27,externalRequests=0,page=digest(web.PAGE))
    print("PASS executable probes, version, questions, examples and offline viewer",flush=True)
    archive=bundle.inspect(part("package"))
    assert archive==get("package") and archive["numberPairs"]==48
    with ZipFile(bundle.ARCHIVE)as z:
        assert len(z.namelist())==len(bundle.sources())==135 and z.testzip()is None
        assert all(z.read(k)==p.read_bytes()for k,p in bundle.sources().items())
    print("PASS fresh extraction and PowerShell instructions",flush=True)
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2 and all(s in pages[1]for s in bundle.steps())
    doc=DOC.read_text("utf8")
    assert "<!--"not in doc
    for k in ARMS:
        item=result["summary"]["open"]["pool"][k];pc=item["perSuccess"]
        for x in (f'{item["success"]}/{item["tasks"]}',f'{pc["tokens"]:,.2f}',f'{pc["toolCalls"]:.1f}',f'{pc["ms"]/1000:.2f}'):
            assert x in pages[0] and x in doc,x
    for link in re.findall(r"\]\((.*?)\)",doc):
        if (DOC.parent/link).resolve()!=OUTPUT:assert (DOC.parent/link).is_file(),link
    assert regression.audit()==39
    src=[*(ROOT/k for k in v["sourceSha256"]),*(ROOT/k for k in read(LOCK)["inputs"]),DOC,PDF,
        ROOT/"tmp/pdfs/review_probes.py",web.CSS,web.TEMPLATE,ROOT/"src/tools/omnis_checked.py",
        ROOT/"src/tools/연속보너스.omni",ROOT/"src/tools/점수판.omni",
        *(ROOT/"tests"/(name+".py")for name in ("verify_probes","holdout_probes","trial_probes","audit_probes",
            "check_probes","regress_probes","check_probe_history","check_probe_guard","check_probe_map","package_probes"))]
    for name in ("omnis_literals.py","omnis_probes.py","omnis_checked.py","omnis_review.py"):
        assert digest(OUT/name)==digest(ROOT/"src/tools"/name)
    return dict(format="omnis-probes/1",previous=digest(PRIOR/"verification.json"),binary=digest(EXE),archive=digest(bundle.ARCHIVE),
        priorSources=len(v["sourceSha256"]),priorOutputs=len(v["outputSha256"]),regressions=39,previousTrials=64,
        trial={k:result[k]for k in ("episodes","calls","suite","raw","protocol")},sourceSha256=hashes(ROOT,src),
        outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:v=verify(Path(d))
    if "--record"in sys.argv:save("verification",v)
    assert v==get("verification")
    print("PASS",digest(OUTPUT),len(v["sourceSha256"]),len(v["outputSha256"]))
