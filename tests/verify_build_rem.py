"""Verify independently generated native, task, AI, archive and PDF evidence."""
import rem_release as rel
rel.setup()
import verify_build_demand as legacy
import test_build_rem as native
import test_launch_slot as slots
from review_launch_slot import aggregate
from replay_rem_history import evidence
from test_build_routes import ROOT,OUT,STAGE,FRESH,STRESS,tools,save,read,digest,Path,json,tempfile,SIZES
from rem_release import PRIOR
from package_build_rem import gallery,inspect_archive,NAME
from statistics import median
from pypdf import PdfReader

def costs(baseline=rel):
    data=read("cost")
    assert data["prior"]==digest(baseline.PRIOR)
    for n in SIZES:
        case=data["cases"][str(n)]
        last=baseline.prior("cost")["cases"][str(n)]
        for k in ("package","image","sourceBytes","imageBytes","packageBytes"):assert case[k]==last[k]
        for obj in case["measurements"].values():
            a=obj["samples"]
            assert len(a)==12 and all(r["ms"]>0 and r["peakWorkingSet"]>0 for r in a)
            for key in ("ms","peakWorkingSet"):assert obj[key]==round(median(r[key] for r in a),3)
    for name,value in data["sizes"].items():assert (STAGE/name).stat().st_size==value[1]
    ai=read("slots");perf=read("slot-cost")
    assert sum(ai["blocked"].values())==213 and ai["blocked"]["wrongToolResult"]==9
    assert len(ai["cases"])==9 and perf["medians"]==aggregate(perf["rows"])
    assert ai["modelCalls"]==perf["modelCalls"]==0
    assert ai["cases"].keys()==perf["rows"].keys()
    for name,case in ai["cases"].items():
        row=perf["rows"][name]
        assert row.keys()==case["tokens"].keys() and len(row)==4
        for mode,op in row.items():
            assert op["tokens"]==case["tokens"][mode]
            assert [c["cmd"] for c in op["calls"]]==["build","replace-task-int","build"]
            assert op["ms"]>0 and all(c["ms"]>0 and c["peakWorkingSet"]>0 for c in op["calls"])
            assert op["peakChild"]==max(c["peakWorkingSet"] for c in op["calls"])
    print("PASS equal artifacts, costs and 108 tool calls",flush=True)

def extra(w):
    for kind,n,checks in (("rv64",188,0),("bits",64,5888),("fixed",128,9216)):
        rec=json.loads((ROOT/f"build/{FRESH.stem}-{kind}.json").read_bytes())
        assert rec["passed"] and rec["executable_sha256"]==digest(FRESH)
        assert len(rec["comparisons"])==n and rec.get("checks",0)==checks
    rec=json.loads((ROOT/f"build/{FRESH.stem}-fixed_arrays.json").read_bytes())
    assert rec["executable"]==digest(FRESH) and len(rec["programs"])==24 and len(rec["rejections"])==11
    s=w/"slot";s.mkdir()
    assert slots.trial(s)==read("slots")
    n=w/"native";n.mkdir()
    record=native.collect(n)
    assert record==read("remainder") and len(record["cases"])==147 and record["zero"]==14
    assert record["oldRejected"]==7 and record["pairs"]==129 and len(record["tickets"])==6
    print("PASS 147 native cases and 9 slot edits",flush=True)

def finish(w):
    a=read("archive")
    assert len(a["outputs"])==11 and a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_정수나머지와기계어검증_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("./나머지확인.ps1 -시작 잘못된계산" if i==0 else "./호출확인.ps1 -호출 2 -확인 2/a/3/7") in page.extract_text()
    return pdf

def main():
    checks=tools()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);costs()
        legacy.regressions(w,checks)
        extra(w)
        pdf=finish(w)
    assert read("history")==evidence()
    previous=rel.prior("verification")
    assert digest(PRIOR)==previous["zipSha256"]
    for k,h in previous["receipts"].items():assert digest(rel.LAST/k)==h,k
    files=[*gallery(),pdf,rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-REM.md",
           ROOT/"tmp/pdfs/review_build_rem.py",ROOT/"tests/run_build_rem.ps1",
           *(ROOT/"tests"/n for n in ("rem_release.py","test_build_rem.py","test_rv64.py","test_bits.py",
              "test_fixed.py","test_fixed_arrays.py","test_launch_slot.py","review_launch_slot.py",
              "rv_remainder_baseline.py","verify_build_rem.py","package_build_rem.py","replay_rem_history.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("launch_edit.py","launch_slot.py")),
           *(ROOT/"src/seed"/n for n in ("main.c","number.c","ticket_flow.inc","rv64.inc","rv_board.inc","core_ir.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("expr_link.c","standalone.inc"))]
    for k in previous["files"]:
        if k.startswith(("src/","tests/","experiments/ai_view/","tmp/pdfs/review_selected_files","build.ps1")):
            files.append(ROOT/k)
    files.extend((ROOT/"build").glob("omnis-rem-seed-*.json"))
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*")) if f.is_file() and f not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=checks,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
             programsMatched=71,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=64,transferVectors=140,shiftVectors=141,
             stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=25,dutyPrograms=40,badCheckers=30,
             flowCases=509,joinedCaptures=447,demandCases=32,demandRuns=841,demandRefined=9,focusEdits=7,focusBlocked=147,rereadCases=85,rereadRuns=298,rereadRefined=43,locationEdits=7,locationBlocks=140,readChecks=32,logicCases=149,refined=101,clarificationBlocks=136,verifiedEdits=11,boardEdits=54,modelTasks=60,modelCalls=0,priorTrialsReplayed=360,pdfPages=2,
             nativeCases=147,zeroDivisors=14,oldNativeRejections=7,rvControl=188,slotEdits=9,slotRejected=213,
             slotMeasuredRuns=36,slotCommands=108,ticketCases=6,bundleChecks=11,
             receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
