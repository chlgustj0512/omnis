"""Release evidence for 10-1-3-27 / 2-3-1-57 on a single compiler generation."""
from pathlib import Path
from zipfile import ZipFile
import tempfile,json
from hashlib import sha256
from pypdf import PdfReader
from test_build_duty import (ROOT,OUT,EXE,FRESH,STRESS,STAGE,FILES,TOOL,PRIOR,RULES,tools as current,ok,execute,digest,
                             expectations,cases,packed,get,compact,previous,parsed,read)
from package_build_duty import gallery,run_demo,NAME
from test_duty_clients import invalid,clients,bound
from review_duty_cost import commands,SIZES,source,Counts
from review_task_duty import review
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
    prior=json.loads((ROOT/"output/build-audit-0.23/regression/corpus.json").read_bytes())
    assert set(corpus["byteIdentical"])==set(prior["byteIdentical"])|{"examples/tasks/표확인.omni","examples/tasks/표전달.omni"}
    assert len(corpus["byteIdentical"])==71 and len(corpus["comparedRejections"])==7
    for i,(file,item) in enumerate(corpus["byteIdentical"].items()):
        dest=w/f"fresh{i}.obc";ok(FRESH,"build",ROOT/file,dest)
        assert digest(dest)==item["sha256"],file
    for src,code in corpus["comparedRejections"].items():
        dest=w/"refused.obc"
        a,b=[execute(t,"build",ROOT/src,dest) for t in (EXE,FRESH)]
        assert a.returncode==b.returncode==code and a.stderr==b.stderr and not dest.exists()
    for name,key,total in (("annotations","expressions",3765),("types","statements",8372),
                          ("fields","fields",8723),("words","tokens",66252)):
        assert read(name+"/"+name)["total"][key]==total
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10442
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
    pdf=ROOT/"output/pdf/OMNIS_작업표와취소사유_0.23-dev.pdf"
    reader=PdfReader(pdf)
    assert len(reader.pages)==2
    for i,page in enumerate(reader.pages):
        assert len(page["/Annots"])==1
        assert ("저장 공간 부족" if not i else "보류") in page.extract_text()
    return pdf


def current_suite(w):
    base=read("audit/audit");data=read("duty");v=read("clients")
    assert data["seed"]==digest(EXE) and data["prior"]==digest(PRIOR)
    assert data["fresh"]==base["fresh"]==digest(FRESH) and data["stress"]==base["stress"]==digest(STRESS)
    assert len(base["programs"])==27 and len(read("audit/views")["rejected"])==24
    assert len(read("audit/sites")["mutants"])==7 and len(base["matrix"]["rows"])==41
    assert len(data["matrix"]["rows"])==30 and len(v["profile"]["mutations"])==6
    assert len(read("records/records")["programs"])==48 and len(read("stages/stages")["programs"])==16
    assert len(read("stages/field")["graphs"])==22 and len(read("stages/stages")["matrix"]["value"])==108
    assert read("legacy-waits/verification")["executable"]==digest(FRESH)
    for name,n in (("cleanups",22),("fuel",2),("scopes",24),("tasks",17),("modules",0)):
        item=json.loads((ROOT/f"build/omnis-duty-seed-{name}.json").read_bytes())
        assert item["passed"] and item["executable_sha256"]==digest(FRESH) and len(item.get("cases",{}))==n
    assert len(data["programs"])==len(cases())==40
    expectations(data["programs"])
    old=previous(w)
    for key,text in cases().items():
        info=data["programs"][key];p=packed(w,key,text);b=w/(key+".obc")
        ok(TOOL,"build",p,b)
        assert digest(p)==info["package"] and digest(b)==info["image"]
        raw=ok(TOOL,"audit-tasks",b,"--events","--responsibility")
        assert raw==ok(STRESS,"audit-tasks",b,"--events","--responsibility")
        assert sha256(raw).hexdigest()==info["capture"]
        for path in (p,p.with_suffix(".omni")):
            stream=ok(FRESH,"audit-tasks",path,"--responsibility","--events")
            assert sha256(stream).hexdigest()==info["otherFormats"][path.suffix]
        original=ok(old,"audit-tasks",b,"--events")
        assert sha256(original).hexdigest()==info["legacy"] and original==ok(TOOL,"audit-tasks",b,"--events")
        if key in base["programs"]:
            assert (OUT/f"audit/captures/{key}.jsonl").read_bytes()==original
        a=get(key,data["programs"])
        assert info["summary"]==a.end and info["review"]==a.review()
        cmd=execute(TOOL,"audit-tasks",b,"--require-read")
        assert cmd.returncode==info["status"]==(3 if a.end["unreadFailures"] else 0)
        assert json.loads(cmd.stdout)==dict(compact(a),requireRead=True)
    assert v["negative"]==invalid() and len(v["negative"])==25
    assert v["link"]==clients(w,verify=True) and v["bound"]==bound(w)
    print("PASS v1/v2, three formats, GC stress, handoffs, guards and per-cause accounting",flush=True)
    return old

def costs(w,old):
    count=Counts();data=read("cost")
    assert data["prior"]==digest(PRIOR)
    for n in SIZES:
        p=packed(w,"batch"+str(n),source(n));b=w/f"batch{n}.obc"
        ok(TOOL,"build",p,b);case=data["cases"][str(n)]
        assert digest(b)==case["image"] and digest(p)==case["package"]
        for k,cmd in commands(old,b).items():
            out=ok(*cmd);info=case["measurements"][k]
            assert len(info["samples"])==16 and len(out)==info["bytes"] and count(out.decode().strip())==info["tokens"]
            for field in ("ms","peakWorkingSet"):assert round(median(v[field] for v in info["samples"]),3)==info[field]
            if k=="detail":
                assert out==(OUT/f"captures/batch{n}.jsonl").read_bytes()
                assert parsed(out,b,case["capture"]).review()==case["review"]
    trial=review(count)
    assert trial==read("trials") and len(trial["measurements"])==108
    assert [trial["combined"][k]["tasks"] for k in ("repeat","new","hold")]==[60,24,24]
    assert trial["calls"]==sum(r["calls"] for r in trial["measurements"])
    print("PASS release and previous binary, raw timings and recorded model decisions",flush=True)
    return trial
def main():
    tools=current()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        regressions(w,tools);old=current_suite(w);trial=costs(w,old);pdf=bundle(w)
    files=[*gallery(),RULES,pdf,ROOT/"build.ps1",ROOT/"docs/implementation/BUILD-DUTY.md",
           *(ROOT/"src/seed"/n for n in ("main.c","core_execute.inc","tasks.inc","task_audit.inc","task_responsibility.inc","effect_sites.inc","effects.inc")),
           *(ROOT/"src/bootstrap/bind"/n for n in ("작업검사.omni","local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_duty.py","test_duty_clients.py","trial_task_duty.py","review_task_duty.py","review_duty_cost.py",
             "verify_build_duty.py","run_build_duty.ps1","package_build_duty.py","test_build_audit.py","test_effect_sites.py",
             "test_task_audit_clients.py","trial_task_audit.py","review_task_audit.py","test_wait_sites.py","test_build_stages.py","test_field_routes.py",
             "test_build_record_results.py","test_standalone_build.py","review_build_paths.py","review_field_model.py","test_tasks.py",
             "test_task_scopes.py","test_task_fuel.py","test_effects.py","test_modules.py","test_channels.py","test_channel_records.py",
             "test_cleanups.py","review_build_types.py","review_fold_file.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("task_audit.py","task_sites.py","wait_view.py","benchmark.py","compare.py",
                                                      "model_trials.py","referrer_trials.py")),
           *sorted((ROOT/"build").glob("omnis-duty-seed-*.json")),
           ROOT/"tmp/pdfs/review_build_duty.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    prior=ROOT/"output/build-audit-0.23"
    for key,expected in json.loads((prior/"verification.json").read_bytes())["receipts"].items():
        assert digest(prior/key)==expected,key
    files.append(prior/"verification.json")
    refs={p.relative_to(OUT).as_posix():digest(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=tools,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
                programsMatched=71,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=30,
                stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=25,dutyPrograms=40,badCheckers=6,
                modelTasks=len(trial["measurements"]),modelCalls=trial["calls"],pdfPages=2,
                receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    (OUT/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(refs),"receipts",len(result["files"]),"files",trial["calls"],"calls")
if __name__=="__main__":main()
