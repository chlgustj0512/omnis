"""Verify the opt-in guest arithmetic release without discarding prior gates."""
import exact_release as rel
rel.setup()
import verify_build_rem as past
import test_build_exact as exact
from test_build_routes import ROOT,OUT,STAGE,FRESH,STRESS,tools,save,read,digest,Path,json,tempfile
from replay_rem_history import evidence
from package_build_exact import gallery,inspect_archive,NAME
from statistics import median
from pypdf import PdfReader
from collections import Counter

def verify_costs(baseline=rel):
    past.costs(baseline)
    report=read("exact");data=read("timings")
    assert data["reference"]==report["reference"]==exact.REFERENCE
    assert set(data["cases"])=={"decimal","loop10000","power","third"}
    for name,groups in data["cases"].items():
        checks=report["comparison"][name]
        assert set(groups)=={"before","after","general"}
        assert groups["before"]["sha256"]==checks["before"]["sha256"]
        assert groups["after"]["sha256"]==checks["after"]["code"]
        assert groups["general"]["sha256"]==report["cases"][name]["image"]
        for key,group in groups.items():
            samples=group["samples"]
            assert len(samples)==12
            for k in ("ms","peakWorkingSet"):
                assert all(x[k]>0 for x in samples)
                assert group[k]==round(median(x[k] for x in samples),3)
    print("PASS 144 timed process executions",flush=True)

def core(w):
    checks=tools()
    more={"examples/rv64/나머지.omni":rel.prior("archive")["outputs"]["주함수"]["files"]["계산.obc"]}
    past.legacy.regressions(w,checks,extra=more)
    assert len(read("regression/corpus")["byteIdentical"])==72
    past.extra(w)
    for name,key in (("remainder","cases"),("slots","cases"),("slots","blocked"),("focus","perSuccess")):
        assert rel.prior(name)[key]==read(name)[key]
    print("PASS 72 byte-identical compiler outputs, earlier native and editor controls",flush=True)

def numbers(w,report=None):
    if report is None:report=exact.collect(w)
    assert report==read("exact")
    assert (report["probes"]["cases"],report["probes"]["cutoffs"])==(6720,5825)
    cases=report["cases"]
    assert Counter(v["family"] for v in cases.values())==dict(expression=180,program=11,demo=12,linked=2)
    assert Counter(v["expected"] for v in cases.values() if v["expected"].startswith("E_"))==dict(E_ZERO_DIVIDE=7,E_RESOURCE=3,E_DOMAIN=2)
    assert cases["loop10000"]["bank_switches"]==24
    assert len(cases["full"]["expected"])==4096
    assert all(cases[f"text{k}"]["expected"]==cases[f"packed{k}"]["expected"] for k in range(6))
    for k in ("full","fullPlus","fullDiv","fullRem"):
        assert report["previous"][k]["vm"]=="E_RESOURCE" and not cases[k]["expected"].startswith("E_")
    print("PASS 205 independently executed exact images, 6720 arithmetic and 5825 budget checks",flush=True)

def finish(w):
    a=read("archive")
    assert len(a["outputs"])==6 and a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_정확한분수와큰정수_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("./정확한수확인.ps1" if i==0 else "7,935,278") in page.extract_text()
    return pdf

def main():
    checks=tools()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);verify_costs()
        for name,fn in (("old",core),("exact",numbers),("release",finish)):
            part=w/name;part.mkdir()
            result=fn(part)
            if name=="release":pdf=result
    assert read("history")==evidence()
    previous=rel.prior("verification")
    assert digest(rel.PRIOR)==previous["zipSha256"]
    for k,h in previous["receipts"].items():assert digest(rel.LAST/k)==h,k
    files=[*gallery(),pdf,rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-EXACT.md",
           ROOT/"tmp/pdfs/review_build_exact.py",ROOT/"tests/run_build_exact.ps1",ROOT/"src/seed/rv_exact.inc",
           *(ROOT/"tests"/n for n in ("exact_release.py","test_build_exact.py","review_exact.py","verify_build_exact.py",
               "package_build_exact.py","review_numbers.py","number_probe.c")),
           *(ROOT/"build"/n for n in read("exact")["probes"]["files"]),
           *(exact.REF/n for n in exact.FILES)]
    for k in previous["files"]:
        if k.startswith(("src/","tests/","experiments/ai_view/","tmp/pdfs/review_selected_files","build.ps1")):
            files.append(ROOT/k)
    files.extend((ROOT/"build").glob("omnis-exact-seed-*.json"))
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
             timingRuns=144,bundleChecks=6,receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files},
             **{k:previous[k] for k in older})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
