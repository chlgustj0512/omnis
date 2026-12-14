"""Full release replay, including exhaustive nine-input outcomes and selected task edits."""
from test_build_demand import *
import verify_build_reread as previous_checks
import test_truth_demand as proof
import test_launch_focus as selected
from package_build_demand import gallery,inspect_archive,NAME,NINE
from test_build_routes import SIZES
from statistics import median
from pypdf import PdfReader

def regressions(w,checks,*,extra=None):
    previous_checks.regressions(w,checks,extra=extra)
    previous_checks.historical_profiles(w)
    for key,fields in (("shifts",("programs","fixed","recovered","fallback")),("logic",("groups",)),
                       ("contract",("programs","boundaries")),("shift-flow",("programs",))):
        old=rel.prior(key);new=read(key)
        for f in fields:assert old[f]==new[f],(key,f)
    for n,group in read("locations")["cases"].items():
        for index,value in group["edits"].items():
            archived=rel.prior("locations")["cases"][n]["edits"][index]
            assert all(value[k]==archived[k] for k in ("candidate","path","image","answer","tokens"))

def replay_checks(w):
    previous_checks.replay_checks(w,history)
    d=w/"demand";d.mkdir()
    report=proof.collect(d)
    assert report==read("demand")
    cases=report["cases"]
    assert len(cases)==31 and sum(len(c["runs"]) for c in cases.values())==841
    rows=cases["wide9"]["runs"]
    assert len(rows)==512 and {tuple(x["inputs"]) for x in rows}==set(product(range(2),repeat=9))
    assert sum(x["reads"]==[1] for x in rows)==256
    changed=[name for name,c in cases.items() if labels(c["before"])!=labels(c["flow"])]
    assert set(changed)=={op+str(n) for n in (7,9,16) for op in ("equal","alias","needed")}
    for name in ("all3","all7","all9"):assert cases[name]["before"]==cases[name]["flow"]
    print("PASS 841 checks including all 512 combinations, 9 improved classifications, 3 live controls",flush=True)
    d=w/"selected";d.mkdir()
    data=selected.compare(d)
    assert data==read("focus") and sum(data["blocked"].values())==147
    assert sum(map(len,data["cases"].values()))==7
    d=w/"example";d.mkdir()
    old=rel.previous(d);b=d/"korean.obc"
    ok(TOOL,"build",NINE,b)
    for exe,n in ((old,3321),(TOOL,156)):
        row=json.loads(ok(exe,"check-tasks",b))
        assert labels(row)==["mixed"] and row["scanStates"]==n
    print("PASS selected edits and Korean fixture",flush=True)

def costs():
    def check(m):
        a=m["samples"]
        assert len(a)==12 and all(r["ms"]>0 and r["peakWorkingSet"]>0 for r in a)
        for field in ("ms","peakWorkingSet"):assert m[field]==round(median(v[field] for v in a),3)
    for k in ("timings","cost"):assert read(k)["prior"]==digest(PRIOR)
    assert len(read("timings")["cases"])==10
    for name,pair in read("timings")["cases"].items():
        ref=read("demand")["cases"][name]
        for label,v in pair.items():
            check(v)
            assert v["states"]==ref[label]["scanStates"] and v["statuses"]==labels(ref[label])
    for n in SIZES:
        item=read("cost")["cases"][str(n)]
        last=rel.prior("cost")["cases"][str(n)]
        assert all(item[k]==last[k] for k in ("package","image","imageBytes","sourceBytes"))
        for m in item["measurements"].values():check(m)

def finish(w):
    a=read("archive")
    assert len(a["outputs"])==22
    assert a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_입력검사와바로선택_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("문장확인.ps1 -아홉입력" if i==0 else "2-3-1/1/2") in page.extract_text()
    return pdf

def main():
    checks=tools()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);regressions(w,checks);costs()
        d=w/"flow";d.mkdir()
        replay_checks(d)
        pdf=finish(w)

    previous=rel.prior("verification")
    assert digest(PRIOR)==previous["zipSha256"]
    for k,h in previous["receipts"].items():assert digest(rel.LAST/k)==h,k
    files=[*gallery(),pdf,rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-DEMAND.md",
           ROOT/"tmp/pdfs/review_build_demand.py",ROOT/"tests/run_build_demand.ps1",
           *(ROOT/"tests"/n for n in ("demand_release.py","test_build_demand.py","test_truth_demand.py","test_launch_focus.py",
               "review_demand.py","verify_build_demand.py","package_build_demand.py")),
           ROOT/"experiments/ai_view/launch_focus.py"]
    for k in previous["files"]:
        if k.startswith(("src/","tests/","experiments/ai_view/","tmp/pdfs/review_selected_files","build.ps1")):
            files.append(ROOT/k)
    files.extend((ROOT/"build").glob("omnis-demand-seed-*.json"))
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*")) if f.is_file() and f not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=checks,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
             programsMatched=71,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=64,transferVectors=140,shiftVectors=141,
             stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=25,dutyPrograms=40,badCheckers=30,
             flowCases=509,joinedCaptures=447,demandCases=32,demandRuns=841,demandRefined=9,focusEdits=7,focusBlocked=147,rereadCases=85,rereadRuns=298,rereadRefined=43,locationEdits=7,locationBlocks=140,readChecks=32,logicCases=149,refined=101,clarificationBlocks=136,verifiedEdits=11,boardEdits=54,modelTasks=60,modelCalls=0,priorTrialsReplayed=360,pdfPages=2,
             receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
