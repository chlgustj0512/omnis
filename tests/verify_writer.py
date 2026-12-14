"""Check both pinned revisions, the output writer, local trials, user guide, and cost map."""
from test_writer import (ROOT,OUT,PRIOR,EXE,BEFORE,ALL,get,save,read,digest,checked,sys,
                         tempfile,Path,shutil,run,base,json,patch)
from pypdf import PdfReader
from fractions import Fraction
from collections import Counter
import review_count as review
import check_writer_map as web
import measure_writer as perf
import test_writer_wire as wire
from verify_portable import hashes

PDF=ROOT/"output/pdf/OMNIS_한건의비용과실행기록_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/WRITER.md"
AI=ROOT/"docs/implementation/AI-COUNT.md"
OUTPUT=OUT/"verification.json"

def sensitivity(data):
    # Drop the same question for both models and seeds in both arms.
    reports=[]
    for i in range(12):
        result={}
        for arm in data["summary"]:
            group=[r for r in data["trials"]if r["arm"]==arm and r["index"]!=i]
            n=sum(r["outcome"]=="edited"for r in group)
            assert len(group)==44 and n
            result[arm]={key:str(Fraction(sum(r["tokens"][key] for r in group),n))
                         for key in ("o200k_base","cl100k_base","qwen")}
        a,b=result.values()
        reports.append(dict(omit=i+1,perEdit=result,
            savingPercent={k:float(round(100*(1-Fraction(b[k])/Fraction(a[k])),2))for k in a}))
    return reports

def ai(trial,replay):
    variant=trial=="typed"
    data=get(trial)
    module=review.typed if variant else review
    raw=module.collect()
    assert data["binary"]==digest(EXE)
    assert data["modelCalls"]==len(raw)==len(data["trials"])==96 and data["retries"]==0
    for response,r in zip(raw,data["trials"],strict=True):
        assert response["model"]==r["model"] and response["key"]==[r["index"],r["arm"],r["seed"]]
        assert response["reply"]==r["reply"]
        assert (r["candidate"]is not None)==(r["outcome"]=="edited")
        assert bool(r["approval"].get("approved"))==(r["outcome"]=="edited")
    assert data["validation"]==review.validate(variant)
    with patch.object(review.scoring,"ARMS",module.ARMS):
        assert review.scoring.metrics(data,get(trial+"-time")["calls"])==get(trial+"-time")
    for arm,stats in data["summary"].items():
        for m,summary in stats.items():
            rows=[r for r in data["trials"] if r["arm"]==arm and m in (r["model"],"both")]
            assert summary==review.scoring.summary(rows)
    if replay:assert review.evaluate(replay,False,variant)[0]==data
    return dict(calls=len(raw),sensitivity=sensitivity(data))

def verify(w,replay):
    def new(k):
        p=w/k;p.mkdir();return p
    old=get("previous/manifest")
    assert old["prior"]==digest(PRIOR/"verification.json")
    prev=base.get("verification")
    for k,h in prev["sourceSha256"].items():
        path=OUT/"previous"/k if k in old["files"] else ROOT/k
        assert digest(path)==h and h==old["files"].get(k,h),k
    for k,h in prev["outputSha256"].items():assert digest(PRIOR/k)==h,k
    assert digest(BEFORE)==prev["binary"]
    binary=digest(EXE)
    assert digest(OUT/"omnis.exe")==binary
    for name in ALL:
        live=get(name)
        assert live["binary"]==binary
        if name not in ("renew-positive","ordinary","package"):assert live==dict(base.get(name),binary=binary)
        if replay or name=="package":
            assert run(new(name),name)==live,name
    first=get("renew-positive")
    assert first["initial"]==first["second"] and first["initial"]["plans"]==[3,16,29]
    assert len(first["source"])==47
    assert json.loads(checked(EXE,"builtins").stdout)==get("ordinary")["builtins"]
    for name in ("contracts","generator"):
        for ending in ("obc","omni"):
            k=name+"."+ending
            assert digest(EXE.parent/k)==first["initial"]["files"][k]==digest(EXE.parent/"fresh"/k)
    info=get("wire")
    assert info["binary"]==binary and len(info["programs"])==72
    assert len(info["faults"]["rejected"])==7
    assert info["totals"]["bytes"]==info["totals"]["writerBytes"]+info["totals"]["literalBytes"]+72*64
    if replay:assert wire.check(new("wire"))==info
    speed=get("performance")
    assert speed["binary"]==binary and speed["before"]==digest(BEFORE)
    assert speed["summary"]==perf.summary(speed["runs"]) and len(speed["runs"])==56
    for k,path in perf.jobs():assert speed["files"][k]["source"]==digest(path)
    print("PASS previous snapshot, builds, archive and comparison",flush=True)
    trials={k:ai(k,new(k)if replay else None)for k in ("count","typed")}
    assert trials["typed"]["sensitivity"][3]["savingPercent"]["o200k_base"]==-4.94
    assert web.PAGE.read_bytes()==web.render()
    assert get("screen-final")==dict(costs=96,questions=144,widths=[375,1120],sha256=digest(web.PAGE),externalRequests=0)
    pdf=PdfReader(PDF)
    assert len(pdf.pages)==2
    text=[p.extract_text()for p in pdf.pages]
    assert "5,516.31" in text[0] and "72개" in text[1]
    command,=[s.strip()for s in text[1].splitlines() if s.startswith("./omnis.exe")]
    assert command=="./omnis.exe go 첫계산.omni"
    assert checked(OUT/"omnis.exe",*command.split()[1:],cwd=ROOT/"src/tools").stdout.decode().strip()=="성공(2/3)"
    src=ROOT/"src"
    code=[*(ROOT/k for k in prev["sourceSha256"]),PDF,DOC,AI,EXE,
        ROOT/"tmp/pdfs/review_writer.py",ROOT/"tmp/pdfs/review_selected_files.py",
        ROOT/"tests/writer_map.html",ROOT/"output/ai-selected-0.23/comparison.json",
        *(ROOT/"tests"/(k+".py")for k in ("test_writer","test_writer_wire","verify_writer","measure_writer",
        "check_writer_map","trial_count","trial_typed","count_expected","review_count","trial_restore",
        "review_restore","review_restore_columns","review_restore_query","review_field_model")),
        *(ROOT/"experiments/ai_view"/(k+".py")for k in ("restore_typed","restore_count","restore_selection",
          "restore_query","model_trials","referrer_trials")),
        *(EXE.parent/"fresh"/k for k in ("seed.exe","contracts.obc","generator.obc","contracts.omni","generator.omni")),
        *(p for p in src.rglob("*")if p.is_file()and p.suffix in {".c",".h",".inc",".omni",".ps1"})]
    return dict(format="omnis-writer-review/1",binary=binary,previous=old["prior"],
        pinnedSourceCount=len(prev["sourceSha256"]),pinnedOutputCount=len(prev["outputSha256"]),
        trials=trials,pages=len(text),zip=get("package")["archive"],sourceSha256=hashes(ROOT,code),
        outputSha256=hashes(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=OUTPUT]))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        result=verify(Path(d),"--replay" in sys.argv)
    if "--record"in sys.argv:save("verification",result)
    assert result==get("verification")
    print("PASS",digest(OUTPUT),len(result["sourceSha256"]),len(result["outputSha256"]))
