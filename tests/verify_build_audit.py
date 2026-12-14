"""Release evidence for 10-1-3-26 / 2-3-1-56 on a single compiler generation."""
from pathlib import Path
from zipfile import ZipFile
import tempfile,json
from hashlib import sha256
from pypdf import PdfReader
from test_build_audit import (ROOT,OUT,EXE,FRESH,STRESS,TOOL,STAGE,FILES,PRIOR,MAIN,LIB,FOUND,MISS,RULES,tools as current,
                              ok,execute,digest,expectations,programs,TaskAudit,packed,wire,uid)
from package_build_audit import gallery,run_demo,NAME
from review_task_audit import source,query,Counts,SIZES
from review_task_controls import compare
from review_task_trials import review
from test_task_audit_clients import test_link,invalid,test_views,context_checks
from statistics import median

def read(name):
    return json.loads((OUT/(name+".json")).read_bytes())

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
    assert len(corpus["byteIdentical"])==69 and len(corpus["comparedRejections"])==7
    for i,(file,item) in enumerate(corpus["byteIdentical"].items()):
        dest=w/f"fresh{i}.obc";ok(FRESH,"build",ROOT/file,dest)
        assert digest(dest)==item["sha256"],file
    for src,code in corpus["comparedRejections"].items():
        dest=w/"refused.obc"
        a,b=[execute(t,"build",ROOT/src,dest) for t in (EXE,FRESH)]
        assert a.returncode==b.returncode==code and a.stderr==b.stderr and not dest.exists()
    for name,key,total in (("annotations","expressions",3750),("types","statements",8339),
                          ("fields","fields",8700),("words","tokens",66152)):
        assert read(name+"/"+name)["total"][key]==total
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10409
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
        assert z.testzip() is None and len(z.namelist())==len(gallery())==len(a["files"])==15
        for f in gallery():
            assert z.read(f.name)==f.read_bytes() and digest(f)==a["files"][f.name]
            (stage/f.name).write_bytes(z.read(f.name))
    assert run_demo(stage,a["products"])==a["preview"]
    pdf=ROOT/"output/pdf/OMNIS_작업결과와모듈검사_0.23-dev.pdf"
    reader=PdfReader(pdf)
    assert len(reader.pages)==2
    for i,page in enumerate(reader.pages):
        assert len(page["/Annots"])==1
        assert ("저장 공간 부족" if not i else "토큰") in page.extract_text()
    return pdf


def check_audit(w):
    data=read("audit");views=read("views");sites=read("sites")
    assert data["fresh"]==digest(FRESH) and data["stress"]==digest(STRESS)
    assert data["prior"]==digest(PRIOR) and data["seed"]==digest(EXE)
    assert len(data["matrix"]["rows"])==41
    ws=read("legacy-waits/verification")
    assert ws["executable"]==digest(FRESH) and len(ws["cases"])==11
    for name,n in (("cleanups",22),("fuel",2),("scopes",24),("tasks",17),("modules",0)):
        item=json.loads((ROOT/f"build/omnis-audit-seed-{name}.json").read_bytes())
        assert item["passed"] and item["executable_sha256"]==digest(FRESH) and len(item.get("cases",{}))==n
    assert len(read("records/records")["programs"])==48 and len(read("stages/stages")["programs"])==16
    assert len(read("stages/field")["graphs"])==22 and len(read("stages/stages")["matrix"]["value"])==108
    assert len(data["programs"])==27
    expectations(data["programs"])
    for key,text in programs().items():
        case=data["programs"][key];p=packed(w,key,text)
        b=w/(key+".obc");ok(TOOL,"build",p,b)
        assert digest(p)==case["package"] and digest(b)==case["image"]
        assert ok(TOOL,"audit-tasks",b,"--events")==(OUT/f"captures/{key}.jsonl").read_bytes()
        for path in (p,p.with_suffix(".omni"),b):
            assert sha256(ok(FRESH,"audit-tasks",path,"--events")).hexdigest()==case["captures"][path.suffix]
        assert json.loads(ok(TOOL,"audit-tasks",b))==case["summary"]
    assert len(sites["static"])==13 and len(sites["mutants"])==7
    assert sites["linked"]["참"]["observed"]!=sites["linked"]["거짓"]["observed"]
    for k in ("참","거짓"):
        record=sites["linked"][k]
        assert digest(OUT/f"captures/linked-{k}.jsonl")==record["capture"]
        assert record["static"]["statements"]==2
    assert digest(OUT/"captures/files.jsonl")==sites["files"]["capture"]
    assert len(views["rejected"])==24 and invalid()==views["rejected"]
    assert views["views"]==test_views()
    d=w/"views";d.mkdir();assert views["linked"]==test_link(d)
    e=w/"contexts";e.mkdir();assert views["contexts"]==context_checks(e)
    print("PASS receipts, three formats, linked sites, damaged and stale snapshots",flush=True)

def experiment(w):
    cost=read("cost")
    assert cost["prior"]==digest(PRIOR) and len(cost["builds"])==5 and cost["modelCalls"]==0
    count=Counts()
    for n in SIZES:
        tag="batch"+str(n);case=cost["cases"][str(n)]
        p=packed(w,tag,source(n));image=w/(tag+".obc");ok(TOOL,"build",p,image)
        assert digest(p)==case["package"] and digest(image)==case["image"]
        raw=OUT/f"captures/{tag}.jsonl"
        with raw.open("rb") as f:log=TaskAudit(f,artifact_sha256=digest(image),expected_digest=case["capture"])
        assert case["summary"]=={**log.header,**log.end}
        assert [r["reply"] for r in case["queries"]]==query(log,n)
        assert case["queryTokens"]==count(wire(case["queries"]))
        assert case["issueTokens"]==count(wire(query(log,n)[0]))
        for k,cmd in (("summary",[TOOL,"audit-tasks",image]),("events",[TOOL,"audit-tasks",image,"--events"]),
                      ("tasks",[EXE,"trace-tasks",image]),("waits",[EXE,"trace-waits",image]),("run",[TOOL,"run",image])):
            result=ok(*cmd);info=case["native"][k]
            assert len(result)==info["bytes"] and count(result.decode().strip())==info["tokens"]
            if k=="events":assert result==raw.read_bytes()
        for info in case["native"].values():
            assert len(info["samples"])==6
            for key in ("ms","peakWorkingSet"):assert round(median(s[key] for s in info["samples"]),3)==info[key]
        for k,v in case["offlineMs"].items():assert len(v)==20 and median(v)==case["medians"][k]
    assert compare(count)==read("controls")
    print("PASS source comparisons, Python and Omnis edits and three tokenizers",flush=True)
    from trial_task_audit import answer
    assert answer('{"move":"0"}')=="0"
    for text in ('[["move","1"]]','{"move":"0","move":"1"}','{"move":true}','{"move":0}','null','{"move":"1","extra":0}'):
        assert answer(text) is None
    trials=review(count)
    assert len(trials["measurements"])==180 and trials==read("trials")
    assert all(v["tasks"]==60 for v in trials["combined"].values())
    print("PASS model replies, retries and recomputed costs",flush=True)
    return trials

def main():
    tools=current()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        regressions(w,tools);check_audit(w);trials=experiment(w);pdf=bundle(w)
    guide=ROOT/"docs/implementation/BUILD-AUDIT.md"
    files=[*gallery(),RULES,guide,pdf,ROOT/"build.ps1",ROOT/"src/bootstrap/expr/식표기.omni",
           *(ROOT/"src/seed"/n for n in ("main.c","core_execute.inc","tasks.inc","task_audit.inc","effect_sites.inc","effects.inc")),
           *(ROOT/"src/bootstrap/bind"/n for n in ("local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_audit.py","test_effect_sites.py","test_task_audit_clients.py",
                  "review_task_audit.py","review_task_controls.py","trial_task_audit.py","review_task_trials.py",
                  "package_build_audit.py","run_build_audit.ps1","verify_build_audit.py","test_wait_sites.py",
                  "test_build_stages.py","test_field_routes.py","test_build_record_results.py","test_standalone_build.py",
                  "review_build_paths.py","review_field_model.py","review_use_controls.py","review_representation.py",
                  "test_tasks.py","test_task_scopes.py","test_task_fuel.py","test_effects.py","test_modules.py",
                  "test_channels.py","test_channel_records.py","test_cleanups.py","review_build_types.py","review_fold_file.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("task_audit.py","task_sites.py","wait_view.py","benchmark.py","compare.py",
                                                      "model_trials.py","referrer_trials.py")),
           *sorted((ROOT/"build").glob("omnis-audit-seed-*.json")),
           ROOT/"tmp/pdfs/review_build_audit.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    refs={p.relative_to(OUT).as_posix():digest(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=tools,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
                programsMatched=69,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=41,
                stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=24,siteChecks=13,badCheckers=7,
                pythonGitEdits=6,omnisArgumentEdits=3,modelTasks=180,modelCalls=trials["calls"],pdfPages=2,
                receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    (OUT/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(refs),"receipts",len(result["files"]),"files",trials["calls"],"calls")
if __name__=="__main__":main()
