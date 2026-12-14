"""Offline verification of compiler, cross-version ledger, sealed replies and release.
--replay re-runs long regression suites. It never calls a model.
"""
from test_type_table import (ROOT,SOURCE,EXE,BEFORE,PRIOR,OUT,Path,json,save,get,read,sys,tempfile,
                          digest,checked,CHECKS,run,perf,measure,links,EXTRAS)
from verify_layout import stable
from verify_portable import hashes
from decode_instructions import OPS,SYMBOLS,decode
import package_type_table as package
import check_type_map as web
import test_native_find as native
import test_type_rows as tables
from test_type_table import OLDER
import review_type_table as review_ai
import trial_type_shapes as shapes
import test_type_reuse as reuse
import typed_questions as questions
import review_operand as review
import measure_body_profile as timing
import review_wire_query as query
import test_operand_codec as codec
from pypdf import PdfReader
from collections import Counter

PDF=ROOT/"output/pdf/OMNIS_자료형_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/TYPE-TABLE.md"
OUTPUT=OUT/"verification.json"

def verify(w,replay=False):
    def new(k):
        folder=w/k;folder.mkdir();return folder
    previous=get("previous/manifest")
    assert previous["prior"]==digest(PRIOR/"verification.json")
    old=read(PRIOR/"verification.json")
    assert len(previous["files"])==10 and old["binary"]==digest(BEFORE)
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
        if k not in ("ordinary","renew-positive","wire","guards"):
            assert stable(current)==stable(dict(before,binary=binary)),k
        if replay:assert stable(run(new(k),k))==stable(current),k
    a=get("renew-positive")
    assert a["initial"]==a["second"] and a["initial"]["plans"]==[3,16,33]
    assert len(a["source"])==51 and all(digest(SOURCE/k)==h for k,h in a["source"].items())
    before=read(PRIOR/"renew-positive.json")["source"]
    assert [k for k,v in a["source"].items()if v!=before[k]]==["lower/실행규격.omni"]
    assert get("ordinary")==dict(read(PRIOR/"ordinary.json"),binary=binary,builtins=get("ordinary")["builtins"])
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
    x=get("commands")
    assert x["binary"]==binary and x["prior"]==digest(BEFORE)
    assert len(x["samples"])==100 and timing.summarize(x["samples"])==x["summary"]
    assert len(get("corpus")["observations"]["byteIdentical"])==72
    assert get("hardware")["observations"]["inputs"]==2048
    assert len(get("native")["observations"]["programs"])==5
    assert get("rules")["matrix"]["valid"]==1728
    assert get("rows")["binary"]==get("rules")["binary"]==binary
    if replay:assert run(new("rows"),"rows")==get("rows")
    assert run(new("rules"),"rules")==get("rules")
    assert a["reader"]==digest(EXE.parent/"profile.obc")==digest(EXE.parent/"fresh/profile.obc")
    assert len(get("rules")["forged"])==27 and len(get("rules")["contracts"]["invalid"])==9
    assert len(get("rows")["cases"])==118 and get("rows")["stream"]==digest(EXE.parent/"stream.exe")
    e=get("evidence")
    assert len(e["cases"])==96 and set(e["opcodes"])==set(OPS) and e["stages"]==list(range(8))
    assert sum(e["opcodes"].values())==sum(x["instructions"]for x in e["cases"].values())==79629
    assert len(e["custom"]["invalid"])==16 and get("facts")["count"]==268
    assert run(new("evidence"),"evidence")==e and run(new("facts"),"facts")==get("facts")
    ledger=get("tables")
    assert tables.run(new("tables"))==ledger
    info=ledger["summary"]
    assert info["files"]==96 and info["words"]==3247 and info["chunks"]==133
    assert len(info["families"])==20 and sum(info["families"].values())==727
    assert len(ledger["boundaries"]["valid"])==12 and len(ledger["boundaries"]["invalid"])==35
    assert len(ledger["overrides"]["rejected"])==10
    print("PASS 20 type families, 727 entries, long names, split integers and overrides",flush=True)
    print("PASS 96 files, 268 synthetic cases, 16 invalid witnesses and 27 malformed images",flush=True)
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
    assert stable(run(new("controls"),"controls"))==stable(get("controls"))
    total=0
    for name,option in [("trial",False),("filter",True),("terms","terms")]:
        data=read(ROOT/"output/operand-0.23"/("operand-"+name+".json"))
        assert review.evaluate(option)==data
        total+=data["modelCalls"]
    assert total==240
    answers=query.evaluate()
    assert answers==read(OLDER/"query.json") and answers["modelCalls"]==192
    menu=query.evaluate(True)
    assert menu==read(OLDER/"menu.json") and menu["modelCalls"]==192 and len(menu["changed"])==10
    recorded=replayed+ai["replayed"]+total+answers["modelCalls"]+menu["modelCalls"]
    assert recorded==1200
    print("PASS 1200 historical answers and current Python and Omnis controls",flush=True)
    found=native.run(new("find"))
    assert found==get("find")
    outcomes=Counter(x.get("reason","found")for x in found["cross"]["replies"])
    assert outcomes==dict(found=16,E_MULTIPLE=4,E_MISSING=4)
    assert len(found["guards"]["crossBoundary"])==9
    durations=get("find-time")
    compare=native.measure(new("time"),1)
    assert compare["helper"]==durations["helper"]
    for row,now in zip(durations["cases"],compare["cases"],strict=True):
        assert native.summarize(row["samples"])==row["summary"] and len(row["samples"])==10
        assert row["paths"]==now["paths"] and row["index"]==now["index"]
    assert questions.prepare()==get("questions")
    real=review_ai.verify()
    assert stable(shapes.evaluate())==stable(get("shapes"))
    groups={**real["summary"],**get("shapes")["summary"]}
    logs=[*real["rows"],*get("shapes")["rows"]]
    assert len(logs)==192 and len(groups)==3
    calls=sum(len(r["attempts"])for r in logs)
    assert calls==252 and calls==sum(g["both"]["attempts"]for g in groups.values())
    assert len({(r["arm"],r["index"],r["model"],r["seed"])for r in logs})==192
    print("PASS direct selection and exact receipts for 192 real jobs",calls,"attempts",flush=True)
    cached=reuse.run(new("reuse"))
    assert cached==get("reuse") and cached["hits"]==120 and cached["newModelCalls"]==0
    assert cached["stale"]["oldQuery"]=="E_SNAPSHOT"
    print("PASS 120 cached views, 72 fresh and rejection of a stale query",flush=True)
    assert web.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],files=5,views=sum(len(f["rows"])for f in web.data()["files"]),
                              tasks=192,page=digest(web.PAGE),externalRequests=0)
    pdf=PdfReader(PDF)
    text=[page.extract_text()for page in pdf.pages]
    assert len(text)==2 and all(x in text[0]for x in ("--types","727","16비트")) and "192"in text[1]
    assert "./omnis.exe profile 입력.obc --types"in text[0]
    print("PASS exact queries, screen and PDF",flush=True)
    result=package.inspect(new("archive"))
    assert result==get("package") and len(result["files"])==77
    assert result["extra"][-1]==42 and sum(len(result[k])for k in ("replies","extra","operands","lists","profiles","reasons","types"))==48
    assert result["numberPairs"]==48
    print("PASS release archive, 48 commands and 48 exact arithmetic cases",flush=True)
    code=[*(ROOT/k for k in old["sourceSha256"]),PDF,DOC,EXE,EXE.parent/"stream.exe",EXE.parent/"profile.obc",
        ROOT/"tmp/pdfs/review_type_table.py",ROOT/"tests/type_table_map.html",ROOT/"tests/build-type-stream.ps1",
        *(ROOT/"tests"/(k+".py")for k in ("test_type_table","test_type_rows","test_native_find",
             "typed_questions","typed_gold","review_type_table","trial_type_table","trial_type_shapes",
             "package_type_table","check_type_map","verify_type_table","test_type_reuse")),
        EXE.parent/"fresh/profile.obc",
        *(EXE.parent/"fresh"/k for k in ("seed.exe","contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(EXE.parent/k for k in ("contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(p for p in (ROOT/"src").rglob("*")if p.is_file()and p.suffix in {".c",".h",".inc",".omni",".ps1"})]
    return dict(format="omnis-type-table-review/1",binary=binary,previous=previous["prior"],
          pinnedSourceCount=len(old["sourceSha256"]),pinnedOutputCount=len(old["outputSha256"]),
          replayedEdits=replayed,replayedLookups=recorded-replayed,newModelCalls=calls,exact=outcomes,typeRows=info,ai={k:v["both"]["correct"]for k,v in groups.items()},opcodes=len(OPS),
          primitiveKinds=len(SYMBOLS),literalForms=5+64,
          archive=result["archive"],sourceSha256=hashes(ROOT,code),
          outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=verify(Path(d),"--replay"in sys.argv)
    if "--record"in sys.argv:save("verification",r)
    assert get("verification")==r
    print("PASS",digest(OUTPUT),len(r["sourceSha256"]),len(r["outputSha256"]))
