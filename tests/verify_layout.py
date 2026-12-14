"""Verify both pinned releases, compiler, discovery trials, example, page and PDF.
--replay also regenerates the example graphs and all deterministic test suites.
No model service is required for verification.
"""
from test_layout import (ROOT,OUT,PRIOR,EXE,BEFORE,ALL,SOURCE,get,save,read,digest,checked,sys,
                         tempfile,Path,run,json,prior,perf)
from verify_portable import hashes
from statistics import median
from pypdf import PdfReader
import test_layout_guards as guards
import test_layout_trace as trace
import check_layout_map as web
import check_lookup_map as answers
import package_layout as release
import trial_layout as trial
import review_layout as review

PDF=ROOT/"output/pdf/OMNIS_실행배치_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/LAYOUT.md"
OUTPUT=OUT/"verification.json"

def stable(obj):
    if isinstance(obj,list):return [stable(x) for x in obj]
    if isinstance(obj,dict):return {k:stable(x) for k,x in obj.items() if k not in ("ms","peakWorkingSet")}
    return obj

def verify(w,replay=False):
    def new(k):
        p=w/k;p.mkdir();return p
    old=get("previous/manifest")
    assert old["prior"]==digest(PRIOR/"verification.json")
    prev=prior.get("verification")
    assert len(old["files"])==8
    for k,h in old["files"].items():assert digest(OUT/"previous"/k)==h,k
    for k,h in prev["sourceSha256"].items():
        path=OUT/"previous"/k if k in old["files"] else ROOT/k
        assert digest(path)==h,k
    for k,h in prev["outputSha256"].items():assert digest(PRIOR/k)==h,k
    assert digest(BEFORE)==prev["binary"]
    binary=digest(EXE)
    assert digest(release.COPY)==binary
    for name in ALL:
        live=get(name)
        assert live["binary"]==binary
        if name not in ("renew-positive","ordinary","wire","count","typed"):
            assert live==dict(prior.get(name),binary=binary),name
        if replay:assert run(new(name),name)==live,name
    for name in ("count","typed"):
        previous=prior.get(name)
        assert get(name)["liveCalls"]==0 and get(name)["replayed"]==previous["modelCalls"]==96
        for arm,group in get(name)["outcomes"].items():
            assert all(v==previous["summary"][arm]["both"][k] for k,v in group.items())
    replayed=sum(get("history")["replayed"])+sum(get(k)["replayed"]for k in ("count","typed"))
    assert replayed==432 and get("history")["newModelCalls"]==0
    r=get("renew-positive")
    assert r["initial"]==r["second"] and r["initial"]["plans"]==[3,16,30]
    assert len(r["source"])==48 and all(digest(SOURCE/k)==h for k,h in r["source"].items())
    assert json.loads(checked(EXE,"builtins").stdout)==get("ordinary")["builtins"]
    for name in ("contracts","generator"):
        for ending in ("obc","omni"):
            k=name+"."+ending
            assert digest(EXE.parent/k)==r["initial"]["files"][k]==digest(EXE.parent/"fresh"/k)
    wire=get("wire")
    assert len(wire["programs"])==len(get("corpus")["observations"]["byteIdentical"])==72
    assert wire["direct"]==prior.get("wire")["direct"] and len(wire["faults"]["rejected"])==7
    assert all(wire["totals"][k]==v for k,v in prior.get("wire")["totals"].items() if k!="writerBatches")
    g=get("guards")
    assert g["binary"]==binary and len(g["refused"])==17
    assert g["limits"]["over"]==4097 and g["limits"]["nodes"]["stats"]["keptLocations"]==4096
    speed=get("performance")
    assert speed["binary"]==binary and speed["before"]==digest(BEFORE)
    assert speed["summary"]==perf.summary(speed["runs"]) and len(speed["runs"])==56
    for k,path in perf.jobs():assert speed["files"][k]["source"]==digest(path)
    a=get("trace")
    assert a["binary"]==binary and len(a["recursive"])==9
    assert trace.query(*trace.example())==a["league"]["full"]
    assert trace.query(*trace.example(),"--why",release.WHY)["path"]==a["league"]["selected"]
    assert all(v["stats"]["movedCalls"]==4 for v in a["task"])
    medians={}
    for n in (3,24,97):
        group=[c for c in a["recursive"] if c["n"]==n]
        assert [c["salt"] for c in group]==[0,1,2]
        medians[str(n)]={key:{arm:median(c["measured"][arm]["tokens"][key]for c in group)
            for arm in ("all","target","summary")} for key in ("o200k_base","cl100k_base","qwen")}
    assert medians["97"]["o200k_base"]==dict(all=10116,target=1523,summary=273)
    if replay:
        assert guards.run(new("guards"))==g
        assert stable(trace.run(new("trace")))==stable(a)
        assert stable(trial.generate(new("trial")))==stable(get("lookup"))
    print("PASS previous snapshot, compatibility, wire, guards and layout",flush=True)
    assert get("lookup")["binary"]==binary and get("lookup")["views"]["0"]["document"]==a["league"]["full"]
    assert review.evaluate()==get("discovery")
    assert review.evaluate(True)==get("grouped")
    from layout_lookup import grouped,restore
    for n in (0,3,24,97):
        view=trial.view(n)
        menu=grouped(view)
        assert restore(view,view.key,menu)==view.menu()
        for wrong in ([],menu+menu,menu[:-1],list(reversed(menu)),[[False,[[1,"주함수"]]]]):
            try:restore(view,view.key,wrong)
            except ValueError:continue
            raise AssertionError("changed menu")
    assert get("discovery")["modelCalls"]==96 and get("grouped")["modelCalls"]==48
    assert web.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1120],functions=12,tokenPairs=18,externalRequests=0,page=digest(web.PAGE))
    assert answers.PAGE.read_bytes()==answers.render()
    assert get("lookup-screen")==dict(widths=[360,1120],answersPerWidth=144,totalsPerWidth=36,
                                      externalRequests=0,page=digest(answers.PAGE))
    pdf=PdfReader(PDF)
    assert len(pdf.pages)==2
    text=[p.extract_text()for p in pdf.pages]
    command,=[s.strip()for s in text[0].splitlines() if s.startswith("./omnis.exe")]
    assert command=="./omnis.exe "+release.LAYOUT
    assert "12점" in text[0] and "10,116" in text[1] and "1,523" in text[1]
    print("PASS model replies, proof costs, map and copyable command",flush=True)
    package=release.inspect(new("archive"))
    assert package==get("package") and package["extra"][0]==a["league"]["full"]
    assert len(package["files"])==58 and len(package["extra"])+len(package["replies"])==18
    code=[*(ROOT/k for k in prev["sourceSha256"]),PDF,DOC,EXE,ROOT/"build-portable.ps1",
        ROOT/"tmp/pdfs/review_layout.py",ROOT/"tests/layout_map.html",ROOT/"tests/lookup_map.html",ROOT/"tests/check_lookup_map.py",
        ROOT/"experiments/ai_view/layout_lookup.py",
        *(ROOT/"tests"/(k+".py")for k in ("test_layout","verify_layout","test_layout_guards",
        "test_layout_trace","check_layout_map","package_layout","trial_layout","trial_layout_groups","review_layout","layout_expected")),
        *(EXE.parent/"fresh"/k for k in ("seed.exe","contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(p for p in (ROOT/"src").rglob("*")if p.is_file()and p.suffix in {".c",".h",".inc",".omni",".ps1"})]
    return dict(format="omnis-layout-review/1",binary=binary,previous=old["prior"],
        pinnedSourceCount=len(prev["sourceSha256"]),pinnedOutputCount=len(prev["outputSha256"]),
        replayed=replayed,newCalls=get("discovery")["modelCalls"]+get("grouped")["modelCalls"],medians=medians,pages=len(text),
        zip=package["archive"],sourceSha256=hashes(ROOT,code),
        outputSha256=hashes(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=OUTPUT]))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        result=verify(Path(d),"--replay"in sys.argv)
    if "--record"in sys.argv:save("verification",result)
    assert result==get("verification")
    print("PASS",digest(OUTPUT),len(result["sourceSha256"]),len(result["outputSha256"]))
