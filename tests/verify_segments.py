"""Offline replay of every recorded model call, plus package and reference tests."""
from trial_segments import *
import check_segments,holdout_segments,audit_segments
import check_segment_map as web
import package_segments as kit
import test_segment_relations as exact
import check_segment_guard
import test_probe_states as tagged
import regress_probes
from verify_portable import hashes
from pypdf import PdfReader
import re

PDF=ROOT/"output/pdf/OMNIS_세구간편집_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/SEGMENTS.md"
OUTPUT=OUT/"verification.json"

def preview_check():
    rows=[json.loads(line)for line in LOG.read_bytes().splitlines()]+get("rules")["rows"]
    cs=read(SUITE)["cases"];stats=Counter()
    for row in rows:
        if row["arm"]=="current":continue
        i=row["index"];case=cs[i]
        source,lock,*libs=paths(BASE/str(i))
        actor=app.Review(source,lock,libs)
        def reply(messages,schema,j):
            recorded=row["turns"][j]
            assert key(wire(messages))==recorded["prompt"]and schema==recorded["schema"]
            return recorded["reply"]
        v=actor.run(case["request"],reply if row["arm"]=="hybrid"else None)
        assert not any(x["command"]=="save-literals"for x in actor.log)
        assert files(BASE/str(i))==case["files"]
        assert v["actions"]==row["actions"]and v["route"]==row["route"]
        if row["status"]=="saved":
            assert v["status"]=="review"and v["result"]["probes"]==row["probes"]
            for k in ("ticket","change"):assert v["result"][k]==row["result"][k]
        else:assert v["result"]==row["result"]
        stats[v["status"]]+=1
    assert sum(stats.values())==45
    return dict(stats)

def history():
    v=prior.get("verification")
    for group,folder in (("sourceSha256",ROOT),("outputSha256",prior.OUT)):
        for k,h in v[group].items():assert digest(folder/k)==h,k
    assert set(v["outputSha256"])=={p.relative_to(prior.OUT).as_posix()for p in prior.OUT.rglob("*")
        if p.is_file()and p!=prior.OUT/"verification.json"}
    assert v["binary"]==digest(EXE)==digest(prior.EXE)
    assert regress_probes.audit()==39
    return v
def verify():
    v=history()
    print("PASS previous tree and 39 prior regression receipts",flush=True)
    holdout_segments.prepare()
    check_segments.controls()
    tagged.test_tags()
    assert exact.integrity()==get("relations")
    print("PASS public examples, exact relations and state preservation",flush=True)
    result=play()
    assert result==get("trial")
    assert diagnostic()==get("rules")
    assert audit_segments.calculate()==get("audit")
    print("PASS replay, rule control and independent cost checks",flush=True)
    previews=preview_check()
    assert check_segment_guard.replay()==get("guard")
    assert kit.samples()==get("demo")["rows"]
    assert web.render()==kit.PAGE.read_bytes()
    page=digest(kit.PAGE)
    assert get("screen-"+page[:10])==dict(widths=[360,1080],episodes=60,tasks=15,examples=17,externalRequests=0,page=page)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:assert kit.inspect(Path(d))==get("package")
    assert kit.GUIDE.read_bytes()==kit.guide()
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2
    doc=DOC.read_text("utf8")
    for k in ARMS:
        item=result["summary"]["open"]["pool"][k];pc=item["perSuccess"]
        for x in (f'{item["success"]}/{item["tasks"]}',"산출 불가"if pc["tokens"]is None else f'{pc["tokens"]:,.2f}'):
            assert x in pages[0]and x in doc,x
    for path in (DOC,ROOT/"docs/implementation/SEGMENTS-PLAN.md"):
        for link in re.findall(r"\]\((.*?)\)",path.read_text("utf8")):
            if (path.parent/link).resolve()!=OUTPUT:assert (path.parent/link).is_file(),link
    src=[*(ROOT/k for k in v["sourceSha256"]),*(ROOT/k for k in read(LOCK)["inputs"]),DOC,PDF,
         ROOT/"src/tools/omnis_intervals.py",ROOT/"tmp/pdfs/review_segments.py",web.TEMPLATE,ROOT/"src/tools/구간실습.omni",
         *(ROOT/"tests"/(name+".py")for name in ("verify_segments","holdout_segments","audit_segments",
             "test_segment_relations","check_segment_map","package_segments","check_segment_guard"))]
    for name in ("omnis_literals.py","omnis_review.py","omnis_behavior.py","omnis_segments.py","omnis_intervals.py","구간대조.omni"):
        assert digest(OUT/name)==digest(ROOT/"src/tools"/name)
    return dict(format="omnis-segments/1",previous=digest(prior.OUT/"verification.json"),binary=digest(EXE),archive=digest(kit.ARCHIVE),
        priorSources=len(v["sourceSha256"]),priorOutputs=len(v["outputSha256"]),priorRegressionReceipts=39,
        vectors=get("relations")["vector"],previews=previews,trial={k:result[k]for k in ("episodes","calls","suite","raw","protocol")},
        sourceSha256=hashes(ROOT,src),outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    v=verify()
    if "--record"in sys.argv:save("verification",v)
    assert v==get("verification")
    print("PASS",digest(OUTPUT),len(v["sourceSha256"]),len(v["outputSha256"]))
