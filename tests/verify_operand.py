"""Offline verification of compiler, cross-version ledger, sealed replies and release.
--replay re-runs long regression suites. It never calls a model.
"""
from test_operand import (ROOT,SOURCE,EXE,BEFORE,PRIOR,OUT,Path,json,save,get,read,sys,tempfile,
                          digest,checked,CHECKS,run,perf,measure,links,EXTRAS)
from verify_layout import stable
from verify_portable import hashes
from decode_instructions import OPS,SYMBOLS,decode
import package_operand as package
import check_operand_map as web
import review_operand as review
import measure_operand as crossover
import operand_controls as controls
import operand_delta as delta
import test_operand_view as view
import test_operand_codec as codec
from pypdf import PdfReader
from collections import Counter

PDF=ROOT/"output/pdf/OMNIS_피연산자_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/OPERAND.md"
OUTPUT=OUT/"verification.json"

def verify(w,replay=False):
    def new(k):
        folder=w/k;folder.mkdir();return folder
    previous=get("previous/manifest")
    assert previous["prior"]==digest(PRIOR/"verification.json")
    old=read(PRIOR/"verification.json")
    assert len(previous["files"])==9 and old["binary"]==digest(BEFORE)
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
    assert a["initial"]==a["second"] and a["initial"]["plans"]==[3,16,32]
    assert len(a["source"])==50 and all(digest(SOURCE/k)==h for k,h in a["source"].items())
    assert json.loads(checked(EXE,"builtins").stdout)==get("ordinary")["builtins"]
    for k in ("contracts.omni","generator.omni","contracts.obc","generator.obc"):
        assert a["initial"]["files"][k]==digest(EXE.parent/k)==digest(EXE.parent/"fresh"/k)
    ai=get("lookup")
    assert ai["replayed"]==144 and ai["newModelCalls"]==0
    assert stable(ai["views"])==stable(read(PRIOR/"lookup.json")["views"])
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
    for k in EXTRAS:
        assert get(k)["binary"]==binary
        if replay and k!="linked-times":assert run(new(k),k)==get(k)
    for k,row in get("wire")["programs"].items():
        for kind,value in read(PRIOR/"wire.json")["programs"][k].items():assert row[kind]==value
        c=r["programs"][k]["counts"]
        for kind in ("unary","binary","constant"):
            field=("literal"if kind=="constant"else kind)+"Rows"
            assert row[field]==c.get(kind,0)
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
    x=get("cross")
    assert x["binary"]==binary and x["before"]==digest(BEFORE)
    assert x["program"]==get("performance")["files"]["numbers"]
    assert x["rules"]=={k:digest(p)for k,p in crossover.RULES.items()}
    assert x["summary"]==crossover.summarize(x["rows"])
    assert len(get("corpus")["observations"]["byteIdentical"])==72
    assert get("hardware")["observations"]["inputs"]==2048
    assert len(get("native")["observations"]["programs"])==5
    print("PASS 45 instruction kinds, 40 malformed checker images, direct calls and crossover",flush=True)

    z=get("codec")
    assert z["binary"]==binary and len(z["errors"])==10 and len(z["faults"])==16
    assert sorted({sym for sym,n,count in z["forms"]["forms"]})==sorted(SYMBOLS)
    assert len(SYMBOLS)==43 and len(z["forms"]["forms"])==45
    assert z["width"]["answers"]==[a for t,e,a in codec.widths()]
    assert z["special"]["answers"]==[a for t,e,a in codec.special()]
    assert z["forms"]["answers"]==[a for t,e,a in codec.forms()]
    if replay:assert z==codec.run(new("codec"))
    assert stable(view.queries(new("panel")))==stable(get("operand-view"))
    assert stable(controls.compare(new("controls")))==stable(get("controls"))
    assert delta.run(new("delta"))==get("delta")
    print("PASS operator forms, literal cases, 15 views, Python controls, 3 single-value changes",flush=True)
    total=0
    for name,option in [("trial",False),("filter",True),("terms","terms")]:
        data=get("operand-"+name)
        assert review.evaluate(option)==data
        total+=data["modelCalls"]
    assert total==240
    assert web.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],markers=15,units=4,page=digest(web.PAGE),externalRequests=0)
    pdf=PdfReader(PDF)
    text=[page.extract_text() for page in pdf.pages]
    assert len(text)==2 and all(x in text[0] for x in ("9/4","14번")) and "68토큰"in text[1]
    cmd,=[l.strip()for l in text[0].splitlines()if l.startswith("./omnis.exe ")]
    assert cmd=="./omnis.exe "+web.COMMANDS[0]
    print("PASS recorded request hashes, 240 stored replies, offline page and selectable PDF",flush=True)
    result=package.inspect(new("archive"))
    assert result==get("package") and len(result["files"])==66
    assert result["extra"][-1]==42 and sum(len(result[k])for k in ("replies","extra","operands","lists"))==31
    assert result["numberPairs"]==48
    print("PASS release archive, 31 commands and 48 arithmetic checks",flush=True)
    code=[*(ROOT/k for k in old["sourceSha256"]),PDF,DOC,EXE,
        ROOT/"tmp/pdfs/review_operand.py",ROOT/"tests/operand_map.html",
        *(ROOT/"tests"/(k+".py")for k in ("test_operand","test_operand_view","test_operand_codec",
           "operand_lookup","trial_operand","trial_operand_filter","trial_operand_terms","operand_expected",
           "review_operand","operand_controls","operand_delta","measure_operand",
           "verify_operand","package_operand","check_operand_map","decode_instructions",
           "review_representation","review_layout","review_restore","trial_count","trial_restore","trial_arguments",
           "source_fixture","review_fold_file")),
        *(ROOT/"experiments/ai_view"/k for k in ("model_trials.py","benchmark.py")),
        *(EXE.parent/"fresh"/k for k in ("seed.exe","contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(EXE.parent/k for k in ("contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(p for p in (ROOT/"src").rglob("*")if p.is_file()and p.suffix in {".c",".h",".inc",".omni",".ps1"})]
    return dict(format="omnis-operand-review/1",binary=binary,previous=previous["prior"],
          pinnedSourceCount=len(old["sourceSha256"]),pinnedOutputCount=len(old["outputSha256"]),
          replayedEdits=replayed,replayedLookups=ai["replayed"],newModelCalls=total,opcodes=len(OPS),
          primitiveKinds=len(SYMBOLS),literalForms=5+64,
          archive=result["archive"],sourceSha256=hashes(ROOT,code),
          outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=verify(Path(d),"--replay"in sys.argv)
    if "--record"in sys.argv:save("verification",r)
    assert get("verification")==r
    print("PASS",digest(OUTPUT),len(r["sourceSha256"]),len(r["outputSha256"]))
