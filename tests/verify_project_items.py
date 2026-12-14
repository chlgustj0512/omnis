"""Independent release check. No new model requests. --replay repeats older long suites too."""
from test_project_items import (ROOT,OUT,PRIOR,OLDER,SOURCE,EXE,BEFORE,Path,tempfile,json,save,get,read,
       digest,checked,sys,run,perf,measure,CHECKS,EXTRAS)
from verify_portable import hashes
from verify_layout import stable
from decode_instructions import OPS,SYMBOLS,decode
from pypdf import PdfReader
from collections import Counter
import measure_body_profile as commands
import project_history as history
import check_project_items as proof
import check_item_policy as policy
import review_project_items as compare
import bench_project_items as bench
import check_project_map as web
import package_project_items as pkg
import check_project_scope as scope
import trial_unseen as trial
import holdout_unseen as cases
import review_operand as reviews
import review_wire_query as queries
import test_operand_codec as codec

PDF=ROOT/"output/pdf/OMNIS_연결수정_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/PROJECT-ITEMS.md"
OUTPUT=OUT/"verification.json"

def verify(w,replay):
    def new(k):
        p=w/k;p.mkdir();return p
    previous=get("previous/manifest");old=read(PRIOR/"verification.json")
    assert previous["prior"]==digest(PRIOR/"verification.json")
    assert len(previous["files"])==7 and old["binary"]==digest(BEFORE)
    for k,h in old["sourceSha256"].items():
        p=OUT/"previous"/k if k in previous["files"]else ROOT/k
        assert digest(p)==h==previous["files"].get(k,h),k
    for k,h in old["outputSha256"].items():assert digest(PRIOR/k)==h,k
    binary=digest(EXE);assert binary==digest(pkg.COPY)
    for k in (*CHECKS,*EXTRAS,"codec","operand-view","rules","rows","controls","evidence","facts"):
        v=get(k)
        assert v["binary"]==binary,k
        if k in CHECKS and k not in ("ordinary","renew-positive","wire","guards"):
            assert stable(v)==stable(dict(read(PRIOR/(k+".json")),binary=binary)),k
        if (replay and k!="linked-times")or k in ("rules","facts","controls"):
            assert stable(run(new("repeat-"+k),k))==stable(v),k
    a=get("renew-positive")
    assert a["initial"]==a["second"] and a["initial"]["plans"]==[3,16,33]
    assert len(a["source"])==51 and all(digest(SOURCE/k)==h for k,h in a["source"].items())
    assert [k for k,h in read(PRIOR/"renew-positive.json")["source"].items()if a["source"][k]!=h]==["lower/실행규격.omni"]
    assert json.loads(checked(EXE,"builtins").stdout)==get("ordinary")["builtins"]
    builds=["contracts.omni","generator.omni","contracts.obc","generator.obc","profile.obc"]
    for k in builds:
        assert (a["reader"]if k=="profile.obc"else a["initial"]["files"][k])==digest(EXE.parent/k)==digest(EXE.parent/"fresh"/k)
    corpus=get("corpus")["observations"]["byteIdentical"];coverage=get("coverage")
    assert len(corpus)==72 and get("hardware")["observations"]["inputs"]==2048
    assert len(get("native")["observations"]["programs"])==5
    counts=Counter()
    for k,row in get("wire")["programs"].items():
        assert all(row[f]==v for f,v in read(PRIOR/"wire.json")["programs"][k].items())
        item=coverage["programs"][k];assert item["sha256"]==corpus[k]["sha256"]
        assert sum(item["counts"].values())==row["instructionRows"]==row["writerTags"]
        counts.update(item["counts"])
    assert sum(counts.values())==9036 and counts==coverage["corpus"]
    for name in ("generator","contracts"):
        doc=decode((EXE.parent/(name+".obc")).read_bytes())
        assert doc["counts"]==coverage["programs"][name]["counts"]
        assert len(doc["links"])==a["stats"][name]["callEdges"]
        counts.update(doc["counts"])
    assert counts==coverage["total"] and set(get("runtime")["extra"])==set(OPS)-counts.keys()
    assert len(get("wire")["faults"]["rejected"])==7 and len(get("guards")["refused"])==17
    assert get("rules")["matrix"]["valid"]==1728 and len(get("rules")["forged"])==27
    assert len(get("rules")["contracts"]["invalid"])==9 and len(get("rows")["cases"])==118
    assert get("rows")["stream"]==digest(EXE.parent/"stream.exe")
    e=get("evidence");headers=get("functions");types=get("tables")
    assert len(e["cases"])==96 and set(e["opcodes"])==set(OPS) and e["stages"]==list(range(8))
    assert sum(e["opcodes"].values())==sum(c["instructions"]for c in e["cases"].values())==82249
    assert len(e["custom"]["invalid"])==16 and get("facts")["count"]==268
    assert headers["summary"]==dict(files=96,functions=557,words=6525,chunks=194,inputs=814,locals=994,instructions=82249,versions={"1":78,"2":17,"3":1})
    for k,x in headers["tables"].items():
        assert sum(v["instructions"]for v in x["rows"])==e["cases"][k]["instructions"]
    families=read(PRIOR/"tables.json")["summary"]["families"]
    families["record"]+=4
    families["result"]+=2
    families["list"]+=2
    assert types["summary"]==dict(files=96,words=3405,chunks=138,families=families)
    for x,invalid,rejected in [(types,35,10),(headers,34,8)]:
        assert len(x["boundaries"]["invalid"])==invalid and len(x["overrides"]["rejected"])==rejected
    assert len(get("edge-tests")["invalid"])==16 and len(get("games")["mixed"]["rejected"])==12
    assert [(r["bonus"],r["scores"])for r in get("games")["variants"]]==[(i,[18+2*i,15+i,33+3*i])for i in range(6)]
    for k,fkey,metric,n,summarize in [("performance","runs","summary",56,perf.summary),("linked-times","trials","results",32,measure.summarize),
                                 ("commands","samples","summary",100,commands.summarize)]:
        v=get(k);assert (v.get("before")or v.get("prior"))==digest(BEFORE)
        assert len(v[fkey])==n and v[metric]==summarize(v[fkey])
    print("PASS pinned predecessor, compiler, CPU, hardware, timing, types and functions",flush=True)
    z=get("codec")
    assert len(z["errors"])==10 and len(z["faults"])==16
    assert sorted({sym for sym,n,count in z["forms"]["forms"]})==sorted(SYMBOLS)
    for tag,fn in (("width",codec.widths),("special",codec.special),("forms",codec.forms)):
        assert z[tag]["answers"]==[ans for _,_,ans in fn()]
    replayed=sum(get("history")["replayed"])+sum(get(k)["replayed"]for k in ("count","typed"))+get("lookup")["replayed"]
    assert replayed==576
    for k,arg in [("trial",False),("filter",True),("terms","terms")]:
        r=reviews.evaluate(arg);assert r==read(ROOT/"output/operand-0.23"/("operand-"+k+".json"))
        replayed+=r["modelCalls"]
    for k in ("query","menu"):
        r=queries.evaluate(k=="menu");assert r==read(OLDER/(k+".json"));replayed+=r["modelCalls"]
    assert replayed==1200
    for k in (*history.previous.SUITE,"proof","flows","comparison"):
        if k=="timing":
            for v in get(k)["cases"].values():
                assert len(v["samples"])==14 and history.previous.queries.summary(v["samples"])==v["summary"]
            continue
        if replay or k not in ("functions","tables","queries","literals"):
            assert stable(history.run(new(k),k))==stable(get(k)),k
        history.compare(k,get(k))
    count=sum(len(r["attempts"])for r in get("ai")["rows"])+get("paired")["modelCalls"]+get("comparison")["trials"]["both"]["calls"]
    assert count==301
    print("PASS prior selection, types, signatures, async and single edits",flush=True)
    assert proof.tests(new("transaction"))==get("transactions")
    assert scope.run(new("scope"))==get("scope")
    assert policy.run(new("policy"))==get("policy")
    x=get("selection")
    assert stable(compare.review())==stable(x)and x["modelCalls"]==127
    for k,v in get("batch")["cases"].items():assert v["summary"]==bench.summary(v["rows"])
    if replay:assert stable(bench.run(new("bench")))==stable(get("batch"))
    assert digest(trial.LOCK)==cases.PIN and digest(Path(cases.__file__))==read(trial.SUITE)["builder"]
    assert trial.controls(new("control"))["wrongTwin"]==1
    r=trial.play()
    assert r==get("unseen")and r["episodes"]==56
    print("PASS 38 blocked changes, 14 policy checks, 96 previews and 56 complete trial replays",flush=True)
    assert web.PAGE.read_bytes()==web.render()
    screen=dict(widths=[360,1080],episodes=56,tasks=14,externalRequests=0,page=digest(web.PAGE))
    assert get("screen")==screen
    package=pkg.inspect(new("release"))
    assert package==get("package") and len(package["files"])==99 and package["numberPairs"]==48
    assert sum(len(package[k])for k in ("replies","extra","operands","lists","profiles","reasons","types","signatures","direct"))==54
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2 and all(s in pages[0]for s in pkg.steps())and "2-3-1-87"in pages[1]
    code=[*(ROOT/k for k in old["sourceSha256"]),PDF,DOC,EXE,EXE.parent/"stream.exe",
          ROOT/"docs/implementation/AI-EDIT-PLAN.md",ROOT/"tmp/pdfs/review_project_items.py",
          ROOT/"tests/project_items_map.html",ROOT/"tests/build-project-items-stream.ps1",
          *(ROOT/"tests"/(k+".py")for k in ("test_project_items","project_history","project_market","trial_project_items",
             "review_project_items","bench_project_items","check_project_scope","check_project_items","check_item_policy",
             "package_project_items","check_project_map","verify_project_items","trial_unseen","unseen_edit","holdout_unseen")),
          *(EXE.parent/"fresh"/k for k in ("seed.exe",*builds)),*(EXE.parent/k for k in builds),
          *(p for p in (ROOT/"src").rglob("*")if p.is_file()and p.suffix in {".c",".h",".inc",".omni",".ps1"})]
    return dict(format="omnis-project-items-review/1",binary=binary,previous=previous["prior"],archive=package["archive"],
        pinnedSourceCount=len(old["sourceSha256"]),pinnedOutputCount=len(old["outputSha256"]),
        functionTable=headers["summary"],replayedModelReplies=replayed+count,previewModelCalls=x["modelCalls"],
        firstUse=r["summary"],sourceSha256=hashes(ROOT,code),
        outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=verify(Path(d),"--replay"in sys.argv)
    if "--record"in sys.argv:save("verification",r)
    assert get("verification")==r
    print("PASS",digest(OUTPUT),len(r["sourceSha256"]),len(r["outputSha256"]))
