"""Replay historical controls, independently reconstruct every subset, score frozen choices."""
import undo_release as rel
rel.setup()
from verify_build_args import (last,exact,intent,ROOT,OUT,FRESH,STRESS,tools,save,read,digest,
                              Path,json,tempfile,evidence,PdfReader,previous,numeric,
                              compare_boundaries,history_review,ThreadPoolExecutor,wire,edits)
from package_build_undo import gallery,inspect_archive,NAME
import test_argument_restore as restore
import review_restore as model
import export_restore as screen

def selections(w):
    p=w/"snapshots";p.mkdir()
    record=restore.collect(p)
    assert record==read("restore")
    assert len(record["cases"])==14 and record["subsets"]==50 and len(record["guards"]["rejected"])==62
    for k,c in record["cases"].items():
        assert len(c["sets"])==2**len(c["panel"]["menu"]["changes"])-1
    p=w/"model";p.mkdir()
    data,_=model.evaluate(p)
    assert wire(data)==wire(read("selection"))
    timing=read("selection-time")
    assert timing==model.metrics(data,timing["calls"])
    assert data["checks"]==dict(valid=36,refused=68) and data["modelCalls"]==96
    assert len(data["direct"])==8 and all(r["outcome"]=="edited" for r in data["direct"])
    for r in data["trials"]+data["direct"]:
        assert bool(r["candidate"])==bool(r["picked"] and r["picked"]==r["expected"])
        names=[v["command"][0] for v in r["commands"]]
        assert names==["diff-args"]+(["plan-undo"] if r["picked"] else [])+(
            ["undo-args","verify-undo","build"] if r["candidate"] else [])
    for a,t in (("digits",(12,3,29,4)),("marks",(12,2,34,0))):
        result=data["summary"][a]["both"]
        assert tuple(result[f] for f in ("edited","hold","wrong","missed"))==t
    p=w/"examples";p.mkdir()
    examples=read("restore-files")
    assert screen.programs(p)==examples["programs"]
    assert screen.PATH.read_bytes()==screen.render(examples).encode()
    check=read("restore-page")
    assert check["sha256"]==digest(screen.PATH) and check["visits"]==96
    assert check["downloads"]==16 and check["requests"]==0
    print("PASS 50 restored subsets, 62 refusals, 96 model replies, 8 direct tasks and 16 downloads",flush=True)

def rerun(w):
    last.verify_costs(rel)
    previous.performance()
    # The suites using mocks for tool calls must not overlap other editor runs.
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures=[]
        for k,fn in (("numbers",numeric),("boundaries",compare_boundaries),("arguments",edits),("selections",selections)):
            p=w/k;p.mkdir()
            futures.append(pool.submit(fn,p))
        for k,fn in (("core",last.core),("history",history_review)):
            p=w/k;p.mkdir()
            fn(p)
        for f in futures:f.result()

def finish(w):
    a=read("archive")
    assert len(a["outputs"])==17 and a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_선택복구_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("./선택복구.ps1" if i==0 else "12 / 32") in page.extract_text()
    return pdf

def main():
    checks=tools()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        rerun(w)
        pdf=finish(w)
    assert read("history")==evidence()
    previous=rel.prior("verification")
    assert digest(rel.PRIOR)==previous["zipSha256"]
    for k,h in previous["receipts"].items():assert digest(rel.LAST/k)==h,k
    files=[*gallery(),pdf,ROOT/"experiments/ai_view/restore_selection.py",ROOT/"src/bootstrap/lower/argument_history.inc",
           *(ROOT/"tests"/k for k in ("test_argument_restore.py","undo_release.py","package_build_undo.py",
              "verify_build_undo.py","run_build_undo.ps1","trial_restore.py","restore_expected.py","review_restore.py",
              "export_restore.py","restore.html","check_restore.py")),
           rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-UNDO.md",ROOT/"tmp/pdfs/review_build_undo.py",
           *(ROOT/"output/build-opt-0.23/paired").glob("*/*.jsonl"),
           *(ROOT/"build"/n for n in read("exact")["probes"]["files"]),
           *(exact.REF/n for n in exact.FILES)]
    files.extend(ROOT/"experiments/ai_view"/k for k in ("slot_intent.py","slot_query.py","slot_pick.py"))
    files.append(intent.RESULT/"verification.json")
    for k in previous["files"]:
        if k.startswith(("src/","tests/","experiments/ai_view/","tmp/pdfs/review_selected_files","build.ps1")):
            files.append(ROOT/k)
    files.extend((ROOT/"build").glob("omnis-opt-seed-*.json"))
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*")) if f.is_file() and f not in (OUT/NAME,OUT/"verification.json")}
    # Only carry forward totals for the exact suites actually replayed here.
    older=("rejectionsMatched","hardwareInputs","rv64Programs","ruleChecks","transferVectors","shiftVectors",
           "stagePrograms","fieldGraphs","auditPrograms","formats","invalidLogs","dutyPrograms","badCheckers",
           "flowCases","joinedCaptures","demandCases","demandRuns","demandRefined","focusEdits","focusBlocked",
           "rereadCases","rereadRuns","rereadRefined","locationEdits","locationBlocks","readChecks","logicCases",
           "refined","clarificationBlocks","verifiedEdits","boardEdits","modelTasks","priorTrialsReplayed",
           "pdfPages","nativeCases","zeroDivisors","oldNativeRejections","rvControl","slotEdits","slotRejected",
           "slotMeasuredRuns","slotCommands","ticketCases")
    result=dict(toolSha256=checks,priorZip=digest(rel.PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
             programsMatched=72,exactCases=205,values=193,errors=12,numberCases=6720,budgetStops=5825,
             timingRuns=144,bundleChecks=17,compactPrograms=205,subsets=256,profileRefusals=12,
             optimizedPrograms=205,additionalPrograms=127,integerTimings=240,localRejects=177,modelCalls=96,choiceReplayed=192,restoreSets=50,restoreRefused=62,restoreExamples=8,restoreDirect=8,restoreModelRefused=68,restoreDownloads=16,pairedReplayed=96,pairedQuestions=12,projectionRejects=148,pythonDiffs=24,
             argumentRejections=58,argumentCommands=336,argumentRuns=48,argumentTasks=12,argumentOther=7,
             compactTimings=192,replyReplay=240,reviewCases=48,reviewRejects=81,receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files},
             **{k:previous[k] for k in older})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
