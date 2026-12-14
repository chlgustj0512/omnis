"""Offline verification of compiler, cross-version ledger, sealed replies and release.
--replay re-runs long regression suites. It never calls a model.
"""
from test_requirements import (ROOT,SOURCE,EXE,BEFORE,PRIOR,OUT,Path,json,save,get,read,sys,tempfile,
                          digest,checked,CHECKS,run,perf,measure,links,EXTRAS)
from verify_layout import stable
from verify_portable import hashes
from decode_instructions import OPS,SYMBOLS,decode
import package_requirements as package
import check_requirements_map as web
import test_body_evidence as body
import test_body_facts as facts
import test_typed_lookup as typed
import test_common_table as tables
import review_operand as review
import measure_body_profile as timing
import review_wire_query as query
import test_operand_codec as codec
from pypdf import PdfReader
from collections import Counter

PDF=ROOT/"output/pdf/OMNIS_필요기능_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/REQUIREMENTS.md"
OUTPUT=OUT/"verification.json"

def verify(w,replay=False):
    def new(k):
        folder=w/k;folder.mkdir();return folder
    previous=get("previous/manifest")
    assert previous["prior"]==digest(PRIOR/"verification.json")
    old=read(PRIOR/"verification.json")
    assert len(previous["files"])==8 and old["binary"]==digest(BEFORE)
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
    assert sum(e["opcodes"].values())==sum(x["instructions"]for x in e["cases"].values())==75771
    assert len(e["custom"]["invalid"])==16 and get("facts")["count"]==268
    assert body.run(new("evidence"))==e and facts.run()==get("facts")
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
    assert answers==read(PRIOR/"query.json") and answers["modelCalls"]==192
    menu=query.evaluate(True)
    assert menu==read(PRIOR/"menu.json") and menu["modelCalls"]==192 and len(menu["changed"])==10
    recorded=replayed+ai["replayed"]+total+answers["modelCalls"]+menu["modelCalls"]
    assert recorded==1200
    print("PASS 1200 historical answers and current Python and Omnis controls",flush=True)
    choices=get("typed-lookup")
    assert stable(typed.run(new("choices")))==stable(choices)
    outcomes=Counter(x["reply"].get("reason","found")for x in choices["cases"])
    assert outcomes==dict(found=16,E_MULTIPLE=4,E_MISSING=4)
    assert choices["modelCalls"]==0
    for key,n in (("projected",11),("repeated",9)):
        tables.verify(new(key),key)
        y=get(key)
        assert y["modelCalls"]==0 and len(y["errors"])==9
        assert sum(c["auto"]["call"]=="공통표"for c in y["cases"])==n
        assert sum(len(c["samples"])for c in y["cases"])==288
    reduced=y["cases"]
    for unit in ("o200k_base","cl100k_base","qwen"):
        assert all(c["auto"]["internal"][unit]<=c["rows"]["internal"][unit] for c in reduced)
    tokens={mode:{k:sum(c[k][mode]["o200k_base"]for c in reduced)for k in ("rows","auto")}for mode in ("internal","complete")}
    assert tokens==dict(internal=dict(rows=11390,auto=6407),complete=dict(rows=29895,auto=24912))
    assert web.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],queries=8,programs=7,features=16,page=digest(web.PAGE),externalRequests=0)
    pdf=PdfReader(PDF)
    text=[page.extract_text()for page in pdf.pages]
    assert len(text)==2 and all(x in text[0]for x in ("profile","1-6-2-3","96")) and "6,407"in text[1]
    assert all("./omnis.exe "+x in text[0]for x in package.COMMANDS[:2])
    print("PASS exact queries, handoff counts, screen and PDF",flush=True)
    result=package.inspect(new("archive"))
    assert result==get("package") and len(result["files"])==70
    assert result["extra"][-1]==42 and sum(len(result[k])for k in ("replies","extra","operands","lists","profiles","reasons"))==42
    assert result["numberPairs"]==48
    print("PASS release archive, 42 commands and 48 exact arithmetic cases",flush=True)
    code=[*(ROOT/k for k in old["sourceSha256"]),PDF,DOC,EXE,EXE.parent/"stream.exe",EXE.parent/"profile.obc",
        ROOT/"tmp/pdfs/review_requirements.py",ROOT/"tests/requirements_map.html",ROOT/"tests/build-requirements-stream.ps1",
        *(ROOT/"tests"/(k+".py")for k in ("test_requirements","test_body_evidence","test_body_facts",
             "measure_body_profile","test_typed_lookup","test_common_table","package_requirements",
             "check_requirements_map","verify_requirements")),
        EXE.parent/"fresh/profile.obc",
        *(EXE.parent/"fresh"/k for k in ("seed.exe","contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(EXE.parent/k for k in ("contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(p for p in (ROOT/"src").rglob("*")if p.is_file()and p.suffix in {".c",".h",".inc",".omni",".ps1"})]
    return dict(format="omnis-requirements-review/1",binary=binary,previous=previous["prior"],
          pinnedSourceCount=len(old["sourceSha256"]),pinnedOutputCount=len(old["outputSha256"]),
          replayedEdits=replayed,replayedLookups=recorded-replayed,newModelCalls=0,exact=outcomes,localTokens=tokens,opcodes=len(OPS),
          primitiveKinds=len(SYMBOLS),literalForms=5+64,
          archive=result["archive"],sourceSha256=hashes(ROOT,code),
          outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=verify(Path(d),"--replay"in sys.argv)
    if "--record"in sys.argv:save("verification",r)
    assert get("verification")==r
    print("PASS",digest(OUTPUT),len(r["sourceSha256"]),len(r["outputSha256"]))
