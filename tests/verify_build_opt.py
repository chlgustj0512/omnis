"""Verify artifacts by rerunning the neutral oracles. All model responses are frozen."""
import opt_release as rel
rel.setup()
import verify_build_small as previous
import test_build_opt as opt
import test_opt_edges as more
import review_opt as costs
import review_slot_local as local
import review_local_cost as review_cost
import export_slot_local as screen
from verify_build_small import last,exact,intent,ROOT,OUT,FRESH,STRESS,tools,save,read,digest,Path,json,tempfile,evidence,PdfReader,median
from package_build_opt import gallery,inspect_archive,NAME
from concurrent.futures import ThreadPoolExecutor
from test_build_routes import wire

def numeric(w):
    report,compact,data=opt.collect(w)
    last.numbers(w,report)
    assert compact==read("small") and data==read("opt")
    cases=data["cases"]
    assert sum(r["bytes"] for r in cases.values())==630072
    assert sum(r["bytes"]>r["compact"] for r in cases.values())==103
    assert sum(r["instructions"]<r["before"] for r in cases.values() if "before" in r)==159
    assert all(r["instructions"]<=r["before"] for r in cases.values() if "before" in r)
    print("PASS 205 exact, compact and integer binaries",flush=True)

def boundaries(w):
    assert more.collect(w)==read("opt-edges")
    data=read("opt-cost")["cases"]
    assert len(data)==5
    for name,_,_,_,expected in costs.cohort():
        assert {k:r["code"] for k,r in data[name].items()}==expected
        for r in data[name].values():
            for phase in ("build","run"):
                assert len(r[phase])==12
                for k in ("ms","peakWorkingSet"):
                    assert all(t[k]>0 for t in r[phase])
                    assert round(median(t[k] for t in r[phase]),3)==r[phase+"Median"][k]
    print("PASS 127 extra integer programs, ROM, profiles and 240 build/run timings",flush=True)

def interaction(w):
    assert wire(review_cost.external())==wire(read("external"))
    log=read("local-cost")["calls"]
    import launch_edit
    run=launch_edit.run
    calls=[]
    def timed(tool,*args):
        calls.append(args[0])
        return run(tool,*args)
    with local.patch.object(launch_edit,"run",side_effect=timed):
        fresh=local.evaluate(w)
    assert calls==[x["cmd"] for x in log] and len(calls)==277 and all(x["ms"]>0 and x["peakWorkingSet"]>0 for x in log)
    data=read("local")
    assert wire(fresh)==wire(data)
    assert data["modelCalls"]==96 and data["refused"]==177 and len(data["old"])==48
    for arm,want in [("standard",(32,11,3,2)),("brief",(22,0,24,2))]:
        x=data["summary"][arm]["both"]
        assert tuple(x[k] for k in ("edits","holds","wrong","missed"))==want and x["invalid"]==0
    assert all(v["tokens"][enc]<=v["expanded"][enc] for v in data["trials"]+data["old"] for enc in v["tokens"])
    tm=read("restore-cost")["samples"]
    keys=lambda v:(v["model"],v["seed"],v["question"],v["arm"])
    assert list(map(keys,tm))==list(map(keys,data["trials"]))
    for row in tm:
        for k in ("full","local"):
            assert len(row[k]["ns"])==8 and min(row[k]["ns"])>0 and row[k]["peakPythonBytes"]>0
    page=read("local-page")
    assert page["visits"]==96 and page["requests"]==0 and page["sha256"]==digest(screen.PATH)
    assert screen.PATH.read_bytes()==screen.render().encode()
    print("PASS 96 paired replies, 48 transfers, 177 refusals and Python controls",flush=True)

def history_review(w):
    # No patches to shared execution functions in parallel with interaction().
    previous.reviews(w)
    p=w/"local";p.mkdir()
    interaction(p)

def compare_boundaries(w):
    # The two phases read the same fixture module. Restore its compiler
    # option after the integer boundary probe before checking legacy maps.
    for k,fn in (("opt",boundaries),("compact",previous.additional)):
        p=w/k;p.mkdir()
        fn(p)

def rerun(w):
    last.verify_costs(rel)
    previous.performance()
    # The suites using mocks for tool calls must not overlap other editor runs.
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[]
        for k,fn in (("numbers",numeric),("boundaries",compare_boundaries)):
            p=w/k;p.mkdir()
            futures.append(pool.submit(fn,p))
        for k,fn in (("core",last.core),("history",history_review)):
            p=w/k;p.mkdir()
            fn(p)
        for f in futures:f.result()

def finish(w):
    a=read("archive")
    assert len(a["outputs"])==6 and a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_AI조건과정수계산_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("921.22" if i==0 else "./정수계산확인.ps1") in page.extract_text()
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
    files=[*gallery(),pdf,rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-OPT.md",
           ROOT/"tmp/pdfs/review_build_opt.py",ROOT/"tests/run_build_opt.ps1",
           ROOT/"experiments/ai_view/slot_local.py",
           *(ROOT/"tests"/k for k in ("opt_release.py","verify_build_opt.py","package_build_opt.py","test_build_opt.py",
             "test_opt_edges.py","review_opt.py","trial_slot_local.py","review_slot_local.py","review_local_cost.py",
             "slot_local.html","export_slot_local.py","check_slot_local.py","slot_query_controls.py")),ROOT/"src/seed/rv_exact.inc",
           *(ROOT/"tests"/n for n in ("small_release.py","test_build_small.py","review_small.py","verify_build_small.py",
               "package_build_small.py","test_small_edges.py","test_slot_intent.py","export_slot_intent.py",
               "slot_intent.html","check_slot_page.py","trial_slot_query.py","review_slot_query.py",
               "trial_launch_slot.py","review_slot_trials.py")),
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
             timingRuns=144,bundleChecks=6,compactPrograms=205,subsets=256,profileRefusals=12,
             optimizedPrograms=205,additionalPrograms=127,integerTimings=240,localRejects=177,modelCalls=96,pairedQuestions=12,
             compactTimings=192,replyReplay=240,reviewCases=48,reviewRejects=81,receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files},
             **{k:previous[k] for k in older})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
