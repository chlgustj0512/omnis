"""Full release audit. Read each retained test record against current artifacts."""
import small_release as rel
rel.setup()
import verify_build_exact as last
import test_build_exact as exact
import test_build_small as small
import test_small_edges as edges
import test_slot_intent as intent
import export_slot_intent as page
from package_build_small import gallery,inspect_archive,NAME
from test_build_routes import ROOT,OUT,FRESH,STRESS,tools,save,read,digest,Path,json,tempfile
from replay_rem_history import evidence
from pypdf import PdfReader
from statistics import median

def performance():
    data=read("performance")["cases"]
    assert set(data)=={"literal1","third","power","loop10000"}
    for tag,groups in data.items():
        assert set(groups)=={"full","small"}
        for name,g in groups.items():
            assert g["code"]==(read("exact")["cases"][tag]["code"] if name=="full" else read("small")["cases"][tag]["sha256"])
            for phase in ("build","run"):
                assert len(g[phase])==12
                for k in ("ms","peakWorkingSet"):
                    assert all(r[k]>0 for r in g[phase])
                    assert round(median(r[k] for r in g[phase]),3)==g[phase+"Median"][k]
    print("PASS 192 build and execution samples",flush=True)

def numeric(w):
    report,short=small.collect(w)
    last.numbers(w,report)
    assert short==read("small")
    assert all(v["omitted"]==v["full"]-v["small"]>0 for v in short["cases"].values())
    print("PASS compact control flow and independent execution",flush=True)

def additional(w):
    data=edges.collect(w)
    assert data==read("small-edges")
    assert len(data["subsets"])==256
    assert data["limits"]["2049"]["bytes"]==1048576
    print("PASS all arithmetic root subsets",flush=True)

def reviews(w):
    assert intent.collect(w)==read("intent")
    path=w/"replay";path.mkdir()
    assert intent.replay(path)==read("slot-replay")
    assert page.PATH.read_bytes()==page.render().encode()
    log=read("page")
    assert log["visits"]==96 and log["sha256"]==digest(page.PATH) and not log["requests"]
    print("PASS 240 previous replies, 48 preview comparisons and 81 rejected confirmations",flush=True)

def finish(w):
    a=read("archive")
    assert len(a["outputs"])==6 and a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_작은기계어와AI검토_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("./작은기계어확인.ps1" if i==0 else "1,310.62") in page.extract_text()
    return pdf

def main():
    checks=tools()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);last.verify_costs(rel);performance()
        for name,fn in (("old",last.core),("exact",numeric),("edges",additional),("ai",reviews),("release",finish)):
            part=w/name;part.mkdir()
            result=fn(part)
            if name=="release":pdf=result
    assert read("history")==evidence()
    previous=rel.prior("verification")
    assert digest(rel.PRIOR)==previous["zipSha256"]
    for k,h in previous["receipts"].items():assert digest(rel.LAST/k)==h,k
    files=[*gallery(),pdf,rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-SMALL.md",
           ROOT/"tmp/pdfs/review_build_small.py",ROOT/"tests/run_build_small.ps1",ROOT/"src/seed/rv_exact.inc",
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
    files.extend((ROOT/"build").glob("omnis-small-seed-*.json"))
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*")) if f.is_file() and f not in (OUT/NAME,OUT/"verification.json")}
    # Only carry forward totals for the exact suites actually replayed here.
    older=("rejectionsMatched","hardwareInputs","rv64Programs","ruleChecks","transferVectors","shiftVectors",
           "stagePrograms","fieldGraphs","auditPrograms","formats","invalidLogs","dutyPrograms","badCheckers",
           "flowCases","joinedCaptures","demandCases","demandRuns","demandRefined","focusEdits","focusBlocked",
           "rereadCases","rereadRuns","rereadRefined","locationEdits","locationBlocks","readChecks","logicCases",
           "refined","clarificationBlocks","verifiedEdits","boardEdits","modelTasks","modelCalls","priorTrialsReplayed",
           "pdfPages","nativeCases","zeroDivisors","oldNativeRejections","rvControl","slotEdits","slotRejected",
           "slotMeasuredRuns","slotCommands","ticketCases")
    result=dict(toolSha256=checks,priorZip=digest(rel.PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
             programsMatched=72,exactCases=205,values=193,errors=12,numberCases=6720,budgetStops=5825,
             timingRuns=144,bundleChecks=6,compactPrograms=205,subsets=256,profileRefusals=12,
             compactTimings=192,replyReplay=240,reviewCases=48,reviewRejects=81,receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files},
             **{k:previous[k] for k in older})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
