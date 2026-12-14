"""Replay this generation with frozen inputs, old tools and independent expected values."""
import logic_release as rel
rel.setup()
from test_build_logic import *
import verify_build_shifts as previous_checks
from test_build_routes import prev,cases
from package_build_logic import gallery,inspect_archive,NAME
import test_launch_clarify as clarify
import review_clarify as retry
from test_task_pc_edit import positions
from test_launch_edit import generate,negative
from review_routes import controls
from statistics import median
from pypdf import PdfReader
from test_build_routes import SIZES

def regressions(w,tools):
    for f in OUT.rglob("*.json"):
        if "legacy-waits" in f.parts or f.name in ("verification.json","예약조회.json"):continue
        item=json.loads(f.read_bytes())
        assert item["toolSha256"]==(tools[FILES[0]] if f.name=="focused.json" else tools),f
    checks={k:read("regression/"+k) for k in ("self","corpus","errors","reviews","examples","native","links","time","hardware")}
    assert checks["self"]["generations"]==[[tools["generator.obc"],tools["contracts.obc"]]]*2
    assert checks["self"]["childLaunchControlRejected"]
    assert checks["errors"]["rejectedGenerators"]=={"reject":"E_PLAN_CHECK","effect":"E_FOLD_EFFECT"}
    assert checks["reviews"]["wrongBase"]=="stale" and checks["reviews"]["matchingBase"]=="renamed"
    assert sum(len(v["cases"]) for v in checks["examples"]["programs"].values())==27
    assert len(checks["native"]["programs"])==5 and checks["links"]["league"]["value"]=="12"
    assert checks["time"]["prepared"]
    hw=checks["hardware"]
    assert hw["seedVerilogEqual"] and (hw["inputs"],hw["valid"],hw["rangeFailures"])==(2048,1280,768)
    corpus=checks["corpus"]
    assert corpus["reference"]["sha256"]==digest(EXE)
    prior=json.loads((ROOT/"output/build-shifts-0.23/regression/corpus.json").read_bytes())
    assert set(corpus["byteIdentical"])==set(prior["byteIdentical"])
    assert len(corpus["byteIdentical"])==71 and len(corpus["comparedRejections"])==7
    for i,(file,item) in enumerate(corpus["byteIdentical"].items()):
        dest=w/f"fresh{i}.obc";ok(FRESH,"build",ROOT/file,dest)
        assert digest(dest)==item["sha256"],file
    for src,code in corpus["comparedRejections"].items():
        dest=w/"refused.obc"
        a,b=[execute(t,"build",ROOT/src,dest) for t in (EXE,FRESH)]
        assert a.returncode==b.returncode==code and a.stderr==b.stderr and not dest.exists()
    for name,key,total in (("annotations","expressions",3842),("types","statements",8525),
                          ("fields","fields",8919),("words","tokens",67274)):
        assert read(name+"/"+name)["total"][key]==total
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10595
    assert sum(x["comparisons"] for x in read("fills/states")["cases"])==408
    for key,n in (("paths",75),("cases",59),("results",60),("collections",52)):
        assert len(read(key+"/"+key)["programs"])==n
    assert len(read("results/history")["paths"])==20 and len(read("collections/uses")["paths"])==23
    assert read("collections/replay")["counts"]==dict(functionBlocked=34,usesBlocked=16,functionEdits=14,usesEdits=32)
    assert read("results/replay")["counts"]==dict(paired=9,badSnapshot=15,functionBlocked=36,historyBlocked=19,functionEdits=12,historyEdits=29)
    for key in ("impact/impact","client","members/members","space/space","space/publication","names/names","names/contexts",
                "fills/fills","paths/rounds"):
        assert read(key)["toolSha256"]==tools
    print("PASS generations, stable bytecode and rejections, historical checks",flush=True)


def historical_profiles(w):
    base=read("audit/audit");duty=read("duty");v=read("clients")
    assert read("shifts")["fresh"]==duty["fresh"]==base["fresh"]==digest(FRESH)
    assert read("shifts")["stress"]==duty["stress"]==base["stress"]==digest(STRESS)
    assert len(base["programs"])==27 and len(read("audit/views")["rejected"])==24
    assert len(read("audit/sites")["mutants"])==7 and len(base["matrix"]["rows"])==41
    assert len(duty["matrix"]["rows"])==30 and len(v["profile"]["mutations"])==6
    assert len(read("records/records")["programs"])==48 and len(read("stages/stages")["programs"])==16
    assert len(read("stages/field")["graphs"])==22 and len(read("stages/stages")["matrix"]["value"])==108
    assert read("legacy-waits/verification")["executable"]==digest(FRESH)
    for name,n in (("cleanups",22),("fuel",2),("scopes",24),("tasks",17),("modules",0)):
        item=json.loads((ROOT/f"build/omnis-logic-seed-{name}.json").read_bytes())
        assert item["passed"] and item["executable_sha256"]==digest(FRESH) and len(item.get("cases",{}))==n
    assert len(v["negative"])==25 and len(duty["programs"])==len(cases())==40
    assert duty["programs"]==rel.prior("duty")["programs"]
    prev.prior.expectations(duty["programs"])
    for n in SIZES:assert generate(w/str(n),n,verify=True)==read("launch")["cases"][str(n)]
    assert negative(w)==read("launch")["negative"]
    site=w/"positions";site.mkdir()
    assert positions(site)==read("positions")
    assert controls()==read("edits")
    assert read("controls")["cases"]==rel.prior("controls")["cases"]
    assert read("edits")["cases"]==rel.prior("edits")["cases"]
    print("PASS historic profiles, Python and native edits",flush=True)

def replay_checks(w):
    previous_checks.replay_checks(w)
    # Identical historical inputs must still produce the archived outputs,
    # including the exact bytecode and all recorded ticket effects.
    for key,groups in (("shifts",("programs","fixed","recovered","fallback")),("contract",("programs","boundaries")),
                       ("shift-flow",("programs",)),("launch",("cases",))):
        before=rel.prior(key);after=read(key)
        for group in groups:assert after[group]==before[group],(key,group)
    folder=w/"logic";folder.mkdir()
    result=summarize(folder)
    assert result==read("logic") and len(result["mutations"])==7
    rows=[r for group in result["groups"].values() for r in group.values()]
    assert len(rows)==149 and sum("actual" in r for r in rows)==114
    changed=[r for r in rows if labels(r["before"])!=labels(r["flow"])]
    assert len(changed)==101 and sum("actual" in r for r in changed)==81
    assert all(labels(r["before"]) in (["mixed"],["review"]) and labels(r["flow"]) in (["wait"],["drop"]) for r in changed)
    print("PASS 149 new conditions, including 114 observed runs and 101 refined classifications",flush=True)
    data=read("clarify")
    assert data["blocked"]==clarify.guards() and sum(data["blocked"].values())==136
    for case in data["cases"].values():
        for item in case.values():
            for call in item["calls"]:
                cost=call.pop("cost")
                assert cost["ms"]>0 and cost["peakWorkingSet"]>0
    assert data["cases"]==clarify.trials(False)
    assert data["average"]==clarify.average(data["cases"])
    assert read("clarify-replay")==retry.compare()
    print("PASS question costs and negative controls",flush=True)

def costs():
    def check(m):
        a=m["samples"]
        assert len(a)==12 and all(r["ms"]>0 and r["peakWorkingSet"]>0 for r in a)
        for field in ("ms","peakWorkingSet"):assert m[field]==round(median(v[field] for v in a),3)
    for k in ("timings","cost"):assert read(k)["prior"]==digest(PRIOR)
    assert len(read("timings")["cases"])==8
    for name,pair in read("timings")["cases"].items():
        ref=next(g[name] for g in read("logic")["groups"].values() if name in g)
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
    assert a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_조건과작업확인_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("조건확인.ps1 -조건" if i==0 else "686") in page.extract_text()
    return pdf

def main():
    checks=tools()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);regressions(w,checks);historical_profiles(w);costs()
        d=w/"flow";d.mkdir()
        replay_checks(d)
        pdf=finish(w)

    previous=rel.prior("verification")
    assert digest(PRIOR)==previous["zipSha256"]
    for k,h in previous["receipts"].items():assert digest(rel.LAST/k)==h,k
    files=[*gallery(),pdf,rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-LOGIC.md",
           ROOT/"tmp/pdfs/review_build_logic.py",ROOT/"tests/run_build_logic.ps1",
           *(ROOT/"tests"/n for n in ("logic_release.py","test_build_logic.py","test_launch_clarify.py",
               "review_clarify.py","review_logic.py","verify_build_logic.py","package_build_logic.py")),
           ROOT/"experiments/ai_view/launch_clarify.py"]
    for k in previous["files"]:
        if k.startswith(("src/","tests/","experiments/ai_view/","tmp/pdfs/review_selected_files","build.ps1")):
            files.append(ROOT/k)
    files.extend((ROOT/"build").glob("omnis-logic-seed-*.json"))
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*")) if f.is_file() and f not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=checks,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
             programsMatched=71,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=64,transferVectors=140,shiftVectors=141,
             stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=25,dutyPrograms=40,badCheckers=24,
             flowCases=393,joinedCaptures=333,logicCases=149,refined=101,clarificationBlocks=136,verifiedEdits=11,boardEdits=54,modelTasks=60,modelCalls=0,priorTrialsReplayed=360,pdfPages=2,
             receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
