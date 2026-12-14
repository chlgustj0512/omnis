"""Replay this generation with frozen inputs, old tools and independent expected values."""
import reread_release as rel
rel.setup()
from test_build_reread import *
import verify_build_logic as priorlogic
import test_launch_location as positions_test
from test_build_routes import prev,cases
from package_build_reread import gallery,inspect_archive,NAME
from test_task_pc_edit import positions
from test_launch_edit import generate,negative
from review_routes import controls
from statistics import median
from pypdf import PdfReader
from test_build_routes import SIZES

def regressions(w,tools,*,extra=None):
    for f in OUT.rglob("*.json"):
        if f.name in ("chunk-files.json","chunk-budget.json"):continue
        if "legacy-waits" in f.parts or f.name in ("verification.json","예약조회.json"):continue
        item=json.loads(f.read_bytes())
        assert item["toolSha256"]==(tools[FILES[0]] if f.name=="focused.json" else tools),f
    chunks=read("chunk-files");limits=read("chunk-budget");sample=limits["large"]
    assert chunks["runtime"]==limits["runtime"]==digest(FRESH)
    assert len(chunks["cases"])==6 and len(limits["cases"])==15 and limits["invalidEvidenceRejected"]==8
    assert sample["fileBytes"]==16777223 and sample["kernelReads"]==4098
    assert chunks["cancelRecoveries"] and limits["zeroBudgetHostError"]["lastRead"]["state"]=="error"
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
    prior=json.loads((ROOT/"output/build-logic-0.23/regression/corpus.json").read_bytes())
    extra=extra or {}
    assert not (extra.keys() & prior["byteIdentical"].keys())
    for path,known in extra.items():
        assert corpus["byteIdentical"][path]["sha256"]==known
    assert set(corpus["byteIdentical"])==set(prior["byteIdentical"])|set(extra)
    assert len(corpus["byteIdentical"])==71+len(extra) and len(corpus["comparedRejections"])==7
    for i,(file,item) in enumerate(corpus["byteIdentical"].items()):
        dest=w/f"fresh{i}.obc";ok(FRESH,"build",ROOT/file,dest)
        assert digest(dest)==item["sha256"],file
    for src,code in corpus["comparedRejections"].items():
        dest=w/"refused.obc"
        a,b=[execute(t,"build",ROOT/src,dest) for t in (EXE,FRESH)]
        assert a.returncode==b.returncode==code and a.stderr==b.stderr and not dest.exists()
    # The self-hosted argument selection rules add 46 statements to the
    # checker. Require the matching checker bytes, with no change elsewhere.
    locations=read("layout/locations")["locations"]
    kernel=locations["contracts.omni"]["sha256"]
    additions=(0,0,0,0,0)
    if kernel=="e1d89e63e548d921dfaa8111388377be8f10e0a6b25e89b7a6c7a02b4be16c03":
        assert digest(ROOT/"build/standalone/contracts.omni")==kernel
        additions=(18,46,42,164,46)
        def same_inputs(path,rows,field,delta):
            prior=json.loads((ROOT/"output/build-opt-0.23"/path).read_bytes())[rows]
            current=read(path[:-5])[rows]
            assert prior.keys()==current.keys()
            assert {k for k in prior if prior[k]!=current[k]}=={"contracts.omni"}
            assert current["contracts.omni"]["sha256"]==kernel
            assert current["contracts.omni"][field]-prior["contracts.omni"][field]==delta
        same_inputs("layout/locations.json","locations","nodes",additions[4])
    for i,(name,key,total) in enumerate((("annotations","expressions",3851),("types","statements",8549),
                          ("fields","fields",8942),("words","tokens",67365))):
        assert read(name+"/"+name)["total"][key]==total+additions[i]
        if additions[i]:same_inputs(name+"/"+name+".json","documents",key,additions[i])
    assert sum(x["nodes"] for x in locations.values())==10619+additions[4]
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
        item=json.loads((ROOT/f"build/{FRESH.stem}-{name}.json").read_bytes())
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

def replay_checks(w,retest=collect):
    priorlogic.replay_checks(w)
    assert read("logic")["groups"]==rel.prior("logic")["groups"]
    d=w/"reread";d.mkdir()
    report=retest(d)
    assert report==read("reread") and len(report["mutations"])==6
    rows=[v for g in report["groups"].values() for v in g.values()]
    assert len(rows)==85 and sum("runs" in r for r in rows)==84 and sum(len(r.get("runs",[])) for r in rows)==298
    changed=[r for r in rows if labels(r["before"])!=labels(r["flow"])]
    assert len(changed)==43
    assert all(labels(r["before"]) in (["mixed"],["review"]) and labels(r["flow"]) in (["wait"],["drop"]) for r in changed)
    assert sum(labels(r["flow"])==["drop"] for r in changed)==22
    print("PASS 85 repeated read programs, 43 refinements and 298 concrete checks",flush=True)
    d=w/"locations";d.mkdir()
    archived=read("locations")
    for case in archived["cases"].values():
        for edit in case["edits"].values():
            for call in edit["calls"]:
                cost=call.pop("cost")
                assert cost["ms"]>0 and cost["peakWorkingSet"]>0
    assert archived==positions_test.evaluate(d,verify=True)
    assert sum(archived["blocked"].values())==140
    assert sum(len(group["edits"]) for group in archived["cases"].values())==7
    print("PASS 7 guarded location edits, 140 refusals",flush=True)

def costs():
    def check(m):
        a=m["samples"]
        assert len(a)==12 and all(r["ms"]>0 and r["peakWorkingSet"]>0 for r in a)
        for field in ("ms","peakWorkingSet"):assert m[field]==round(median(v[field] for v in a),3)
    for k in ("timings","cost"):assert read(k)["prior"]==digest(PRIOR)
    assert len(read("timings")["cases"])==8
    for name,pair in read("timings")["cases"].items():
        ref=next(g[name] for g in read("reread")["groups"].values() if name in g)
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
    pdf=ROOT/"output/pdf/OMNIS_반복입력과문장선택_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("문장확인.ps1 -조건" if i==0 else "2-3-1/1/2") in page.extract_text()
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
    files=[*gallery(),pdf,rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-REREAD.md",
           ROOT/"tmp/pdfs/review_build_reread.py",ROOT/"tests/run_build_reread.ps1",
           ROOT/"src/seed/obc_flow.inc",ROOT/"src/seed/ticket_flow.inc",ROOT/"tests/file_probe.c",
           *(ROOT/"tests"/n for n in ("reread_release.py","test_build_reread.py","test_launch_location.py",
               "review_reread.py","verify_build_reread.py","package_build_reread.py")),
           ROOT/"experiments/ai_view/launch_location.py",ROOT/"experiments/ai_view/launch_edit.py"]
    for k in previous["files"]:
        if k.startswith(("src/","tests/","experiments/ai_view/","tmp/pdfs/review_selected_files","build.ps1")):
            files.append(ROOT/k)
    files.extend((ROOT/"build").glob("omnis-reread-seed-*.json"))
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*")) if f.is_file() and f not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=checks,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
             programsMatched=71,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=64,transferVectors=140,shiftVectors=141,
             stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=25,dutyPrograms=40,badCheckers=30,
             flowCases=478,joinedCaptures=417,rereadCases=85,rereadRuns=298,rereadRefined=43,locationEdits=7,locationBlocks=140,readChecks=32,logicCases=149,refined=101,clarificationBlocks=136,verifiedEdits=11,boardEdits=54,modelTasks=60,modelCalls=0,priorTrialsReplayed=360,pdfPages=2,
             receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
