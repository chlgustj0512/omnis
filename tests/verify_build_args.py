"""Replay earlier suites, check the new editor against canonical files and retest the package."""
import args_release as rel
rel.setup()
from verify_build_opt import (last,exact,intent,ROOT,OUT,FRESH,STRESS,tools,save,read,digest,
                              Path,json,tempfile,evidence,PdfReader,previous,numeric,
                              compare_boundaries,history_review,ThreadPoolExecutor,wire)
import test_argument_edits as arguments
import review_arguments as stats
import argument_controls as control
import review_argument_history as history
from package_build_args import gallery,inspect_archive,NAME

def edits(w):
    data=read("arguments")
    assert arguments.collect(w)==data
    assert len(data["tests"]["refused"])==58 and len(data["other"])==7 and len(data["taskCases"])==12
    assert data["strings"]==5 and data["modelCalls"]==0
    assert data["tests"]["race"]==dict(writers=4,complete=1,conflicts=3,identicalRetry=1)
    assert stats.verify()==336
    report=read("argument-cost")
    assert report["rounds"]==6 and report["modelCalls"]==report["retries"]==0
    for mode,expected in (("separate",[9043,9031,11848]),("batch",[5282,5321,6707])):
        assert [sum(r[mode]["tokens"][enc] for r in report["cases"].values())
                for enc in ("o200k_base","cl100k_base","qwen")]==expected
    p=w/"external";p.mkdir()
    assert control.compare(p)==read("argument-controls")
    for omit,suffix in ((False,""),(True,"-clean")):
        p=w/("choice"+suffix);p.mkdir()
        replay,_=history.evaluate(p,omit=omit)
        assert wire(replay)==wire(read("argument-model"+suffix))
        history.verify_costs(replay,read("argument-metrics"+suffix)["calls"])
        assert replay["projections"]["blocked"]==148
        for row in replay["trials"]:
            assert (row["outcome"]=="edited")==bool(row["candidate"])
            assert (row["outcome"]=="edited")==bool(row["picked"] and row["expected"]==row["picked"])
            if row["outcome"]!="edited":
                assert all(cmd["command"][0]=="plan-args" for cmd in row["commands"])
    import export_argument_history as display
    page=read("argument-page")
    assert page["visits"]==96 and page["requests"]==0 and page["sha256"]==digest(display.PATH)
    assert display.PATH.read_bytes()==display.render().encode()
    original=read("argument-model");adjusted=read("argument-model-clean")
    assert original["projections"]==adjusted["projections"]
    from trial_arguments import request,EXAMPLE
    for a,b in zip(original["trials"],adjusted["trials"],strict=True):
        keys=("index","arm","model","seed")
        params=[a[k] for k in keys]
        assert params==[b[k] for k in keys]
        raw=wire(request(*params))
        assert raw.count(EXAMPLE)==1 and raw.replace(EXAMPLE,"")==wire(request(*params,omit=True))
    print("PASS 24 Git applications, 192 model replies, 148 projection refusals",flush=True)
    print("PASS 58 refusals, 4 writers, 48 benchmark runs and 336 tool commands",flush=True)

def rerun(w):
    last.verify_costs(rel)
    previous.performance()
    # The suites using mocks for tool calls must not overlap other editor runs.
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[]
        for k,fn in (("numbers",numeric),("boundaries",compare_boundaries),("arguments",edits)):
            p=w/k;p.mkdir()
            futures.append(pool.submit(fn,p))
        for k,fn in (("core",last.core),("history",history_review)):
            p=w/k;p.mkdir()
            fn(p)
        for f in futures:f.result()

def finish(w):
    a=read("archive")
    assert len(a["outputs"])==4 and a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_한번에입력변경_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("./두주문확인.ps1" if i==0 else "2,986") in page.extract_text()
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
    files=[*gallery(),pdf,ROOT/"experiments/ai_view/argument_history.py",
           ROOT/"tests/argument_history.html",ROOT/"tests/check_argument_history.py",ROOT/"tests/export_argument_history.py",
           ROOT/"tests/argument_controls.py",ROOT/"tests/review_argument_history.py",ROOT/"tests/trial_arguments.py",
           rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-ARGS.md",
           ROOT/"tmp/pdfs/review_build_args.py",ROOT/"tests/run_build_args.ps1",
           *(ROOT/"tests"/k for k in ("args_release.py","verify_build_args.py","package_build_args.py",
                                      "test_argument_edits.py","review_arguments.py","verify_build_reread.py")),
           *(ROOT/"src/bootstrap/bind"/k for k in ("입력편집.omni","local_vm.h","local_vm.c","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/k for k in ("argument_edits.inc","standalone.inc","expr_link.c","prepare_stage.ps1")),
           *(rel.LAST/"paired").glob("*/*.jsonl"),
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
             timingRuns=144,bundleChecks=4,compactPrograms=205,subsets=256,profileRefusals=12,
             optimizedPrograms=205,additionalPrograms=127,integerTimings=240,localRejects=177,modelCalls=192,pairedReplayed=96,pairedQuestions=12,projectionRejects=148,pythonDiffs=24,
             argumentRejections=58,argumentCommands=336,argumentRuns=48,argumentTasks=12,argumentOther=7,
             compactTimings=192,replyReplay=240,reviewCases=48,reviewRejects=81,receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files},
             **{k:previous[k] for k in older})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
