"""Offline release verifier. --replay runs slow comparisons without changing any receipt."""
import re
from pypdf import PdfReader
import test_assembly as assembly
from test_assembly import (ROOT,BASE,OUT,PRE,STAGE,PV,SOURCE,FILES,OUTPUTS,TOOL,SEED,PROBE,STRESS,
                           sys,Path,tempfile,json,get,save,digest,tools)
import test_text_build as text
import check_assembly_history as history
import package_assembly as package
import test_restore_receipt as receipt
import receipt_budget as budget
import measure_assembly as perf
PDF=ROOT/"output/pdf/OMNIS_원문조립_0.23-dev.pdf"
DOCS=[ROOT/"docs/implementation"/n for n in ("AI-RECEIPT.md","SELF-ASSEMBLY.md")]
OUTPUT=OUT/"verification.json"

def sha(base,paths):
    return {p.relative_to(base).as_posix():digest(p) for p in sorted(set(paths))}

def documents():
    for doc in DOCS:
        for href in re.findall(r"\]\(([^)]+)\)",doc.read_text(encoding="utf8")):
            path=(doc.parent/href).resolve()
            assert path.is_relative_to(ROOT) and (path.is_file() or path==OUTPUT),href
    pdf=PdfReader(PDF)
    assert len(pdf.pages)==2
    for i,words in enumerate([("258,275","220,585","14.59%","6.06","8.60"),
                              ("./다시조립.ps1","1 - 4","101 - 4","-3","97","0.88","2.90")]):
        page=pdf.pages[i]
        assert all(s in page.extract_text() for s in words),page.extract_text()
        mark,=page["/Annots"]
        assert mark.get_object()["/Dest"][0].idnum==pdf.pages[1-i].indirect_reference.idnum
    return dict(pages=2,links=2)

def read_only():
    current=tools()
    prior=history.prior()
    rec=get("history")
    assert all(rec[k]==v for k,v in prior.items())
    assert rec["changes"]==history.history.undo.read("restore")["subsets"]==50
    assert rec["queries"]==len(history.history.criteria.get("checks")["matrix"])==47
    assert rec["lastRow"]==1000000 and rec["replayed"]==[144,96] and rec["numbers"]==317
    a=get("assembly");stage=a["stage"]
    assert current==a["toolSha256"] and a["seed"]==digest(SEED)
    assert a["previous"]==digest(PRE/"src/bootstrap/lower/prepare_stage.ps1")
    assert a["arithmetic"]==dict(original=-3,former=97,current=-3)
    assert a["bomFiles"]==len(stage["source"])==46 and a["failedUpdatePreserved"]
    for f,h in stage["source"].items():assert digest(SOURCE/f)==h
    for f,h in stage["files"].items():assert digest((OUT if f in OUTPUTS[:3]else STAGE)/f)==h
    assert a["former"]==a["wrapper"]=={k:stage["files"][k]for k in OUTPUTS[-4:]}
    assert get("generation")==dict(generations=[stage["files"]]*2,activeProcessLimit=1,path="",initial=current)
    p=get("performance")
    assert len(p["runs"])==12 and p["summary"]==perf.summary(p["runs"]) and p["assembly"]==digest(OUT/"assembly.json")
    assert p["sizes"]=={f:[(path/f).stat().st_size for path in (PV,STAGE)]for f in FILES}
    assert [sum(s)for s in zip(*p["sizes"].values())]==[3377897,3389160]
    t=get("text");z=t["text"]
    assert z["toolSha256"]==current and len(z["cases"])==420 and z["old"]==2
    assert sum(z["totals"].values())==420 and z["totals"]["ok"]==234
    assert len(z["rejected"])==9 and len(z["mutants"])==19 and len(t["files"])==25
    assert t["files"]["nested"]["sha256"]==t["files"]["bomNested"]["sha256"]
    f=get("host");assert digest(PROBE)==f["probe"] and len(f["faults"])==7
    assert f["writersDuring"]==[32]*3 and f["writersAfter"]==[0]*3
    times=get("receipt-time")
    assert len(times["runs"])==6 and all(x["n"]==240 for x in times["runs"])
    assert times["summary"]==receipt.summary(times["runs"])
    cases=get("receipt")
    assert len(cases["cases"])==240 and cases["refused"]==1960
    assert budget.compute()==get("cost")
    for case in cases["cases"]:
        raw=receipt.new.receive(case["wire"],case["pin"])
        assert receipt.sha(raw.encode())==case["pin"]
        assert case["used"]==all(case["after"][k]<v for k,v in case["before"].items())
    for group,row in cases["stats"].items():
        selected=[r for r in cases["cases"] if group=="all" or r["group"]==group]
        assert row["n"]==len(selected) and row["changed"]==sum(r["used"] for r in selected)
        for key in ["before","after"]:assert row[key]==receipt.total([r[key]for r in selected])
    assert cases["stats"]["all"]["changed"]==138
    return dict(history=rec,stage=a["arithmetic"],assemblyTime=p["summary"],text=z["totals"],
                mutations=19,fileCases=25,hostCases=7,receipts=cases["stats"],rejected=cases["refused"],
                auditTime=times["summary"],newModelCalls=0)

def verify(w,replay):
    def sub(n):
        d=w/n;d.mkdir();return d
    report=read_only()
    print("PASS verified previous release, assembly, receipts and task costs",flush=True)
    if replay:
        a=assembly.comparison(sub("compare"),False);assert a==get("assembly")
        assert assembly.generations(sub("generations"),a["stage"])==get("generation")
        d=sub("text")
        assert dict(text=text.primitives(d),files=text.streams(d))==get("text")
        assert receipt.compare()==get("receipt")
        assert history.replay(sub("history"))==get("history")
        print("PASS replay",flush=True)
    report["pdf"]=documents()
    assert package.report(sub("package"))==get("package")
    report["archive"]=get("package")["checks"]
    sources=[ROOT/"build.ps1",ROOT/"src/seed/main.c",*sorted((ROOT/"src/seed").glob("*.inc")),
        *[ROOT/k for k in history.read(PRE/"manifest.json")["files"]],*package.files().values(),
        ROOT/"tmp/pdfs/review_self_assembly.py",ROOT/"tests/file_probe.c",PROBE,STRESS,SEED,
        *[ROOT/"tests"/(k+".py")for k in ("verify_assembly","test_assembly","package_assembly","test_text_build",
         "measure_assembly","check_assembly_files","check_assembly_history","test_restore_receipt","receipt_budget",
         "review_restore_columns","test_restore_columns","review_number_cost","check_number_history","verify_number_reader",
         "test_number_reader","test_amounts","test_argument_restore","test_restore_query","review_restore_query")],
        *[ROOT/"experiments/ai_view"/(k+".py")for k in ("restore_receipt","restore_columns","restore_trace",
         "restore_selection","restore_query","launch_edit")],*DOCS,PDF]
    return dict(format="omnis-assembly/1",**report,sourceSha256=sha(ROOT,sources),
        outputSha256=sha(BASE,[p for p in BASE.rglob("*")if p.is_file() and p!=OUTPUT]))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:report=verify(Path(d),"--replay" in sys.argv)
    if "--record" in sys.argv:save("verification",report)
    assert report==get("verification")
    print("PASS",len(report["sourceSha256"]),len(report["outputSha256"]),digest(OUTPUT))
