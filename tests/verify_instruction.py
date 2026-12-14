"""Freeze both releases, verify actual CLI replay, callbacks, proofs and distribution.
--replay reruns the long test suites. Timing samples are immutable measurements.
"""
from test_instruction import (ROOT,SOURCE,EXE,BEFORE,PRIOR,OUT,Path,json,save,get,read,sys,tempfile,
                               digest,stable,checked,CHECKS,run,perf,review)
from verify_portable import hashes
import test_instruction_cover as cover
import test_instruction_guards as guards
import test_instruction_runtime as runtime
import test_instruction_links as links
import test_instruction_games as games
import measure_instruction as measure
import package_instruction as package
import check_instruction_map as web
from decode_instructions import OPS,decode
from pypdf import PdfReader
from collections import Counter

PDF=ROOT/"output/pdf/OMNIS_명령배치_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/INSTRUCTION.md"
OUTPUT=OUT/"verification.json"

def verify(w,replay=False):
    def new(k):
        folder=w/k;folder.mkdir();return folder
    previous=get("previous/manifest")
    assert previous["prior"]==digest(PRIOR/"verification.json")
    old=read(PRIOR/"verification.json")
    assert len(previous["files"])==11 and old["binary"]==digest(BEFORE)
    for k,h in old["sourceSha256"].items():
        p=OUT/"previous"/k if k in previous["files"]else ROOT/k
        assert digest(p)==h==previous["files"].get(k,h),k
    for k,h in old["outputSha256"].items():assert digest(PRIOR/k)==h,k
    binary=digest(EXE)
    assert digest(package.COPY)==binary
    for k in CHECKS:
        current=get(k)
        assert current["binary"]==binary
        before=read(PRIOR/(k+".json"))
        if k not in ("ordinary","renew-positive","wire","guards","lookup"):
            assert stable(current)==stable(dict(before,binary=binary)),k
        if replay:assert stable(run(new(k),k))==stable(current),k
    a=get("renew-positive")
    assert a["initial"]==a["second"] and a["initial"]["plans"]==[3,16,31]
    assert len(a["source"])==49 and all(digest(SOURCE/k)==h for k,h in a["source"].items())
    assert json.loads(checked(EXE,"builtins").stdout)==get("ordinary")["builtins"]
    for k in ("contracts.omni","generator.omni","contracts.obc","generator.obc"):
        assert a["initial"]["files"][k]==digest(EXE.parent/k)==digest(EXE.parent/"fresh"/k)
    ai=get("lookup")
    assert ai["replayed"]==144 and ai["newModelCalls"]==0
    assert stable(ai["views"])==stable(read(PRIOR/"lookup.json")["views"])
    for grouped,k in [(False,"discovery"),(True,"grouped")]:
        assert review.evaluate(grouped)==read(PRIOR/(k+".json"))
    replayed=sum(get("history")["replayed"])+sum(get(k)["replayed"]for k in ("count","typed"))
    assert replayed==432
    print("PASS prior release, assemblies, value semantics, circuits and recorded replies",flush=True)
    r=get("coverage");counts=Counter()
    assert set(r["programs"])==set(get("wire")["programs"])|{"generator","contracts"}
    for k,row in get("wire")["programs"].items():
        item=r["programs"][k]
        assert item["sha256"]==get("corpus")["observations"]["byteIdentical"][k]["sha256"]
        assert sum(item["counts"].values())==row["instructionRows"]==row["writerTags"]
        counts.update(item["counts"])
    assert len(counts)==38 and sum(counts.values())==9036 and counts==r["corpus"]
    for name in ("generator","contracts"):
        image=EXE.parent/(name+".obc");doc=decode(image.read_bytes())
        assert doc["counts"]==r["programs"][name]["counts"]
        assert len(doc["links"])==a["stats"][name]["callEdges"]
        counts.update(doc["counts"])
    assert counts==r["total"]
    ext=get("runtime")
    assert set(ext["extra"])==set(r["missing"])==set(OPS)-counts.keys()
    assert len(OPS)==45 and len(ext["cases"])==10
    for item in ext["cases"].values():assert item["counts"][item["operation"]]>0
    for k,mod in [("coverage",cover),("runtime",runtime),("edge-tests",guards),("callers",links),("games",games)]:
        assert get(k)["binary"]==binary
        if replay:assert mod.run(new(k),)==get(k)
    assert len(get("wire")["faults"]["rejected"])==7 and len(get("guards")["refused"])==17
    assert len(get("edge-tests")["invalid"])==16
    assert get("callers")["multiple"]["sites"]==[1,2,1,64,2,0,0]
    assert get("callers")["multiple"]["info"]["newTargets"]==66
    series=get("games")["variants"]
    assert [(row["bonus"],row["scores"])for row in series]==[(i,[18+2*i,15+i,33+3*i])for i in range(6)]
    assert len(get("games")["mixed"]["rejected"])==12
    assert digest(links.SAMPLE)==get("games")["source"]
    for key,program in [("performance",perf),("linked-times",measure)]:
        record=get(key)
        assert record["binary"]==binary and record["before"]==digest(BEFORE)
        if program is perf:
            assert len(record["runs"])==56 and record["summary"]==perf.summary(record["runs"])
            for k,path in perf.jobs():assert record["files"][k]["source"]==digest(path)
        else:
            assert len(record["trials"])==32 and record["results"]==measure.summarize(record["trials"])
            assert record["image"]==series[2]["artifact"]
    print("PASS 45 instruction kinds, 40 malformed images, direct call sites, locked scores, timings",flush=True)
    assert web.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],variants=6,sites=3,page=digest(web.PAGE),externalRequests=0)
    pdf=PdfReader(PDF)
    text=[page.extract_text() for page in pdf.pages]
    assert len(text)==2 and all(x in text[0] for x in ("39점","42점")) and "45종" in text[1]
    line,=[s.strip()for s in text[0].splitlines() if s.startswith("./omnis.exe ")]
    assert line=="./omnis.exe "+web.COMMANDS[0]
    result=package.inspect(new("archive"))
    assert result==get("package") and len(result["files"])==62
    assert result["extra"][-1]==42 and len(result["extra"])+len(result["replies"])==22
    assert result["numberPairs"]==48
    print("PASS interactive page, PDF, archive, 22 commands and 48 arithmetic checks",flush=True)
    code=[*(ROOT/k for k in old["sourceSha256"]),PDF,DOC,EXE,ROOT/"build-portable.ps1",links.SAMPLE,
        ROOT/"tmp/pdfs/review_instruction.py",ROOT/"tests/instruction_map.html",
        *(ROOT/"tests"/(k+".py")for k in ("test_instruction","test_instruction_links","test_instruction_guards",
           "test_instruction_cover","test_instruction_runtime","test_instruction_games","check_instruction_map",
           "verify_instruction","package_instruction","decode_instructions","measure_instruction",
           "test_tasks","test_task_scopes","test_files")),
        *(EXE.parent/"fresh"/k for k in ("seed.exe","contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(p for p in (ROOT/"src").rglob("*")if p.is_file()and p.suffix in {".c",".h",".inc",".omni",".ps1"})]
    return dict(format="omnis-instruction-review/1",binary=binary,previous=previous["prior"],
          pinnedSourceCount=len(old["sourceSha256"]),pinnedOutputCount=len(old["outputSha256"]),
          replayedEdits=replayed,replayedLookups=ai["replayed"],newModelCalls=0,opcodes=len(OPS),
          archive=result["archive"],sourceSha256=hashes(ROOT,code),
          outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=verify(Path(d),"--replay"in sys.argv)
    if "--record"in sys.argv:save("verification",r)
    assert get("verification")==r
    print("PASS",digest(OUTPUT),len(r["sourceSha256"]),len(r["outputSha256"]))
