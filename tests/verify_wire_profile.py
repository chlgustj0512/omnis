"""Offline verification of compiler, cross-version ledger, sealed replies and release.
--replay re-runs long regression suites. It never calls a model.
"""
from test_wire_profile import (ROOT,SOURCE,EXE,BEFORE,PRIOR,OUT,Path,json,save,get,read,sys,tempfile,
                          digest,checked,CHECKS,run,perf,measure,links,EXTRAS)
from verify_layout import stable
from verify_portable import hashes
from decode_instructions import OPS,SYMBOLS,decode
import package_wire_profile as package
import check_wire_map as web
import check_wire_cost as costs
import review_operand as review
import test_wire_rules as rules
import test_wire_rows as rows
import test_wire_controls as controls
import time_wire_probes as probes
import measure_wire_rows as timing
import review_wire_query as query
import test_operand_codec as codec
from pypdf import PdfReader
from collections import Counter

PDF=ROOT/"output/pdf/OMNIS_실행규격_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/WIRE-PROFILE.md"
OUTPUT=OUT/"verification.json"

def verify(w,replay=False):
    def new(k):
        folder=w/k;folder.mkdir();return folder
    previous=get("previous/manifest")
    assert previous["prior"]==digest(PRIOR/"verification.json")
    old=read(PRIOR/"verification.json")
    assert len(previous["files"])==14 and old["binary"]==digest(BEFORE)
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
    assert a["initial"]==a["second"] and a["initial"]["plans"]==[3,16,33]
    assert len(a["source"])==51 and all(digest(SOURCE/k)==h for k,h in a["source"].items())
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
    x=get("contrast")
    assert x["binary"]==binary and x["before"]==digest(rules.STREAM)
    assert x["files"]==get("performance")["files"] and x["summary"]==perf.summary(x["runs"])
    assert len(x["startup"])==50 and timing.summary(x["startup"])==x["commands"]
    assert len(get("corpus")["observations"]["byteIdentical"])==72
    assert get("hardware")["observations"]["inputs"]==2048
    assert len(get("native")["observations"]["programs"])==5
    probe=get("probes")
    assert len(probe["rows"])==24 and probes.summarize(probe["rows"])==probe["summary"]
    assert probe["probes"]=={k:digest(probes.PROBE/k/"clock.exe")for k in probes.VERSIONS}
    print("PASS contrast, timing summaries, differential decoding",flush=True)
    for k,test in (("rows",rows),("rules",rules)):
        r=get(k)
        assert r["binary"]==binary
        if replay:assert test.run(new(k))==r
    assert a["reader"]==digest(rules.READER)==digest(EXE.parent/"fresh/profile.obc")
    assert rules.report(rules.READER)==get("rules")["examples"]["profile"]
    assert rules.matrix(new("table"))==get("rules")["matrix"]
    assert len(get("rules")["forged"])==27 and len(get("rules")["contracts"]["invalid"])==9
    assert len(get("rows")["cases"])==118 and get("rows")["stream"]==digest(rules.STREAM)
    print("PASS profile and rows",flush=True)
    z=get("codec")
    assert z["binary"]==binary and len(z["errors"])==10 and len(z["faults"])==16
    assert sorted({sym for sym,n,count in z["forms"]["forms"]})==sorted(SYMBOLS)
    assert len(SYMBOLS)==43 and len(z["forms"]["forms"])==45
    assert z["width"]["answers"]==[a for t,e,a in codec.widths()]
    assert z["special"]["answers"]==[a for t,e,a in codec.special()]
    assert z["forms"]["answers"]==[a for t,e,a in codec.forms()]
    if replay:assert z==run(new("codec"),"codec")
    assert stable(run(new("panel"),"operand-view"))==stable(get("operand-view"))
    assert get("operand-view")["views"]==read(PRIOR/"operand-view.json")["views"]
    assert stable(controls.run(new("controls")))==stable(get("controls"))
    total=0
    for name,option in [("trial",False),("filter",True),("terms","terms")]:
        data=read(PRIOR/("operand-"+name+".json"))
        assert review.evaluate(option)==data
        total+=data["modelCalls"]
    assert total==240
    answers=query.evaluate()
    assert answers==get("query") and answers["modelCalls"]==192
    assert web.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],examples=5,page=digest(web.PAGE),externalRequests=0)
    menu=query.evaluate(True)
    assert menu==get("menu") and menu["modelCalls"]==192 and len(menu["changed"])==10
    assert costs.PAGE.read_bytes()==costs.render()
    assert get("cost-screen")==dict(widths=[360,1080],answers=384,filters=16,page=digest(costs.PAGE),externalRequests=0)
    pdf=PdfReader(PDF)
    text=[page.extract_text()for page in pdf.pages]
    assert len(text)==2 and all(x in text[0]for x in ("profile","1,728","별.obc")) and "384"in text[1]
    assert all("./omnis.exe "+x in text[0]for x in package.COMMANDS[:3])
    print("PASS 816 prior replies, 384 fresh replies, map and PDF",flush=True)
    result=package.inspect(new("archive"))
    assert result==get("package") and len(result["files"])==68
    assert result["extra"][-1]==42 and sum(len(result[k])for k in ("replies","extra","operands","lists","profiles"))==37
    assert result["numberPairs"]==48
    print("PASS release archive, 37 commands and 48 exact arithmetic cases",flush=True)
    code=[*(ROOT/k for k in old["sourceSha256"]),PDF,DOC,EXE,rules.STREAM,rules.READER,
        ROOT/"tmp/pdfs/review_wire_profile.py",ROOT/"tests/wire_map.html",ROOT/"tests/wire_cost.html",
        ROOT/"tests/build-wire-probes.ps1",ROOT/"tests/build-wire-stream.ps1",
        *(probes.PROBE/k/"clock.exe"for k in probes.VERSIONS),
        *(ROOT/"tests"/(k+".py")for k in ("test_wire_profile","test_wire_rules","test_wire_rows","stage_wire_profile",
             "time_wire_probes","measure_wire_rows","package_wire_profile","trial_wire_query","review_wire_query",
             "wire_expected","test_wire_controls","check_wire_map","check_wire_cost","trial_wire_menu","verify_wire_profile")),
        EXE.parent/"fresh/profile.obc",
        *(EXE.parent/"fresh"/k for k in ("seed.exe","contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(EXE.parent/k for k in ("contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(p for p in (ROOT/"src").rglob("*")if p.is_file()and p.suffix in {".c",".h",".inc",".omni",".ps1"})]
    return dict(format="omnis-wire-review/1",binary=binary,previous=previous["prior"],
          pinnedSourceCount=len(old["sourceSha256"]),pinnedOutputCount=len(old["outputSha256"]),
          replayedEdits=replayed,replayedLookups=ai["replayed"]+total,newModelCalls=answers["modelCalls"]+menu["modelCalls"],opcodes=len(OPS),
          primitiveKinds=len(SYMBOLS),literalForms=5+64,
          archive=result["archive"],sourceSha256=hashes(ROOT,code),
          outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=verify(Path(d),"--replay"in sys.argv)
    if "--record"in sys.argv:save("verification",r)
    assert get("verification")==r
    print("PASS",digest(OUTPUT),len(r["sourceSha256"]),len(r["outputSha256"]))
