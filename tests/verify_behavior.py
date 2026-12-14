"""Repeat the experiment offline, check the previous manifest and rebuild the examples."""
from trial_behavior import *
import run_behavior,check_behavior,holdout_behavior,audit_behavior,check_behavior_rules
import check_behavior_map as web
import package_behavior as kit
import test_behavior_effects as exact
import test_probe_states as tagged
import regress_probes
from verify_portable import hashes
from pypdf import PdfReader
import re

PDF=ROOT/"output/pdf/OMNIS_변화조건_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/BEHAVIOR.md"
OUTPUT=OUT/"verification.json"

def preview_check():
    import subprocess
    for row in get("rules")["rows"]:
        i=row["index"];case=read(SUITE)["cases"][i]
        source,lock,*libs=paths(BASE/str(i))
        cmd=[sys.executable,"-I","-X","utf8",OUT/"omnis_request.py","--source",source,"--lock",lock,
             "--request",case["request"]]
        for lib in libs:cmd.extend(["--library",lib])
        p=subprocess.run(cmd,capture_output=True,timeout=40,check=True)
        answer=json.loads(p.stdout)
        assert not answer["saved"]and not p.stderr and files(BASE/str(i))==case["files"]
        if row["status"]=="saved":
            receipt=row["turns"][-1]["result"]
            assert answer["status"]=="review"and answer["change"]==receipt["change"]
            assert answer["ticket"]==receipt["ticket"]and len(answer["probes"])==row["checks"]
        else:assert answer["status"]=="unsupported"and answer["reason"]==row["reason"]

def verify():
    prior=prev.get("verification")
    for group,folder in (("sourceSha256",ROOT),("outputSha256",prev.OUT)):
        for k,h in prior[group].items():assert digest(folder/k)==h,k
    assert set(prior["outputSha256"])=={p.relative_to(prev.OUT).as_posix()for p in prev.OUT.rglob("*")
        if p.is_file()and p!=prev.OUT/"verification.json"}
    assert prior["binary"]==digest(EXE)==digest(prev.EXE)
    assert regress_probes.audit()==39
    print("PASS previous tree and 39 previous regression receipts",flush=True)
    holdout_behavior.prepare()
    check_behavior.controls()
    tagged.test_tags()
    vectors=exact.verify()
    assert vectors==dict(requests=135,candidates=1755)
    result=run_behavior.play()
    assert result==get("trial")and audit_behavior.calculate()==get("audit")
    assert check_behavior_rules.diagnostic()==get("rules")
    paired=check_behavior_rules.pair()
    preview_check()
    print("PASS paired replay, independent cost and rule checks",flush=True)
    assert web.render()==kit.PAGE.read_bytes()
    assert get("screen-final")==dict(widths=[360,1080],episodes=52,tasks=13,examples=17,externalRequests=0,page=digest(kit.PAGE))
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:assert kit.inspect(Path(d))==get("package")
    assert kit.GUIDE.read_bytes()==kit.guide()
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2
    doc=DOC.read_text("utf8")
    for k in ARMS:
        item=result["summary"]["open"]["pool"][k];pc=item["perSuccess"]
        for x in (f'{item["success"]}/{item["tasks"]}',"산출 불가"if pc["tokens"]is None else f'{pc["tokens"]:,.2f}'):
            assert x in pages[0]and x in doc,x
    for path in (DOC,ROOT/"docs/implementation/BEHAVIOR-PLAN.md"):
        for link in re.findall(r"\]\((.*?)\)",path.read_text("utf8")):
            if (path.parent/link).resolve()!=OUTPUT:assert (path.parent/link).is_file(),link
    src=[*(ROOT/k for k in prior["sourceSha256"]),*(ROOT/k for k in read(LOCK)["inputs"]),DOC,PDF,
         ROOT/"tmp/pdfs/review_behavior.py",web.TEMPLATE,ROOT/"src/tools/omnis_effects.py",ROOT/"src/tools/omnis_request.py",
         ROOT/"tests/test_probe_states.py",
         *(ROOT/"tests"/(name+".py")for name in ("verify_behavior","holdout_behavior","run_behavior","audit_behavior",
             "test_behavior_effects","check_behavior_rules","check_behavior_map","package_behavior"))]
    for name in ("omnis_literals.py","omnis_probes.py","omnis_checked.py","omnis_review.py","omnis_behavior.py",
                 "omnis_effects.py","omnis_request.py","변화조건.omni"):
        assert digest(OUT/name)==digest(ROOT/"src/tools"/name)
    return dict(format="omnis-behavior/1",previous=digest(prev.OUT/"verification.json"),binary=digest(EXE),archive=digest(kit.ARCHIVE),
        priorSources=len(prior["sourceSha256"]),priorOutputs=len(prior["outputSha256"]),priorRegressionReceipts=39,
        vectors=vectors,diagnostic=paired,trial={k:result[k]for k in ("episodes","calls","suite","raw","protocol")},
        sourceSha256=hashes(ROOT,src),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    v=verify()
    if "--record"in sys.argv:save("verification",v)
    assert v==get("verification")
    print("PASS",digest(OUTPUT),len(v["sourceSha256"]),len(v["outputSha256"]))
