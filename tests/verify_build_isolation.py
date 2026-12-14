"""Release evidence for 10-1-3-30 / 2-3-1-60 on a single compiler generation."""
from pathlib import Path
from zipfile import ZipFile
import tempfile,json
from pypdf import PdfReader
import isolation_release as release
release.setup()
from test_build_routes import (ROOT,OUT,LAST,TOOL,STAGE,EXE,FRESH,STRESS,PRIOR,FILES,digest,ok,execute,
                               packed,cases,verify,read,tools as current,prev as prior,additions,parsed,custom,SIZES,MAIN)
from test_build_flowcheck import RULES
from package_build_isolation import gallery,run_demo,NAME
from trial_launch_scope import trial
from test_task_pc_edit import positions
from test_launch_edit import generate,negative
from review_routes import controls
from ticket_review import combine
from statistics import median

from verify_build_routes import regressions
from review_isolation import identity
from test_launch_scope import replay,guards,Counts
import test_build_isolation as isolation

def bundle(w):
    a=read("archive")
    assert a["sha256"]==digest(OUT/NAME)
    stage=w/"배포 검수";stage.mkdir()
    with ZipFile(OUT/NAME) as z:
        assert z.testzip() is None and len(z.namelist())==len(gallery())==len(a["files"])==12
        for f in gallery():
            assert z.read(f.name)==f.read_bytes() and digest(f)==a["files"][f.name]
            (stage/f.name).write_bytes(z.read(f.name))
    assert run_demo(stage,read("launch")["cases"]["3"])==a["preview"]
    pdf=ROOT/"output/pdf/OMNIS_범위선택과분리검사_0.23-dev.pdf"
    reader=PdfReader(pdf)
    assert len(reader.pages)==2
    for i,page in enumerate(reader.pages):
        assert len(page["/Annots"])==1
        text=page.extract_text()
        assert ("포장" if not i else "보류") in text
        assert ("./범위선택.ps1 -범위 문장전체 -열람 일부 -확인 3-3-1" if not i else "./범위선택.ps1 -분리검사") in text
    return pdf



def current_suite(w):
    data=read("routes");programs=data["programs"];verify(programs)
    assert len(programs)==103 and data["prior"]==digest(PRIOR)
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
        item=json.loads((ROOT/f"build/omnis-isolation-seed-{name}.json").read_bytes())
        assert item["passed"] and item["executable_sha256"]==digest(FRESH) and len(item.get("cases",{}))==n
    assert len(v["negative"])==25 and len(duty["programs"])==len(cases())==40
    assert duty["programs"]==prior.read("duty")["programs"]
    prior.prior.expectations(duty["programs"])
    texts={**cases(),**{n:v[0] for n,v in {**custom(),**additions()}.items()}}
    count=0
    for name,item in programs.items():
        extra=[];opts=[]
        if name=="linked":
            p=MAIN;extra=["--lock",LAST/"audit/작업.lock","--library",LAST/"audit/작업분기.ons"]
        elif name=="alternate":
            p=prior.GIVE;opts=["접수"]
        else:p=packed(w,name,texts[name])
        b=w/(name+".obc")
        assert digest(p)==item["source"]
        ok(TOOL,"build",p,b,*extra)
        flow=item["flow"]
        assert digest(b)==flow["artifactSha256"] and b.stat().st_size==item["bytes"]
        assert item["rejected"]==(flow["counts"]["drop"]>0)
        for tool in (TOOL,FRESH,STRESS):
            assert json.loads(ok(tool,"check-tasks",b,*opts))==flow
        if "actual" in item:
            log=parsed(ok(TOOL,"audit-tasks",b,"--events","--responsibility"),b)
            assert log.digest==item["capture"] and combine(log,flow)==item["actual"]
            count+=1
    assert count==94
    for n in SIZES:assert generate(w/str(n),n,verify=True)==read("launch")["cases"][str(n)]
    assert negative(w)==read("launch")["negative"]
    site=w/"positions";site.mkdir()
    assert positions(site)==read("positions")
    assert controls()==read("edits")
    print("PASS 103 paths, 94 executions, 9 edits and control groups",flush=True)

def costs():
    data=read("cost")
    assert data["prior"]==digest(release.PRIOR)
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
    assert results==read("preflight")
    assert results["reference"]==digest(release.LAST/"scoped.json")
    checks=read("scope-checks")
    assert guards()==checks["guards"] and checks["paired"]["scoped"]["before"]==results["before"]
    assert checks["paired"]==replay(Counts())
    assert len(checks["local"])==9
    for row in checks["local"]:
        assert row["candidate"]==read("launch")["cases"][row["n"]]["edits"][row["label"]]["candidate"]
        assert [r["command"] for r in row["calls"]]==["build","replace-task-int","build"]
        assert all(r["stats"]["peakWorkingSet"]>0 and r["stats"]["ms"]>0 for r in row["calls"])
    for r in results["rows"]+results["explicit"]:
        assert bool(r["candidate"])==(r["correct"] and not r["hold"])
        if r["hold"]:assert not r["attempts"] and r["correct"]
    assert results["after"]["all"]["tasks"]==72 and len(results["explicit"])==18
    m=read("paired-limits")
    assert len(m["pairs"])==20 and sum(x["matched"] for x in m["pairs"].values())==23
    assert len(m["cost"])==4
    for key,pair in m["pairs"].items():
        assert pair["complete"]["scanComplete"]
        exact={identity(s):s["status"] for s in pair["complete"]["sites"]}
        row=read("isolation")["programs"][key]["flow"]
        assert set(exact)<={identity(s) for s in row["sites"]}
        assert all(s["status"]=="review" or s["status"]==exact[identity(s)] for s in row["sites"])
    for d in m["cost"].values():
        for row in d.values():
            assert len(row["samples"])==12
            for k in ("ms","peakWorkingSet"):assert round(median(x[k] for x in row["samples"]),3)==row[k]
    print("PASS two-model replay, paired limits, scope checks and matched controls",flush=True)
    return results

def main():
    tools=current()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);regressions(w,tools);current_suite(w)
        sub=w/"isolation";sub.mkdir()
        assert isolation.collect(sub)==read("isolation")
        results=costs();pdf=bundle(w)
    files=[*gallery(),RULES,pdf,ROOT/"build.ps1",ROOT/"docs/implementation/BUILD-ISOLATION.md",
           *(ROOT/"src/seed"/n for n in ("main.c","value_flow.inc","structure_tools.inc","ticket_flow.inc","core_execute.inc","tasks.inc","task_audit.inc",
              "task_responsibility.inc","core_ir.inc","obc_flow.inc","bytecode.inc","number.c")),
           *(ROOT/"src/bootstrap/bind"/n for n in ("작업검사.omni","작업책임.omni","local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_routes.py","test_launch_edit.py","test_task_pc_edit.py","trial_launch_edit.py","review_routes.py","test_build_flowcheck.py","test_ticket_review.py","trial_ticket_review.py",
             "review_flow_cost.py","verify_build_routes.py","verify_build_isolation.py","run_build_isolation.ps1",
             "test_build_isolation.py","review_isolation.py","isolation_release.py","test_launch_scope.py","trial_launch_scope.py","package_build_isolation.py","package_build_routes.py",
             "test_build_duty.py","test_duty_clients.py","trial_task_duty.py","review_task_controls.py",
             "test_build_audit.py","test_effect_sites.py","test_task_audit_clients.py","trial_task_audit.py",
             "review_task_audit.py","test_wait_sites.py","test_build_stages.py","test_field_routes.py",
             "test_build_record_results.py","test_standalone_build.py","review_build_paths.py","review_field_model.py",
             "test_tasks.py","test_task_scopes.py","test_task_fuel.py","test_effects.py","test_modules.py",
             "test_channels.py","test_channel_records.py","test_cleanups.py","review_build_types.py","review_fold_file.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("launch_scope.py","launch_edit.py","ticket_review.py","task_audit.py","task_sites.py","wait_view.py",
                 "benchmark.py","compare.py","model_trials.py","referrer_trials.py")),
           *sorted((ROOT/"build").glob("omnis-isolation-seed-*.json")),
           ROOT/"tmp/pdfs/review_build_isolation.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    for key,expected in release.prior("verification")["receipts"].items():
        assert digest(release.LAST/key)==expected,key
    assert digest(release.PRIOR)==release.prior("verification")["zipSha256"]
    files.append(release.LAST/"verification.json")
    refs={p.relative_to(OUT).as_posix():digest(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=tools,priorZip=digest(release.PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
                programsMatched=71,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=64,
                stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=25,dutyPrograms=40,badCheckers=7,
                flowCases=125,joinedCaptures=110,verifiedEdits=11,partialScans=22,modelTasks=results["after"]["all"]["tasks"],
                modelCalls=results["after"]["all"]["calls"],priorTrialsReplayed=168,scopeSelections=18,pdfPages=2,
                receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    (OUT/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(refs),"receipts",len(result["files"]),"files",result["modelCalls"],"calls")
if __name__=="__main__":main()
