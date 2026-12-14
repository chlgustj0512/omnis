"""Release evidence for 10-1-3-28 / 2-3-1-58 on a single compiler generation."""
from pathlib import Path
from zipfile import ZipFile
import tempfile,json
from hashlib import sha256
from pypdf import PdfReader
from test_build_flowcheck import (ROOT,OUT,LAST,TOOL,STAGE,EXE,FRESH,STRESS,PRIOR,FILES,RULES,digest,ok,execute,
                                  packed,cases,expectations,read,tools as current,prior)
from package_build_flowcheck import gallery,run_demo,NAME
from trial_ticket_review import trial
from review_flow_cost import SIZES,Counts,source
from ticket_review import combine,report
from test_ticket_review import replay
from statistics import median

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
    prior=json.loads((ROOT/"output/build-duty-0.23/regression/corpus.json").read_bytes())
    assert set(corpus["byteIdentical"])==set(prior["byteIdentical"])
    assert len(corpus["byteIdentical"])==71 and len(corpus["comparedRejections"])==7
    for i,(file,item) in enumerate(corpus["byteIdentical"].items()):
        dest=w/f"fresh{i}.obc";ok(FRESH,"build",ROOT/file,dest)
        assert digest(dest)==item["sha256"],file
    for src,code in corpus["comparedRejections"].items():
        dest=w/"refused.obc"
        a,b=[execute(t,"build",ROOT/src,dest) for t in (EXE,FRESH)]
        assert a.returncode==b.returncode==code and a.stderr==b.stderr and not dest.exists()
    for name,key,total in (("annotations","expressions",3784),("types","statements",8417),
                          ("fields","fields",8758),("words","tokens",66372)):
        assert read(name+"/"+name)["total"][key]==total
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10487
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

def bundle(w):
    a=read("archive")
    assert a["sha256"]==digest(OUT/NAME)
    stage=w/"배포 검수";stage.mkdir()
    with ZipFile(OUT/NAME) as z:
        assert z.testzip() is None and len(z.namelist())==len(gallery())==len(a["files"])==12
        for f in gallery():
            assert z.read(f.name)==f.read_bytes() and digest(f)==a["files"][f.name]
            (stage/f.name).write_bytes(z.read(f.name))
    assert run_demo(stage,a["products"])==a["preview"]
    pdf=ROOT/"output/pdf/OMNIS_실행전작업표검사_0.23-dev.pdf"
    reader=PdfReader(pdf)
    assert len(reader.pages)==2
    for i,page in enumerate(reader.pages):
        assert len(page["/Annots"])==1
        assert ("작업표" if not i else "색인") in page.extract_text()
    return pdf



def current_suite(w):
    data=read("flow");programs=data["programs"];expectations(programs)
    assert len(programs)==55 and data["seed"]==digest(EXE) and data["prior"]==digest(PRIOR)
    assert len(data["matrix"]["rows"])==64 and len(data["invalid"]["mutants"])==7
    assert data["invalid"]["denials"]==["E_ARGUMENT"]*4+["E_NAME","E_BIND_PROFILE"]
    duty=read("duty");base=read("audit/audit");v=read("clients")
    assert data["fresh"]==duty["fresh"]==base["fresh"]==digest(FRESH)
    assert data["stress"]==duty["stress"]==base["stress"]==digest(STRESS)
    assert len(base["programs"])==27 and len(read("audit/views")["rejected"])==24
    assert len(read("audit/sites")["mutants"])==7 and len(base["matrix"]["rows"])==41
    assert len(duty["matrix"]["rows"])==30 and len(v["profile"]["mutations"])==6
    assert len(read("records/records")["programs"])==48 and len(read("stages/stages")["programs"])==16
    assert len(read("stages/field")["graphs"])==22 and len(read("stages/stages")["matrix"]["value"])==108
    assert read("legacy-waits/verification")["executable"]==digest(FRESH)
    for name,n in (("cleanups",22),("fuel",2),("scopes",24),("tasks",17),("modules",0)):
        item=json.loads((ROOT/f"build/omnis-flowcheck-seed-{name}.json").read_bytes())
        assert item["passed"] and item["executable_sha256"]==digest(FRESH) and len(item.get("cases",{}))==n
    assert len(v["negative"])==25 and len(duty["programs"])==len(cases())==40
    assert duty["programs"]==prior.read("duty")["programs"]
    prior.expectations(duty["programs"])
    logs={};joined=read("joins")
    assert len(joined["rejects"])==16 and len(joined["cases"])==44
    for key,text in {**cases(),"linked":None,**{f"batch{n}":source(n) for n in SIZES}}.items():
        if text is None:b=OUT/"audit/작업연결.obc"
        else:
            p=packed(w,key,text);b=w/f"{key}.obc"
            ok(TOOL,"build",p,b)
        out=ok(TOOL,"check-tasks",b)
        assert out==ok(FRESH,"check-tasks",b)==ok(STRESS,"check-tasks",b)
        flow=json.loads(out)
        if key in programs:assert programs[key]["flow"]==flow
        raw=ok(TOOL,"audit-tasks",b,"--events","--require-read" if key=="linked" else "--responsibility")
        assert raw==prior.capture(key).read_bytes()
        if key in duty["programs"]:assert raw==(OUT/f"captures/{key}.jsonl").read_bytes()
        a=prior.parsed(raw,b);logs[key]=a
        rows=combine(a,flow)
        assert report(a,rows,detail=True)==joined["cases"][key]["view"]
    assert replay(logs,Counts())==read("decisions")
    print("PASS conditional paths, compatibility, scope check and joins",flush=True)

def costs():
    data=read("cost")
    assert data["prior"]==digest(PRIOR)
    for n in SIZES:
        ref=prior.read("cost")["cases"][str(n)]
        case=data["cases"][str(n)]
        assert case["image"]==ref["image"] and case["package"]==ref["package"]
        for item in case["measurements"].values():
            assert len(item["samples"])==12
            for k in ("ms","peakWorkingSet"):
                assert round(median(row[k] for row in item["samples"]),3)==item[k]
    baseline=ROOT/"output/build-audit-0.23/controls.json"
    assert read("controls")["reference"]==digest(baseline)
    assert read("controls")["cases"]==json.loads(baseline.read_bytes())["cases"]
    results=trial()
    assert results==read("trials") and results["tasks"]==96
    assert results["calls"]==96+sum(r["retries"] for r in results["combined"].values())
    alternate=trial(metric=True)
    assert alternate==read("queries") and alternate["tasks"]==32
    assert alternate["calls"]==32+alternate["combined"]["metric"]["retries"]
    results["calls"]+=alternate["calls"]
    results["tasks"]+=alternate["tasks"]
    print("PASS sample medians, cross-language edits and model replay",flush=True)
    return results
def main():
    tools=current()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);regressions(w,tools);current_suite(w);results=costs();pdf=bundle(w)
    files=[*gallery(),RULES,pdf,ROOT/"build.ps1",ROOT/"docs/implementation/BUILD-FLOWCHECK.md",
           *(ROOT/"src/seed"/n for n in ("main.c","ticket_flow.inc","core_execute.inc","tasks.inc","task_audit.inc",
              "task_responsibility.inc","core_ir.inc","obc_flow.inc","bytecode.inc","number.c")),
           *(ROOT/"src/bootstrap/bind"/n for n in ("작업검사.omni","작업책임.omni","local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_flowcheck.py","test_ticket_review.py","trial_ticket_review.py",
             "review_flow_cost.py","verify_build_flowcheck.py","run_build_flowcheck.ps1","package_build_flowcheck.py",
             "test_build_duty.py","test_duty_clients.py","trial_task_duty.py","review_task_controls.py",
             "test_build_audit.py","test_effect_sites.py","test_task_audit_clients.py","trial_task_audit.py",
             "review_task_audit.py","test_wait_sites.py","test_build_stages.py","test_field_routes.py",
             "test_build_record_results.py","test_standalone_build.py","review_build_paths.py","review_field_model.py",
             "test_tasks.py","test_task_scopes.py","test_task_fuel.py","test_effects.py","test_modules.py",
             "test_channels.py","test_channel_records.py","test_cleanups.py","review_build_types.py","review_fold_file.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("ticket_review.py","task_audit.py","task_sites.py","wait_view.py",
                 "benchmark.py","compare.py","model_trials.py","referrer_trials.py")),
           *sorted((ROOT/"build").glob("omnis-flowcheck-seed-*.json")),
           ROOT/"tmp/pdfs/review_build_flowcheck.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    for key,expected in prior.read("verification")["receipts"].items():
        assert digest(LAST/key)==expected,key
    assert digest(PRIOR)==prior.read("verification")["zipSha256"]
    files.append(LAST/"verification.json")
    refs={p.relative_to(OUT).as_posix():digest(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=tools,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
                programsMatched=71,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=64,
                stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=25,dutyPrograms=40,badCheckers=7,
                flowCases=55,joinedCaptures=44,replayedChoices=108,modelTasks=results["tasks"],modelCalls=results["calls"],pdfPages=2,
                receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    (OUT/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(refs),"receipts",len(result["files"]),"files",results["calls"],"calls")
if __name__=="__main__":main()
