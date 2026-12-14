"""Audit the actual shipped files, proof tables and exact commands in the Korean guide."""
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
from zipfile import ZipFile

from pypdf import PdfReader
from test_build_paths import OUT, ROOT, FILES, STAGE, EXAMPLE, EXE, FRESH, PRIOR, ok, digest, examples
from test_standalone_build import execute
from test_build_fills import PRIOR as OLDER, FRESH as SHIPPING_SEED, EXAMPLE as SHIPPING
from package_build_paths import DEMO, NAME
import test_round_paths, test_write_scope, trial_path_choices, trial_path_scope
from review_build_paths import Counts, wire, summarize, MODES, SIZES, health, fixture, one, previous
from review_write_scale import audit as scale_check

def verify():
    refs={}
    def read(key):
        path=OUT/(key+".json")
        refs[path.relative_to(OUT).as_posix()]=digest(path)
        return json.loads(path.read_bytes())
    tools={n:digest(STAGE/n) for n in FILES}
    archive,impact,cost,client=[read(k) for k in ("archive","impact/impact","cost","client")]
    suites={k:read("regression/"+k) for k in ("self","corpus","errors","reviews","examples","native","links","hardware","time")}
    ann,types,fields,words,layout=[read(k) for k in ("annotations/annotations","types/types","fields/fields","words/words","layout/locations")]
    ref=read("referrers/focused")
    assert all(r["toolSha256"]==tools for r in [archive,impact,cost,client,ann,types,fields,words,layout,*suites.values()])
    assert ref["toolSha256"]==tools[FILES[0]] and ref["nativeAndReferenceGraphAgree"] and ref["staleReadAndWriteRejected"]
    assert len(client["errors"])==8
    members=read("members/members")
    fills=read("fills/fills")
    assert members["toolSha256"]==tools
    data=read("space/space")
    assert data["toolSha256"]==tools
    assert fills["toolSha256"]==tools and fills["demo"]["source"]["sha256"]==digest(SHIPPING)
    assert fills["prior"]==digest(OLDER) and cost["prior"]==digest(PRIOR)
    assert fills["seed"]==digest(EXE) and fills["fresh"]==digest(SHIPPING_SEED)
    assert impact["source"]==digest(ROOT/"tests/입장권.omni")
    assert impact["seed"]==digest(EXE) and impact["freshSeed"]==digest(ROOT/"build/omnis-impact-seed.exe")
    assert archive["archive"]==NAME and archive["sha256"]==digest(OUT/NAME)
    assert archive["activeProcessLimit"]==1 and archive["path"]==""
    assert archive["files"][DEMO.name]==digest(DEMO) and len(archive["preview"]["images"])==4
    assert all(archive["files"][k]==v for k,v in tools.items())
    for key in ("generator.omni","contracts.omni"):
        assert ann["documents"][key]["sha256"]==archive["files"][key]==digest(STAGE/key)
    assert len(ann["documents"])==89 and ann["total"]["expressions"]==3574 and len(ann["negative"])==15
    assert len(ann["routes"])==10 and len(ann["faults"]["mutants"])==5
    assert types["total"]["statements"]==7905 and fields["total"]["fields"]==8328
    assert words["total"]["tokens"]==64049
    assert sum(x["nodes"] for x in layout["locations"].values())==9975
    assert len(layout["errors"])==20 and len(layout["mutations"])==6
    assert suites["self"]["generations"]==[[tools["generator.obc"],tools["contracts.obc"]]]*2
    assert suites["self"]["childLaunchControlRejected"] and suites["self"]["activeProcessLimit"]==1
    assert suites["errors"]["rejectedGenerators"]=={"reject":"E_PLAN_CHECK","effect":"E_FOLD_EFFECT"}
    assert suites["reviews"]["matchingBase"]=="renamed" and suites["reviews"]["wrongBase"]=="stale"
    assert len(suites["examples"]["programs"])==13 and sum(len(v["cases"]) for v in suites["examples"]["programs"].values())==27
    assert len(suites["native"]["programs"])==5 and suites["links"]["league"]["value"]=="12"
    hw=suites["hardware"]
    assert hw["seedVerilogEqual"] and (hw["inputs"],hw["valid"],hw["rangeFailures"])==(2048,1280,768)
    assert suites["time"]["prepared"] and len(suites["time"]["inputs"])==2
    stats={k:sum(r[k] for r in impact["corpus"].values()) for k in ("statements","edges","explanations","valueReads","rootChecks")}
    assert stats==dict(statements=155,edges=110,explanations=134,valueReads=42,rootChecks=290)
    assert len(impact["corpus"])==9 and impact["kernels"]=={"cases":40,"visited":602,"invalid":4}
    assert len(impact["faults"]["mutants"])==7 and impact["faults"]["previousRejectedForImpact"]
    demo=impact["demo"]
    assert len(demo["rejections"])==17 and demo["unrelated"]["steps"]==[]
    assert [x["via"] for x in demo["why"]["steps"]]==["start","parent","reference","parent","reference","parent"]
    assert [demo["runs"][key]["later"] for key in ("입장권","한장할인","한장고정","정가변경")]==[10000,7000,8000,8000]
    outputs={key+".ons":digest(OUT/"impact"/(key+".ons")) for key in demo["runs"]}
    assert all(outputs[k+".ons"]==v["sha256"] for k,v in demo["runs"].items())
    assert len(set(outputs.values()))==4
    count=Counts()
    history=read("names/names")
    assert history["toolSha256"]==tools and len(history["diagnostics"])==10 and len(history["mutants"])==5
    assert len(history["invalid"])==18 and history["scopes"]["bound"]["stats"]["nameCandidates"]==1020
    contexts=read("names/contexts")
    assert contexts["toolSha256"]==tools and len(contexts["cases"])==6
    for pair in contexts["cases"].values():
        a,b=pair["ref"],pair["int"]
        assert a[0]["value"]==b[0]["value"]==b[1]["value"]!=a[1]["value"]
    assert len(data["spaces"]["errors"])==9 and len(data["kernel"])==12 and len(data["mutants"])==5
    assert data["spaces"]["valid"]["collision"]["stats"]["rootOverlaps"]>=2
    assert len(data["rejected"])==36 and len(data["transactions"])==10
    assert sum(t["changes"] for t in data["transactions"])==128
    assert all(t["proof"]["count"]==t["changes"] and t["proof"]["verified"] for t in data["transactions"])
    assert len(suites["links"]["errors"])==5
    assert suites["links"]["twoPackages"]["sha256"]==suites["links"]["reverseOrder"]["sha256"]
    for k,value in (("세경기",[100,100,105]),("연습변경",[70,70,105]),("연습조정",[70,50,105])):
        row=data["demo"][k]
        path=OUT/"space"/(k+".ons")
        assert digest(path)==row["sha256"] and row["value"]==value
        assert json.loads(path.read_bytes())["revision"]==row["revision"]
    proof=data["demo"]["proof"]
    assert proof=={"verified":True,"count":2,"baseWordReads":17,"candidateWordReads":1,
                   "candidateWordReuses":16,"revision":data["demo"]["연습변경"]["revision"]}
    publication=read("space/publication")
    assert publication["toolSha256"]==tools and len(publication["scope"]["rejected"])==3
    assert publication["races"]["same"]["acknowledged"]==4 and publication["races"]["different"]["conflicts"]==3
    checks=members["demo"]
    assert checks["combinedQueries"]==len(checks["queries"])==12 and checks["invalidQueries"]==14
    assert len(members["kernel"])==10 and len(members["mutants"])==4
    assert len(members["labels"]["errors"])==12 and len(members["contexts"])==4
    assert [x["stats"]["memberPins"] for x in members["labels"]["valid"]]==[0,4]
    for key,row in checks["queries"].items():
        if key in ("final","add","second"):
            assert row["index"]=={"final":3,"add":2,"second":1}[key]
            assert row["status"]==("selected" if key=="second" else "unique")
        else: assert not {"old","index","statement","formal"}.intersection(row)
    for name,expected in (("결승점수",[100,100,105]),("결승변경",[100,100,97]),("설정변경",[80,80,97])):
        path=OUT/"members"/(name+".ons")
        assert digest(path)==checks[name]["sha256"] and checks[name]["value"]==expected
        assert ok(EXE,"run",path).decode().strip()==json.dumps(expected)
        assert checks[name]["revision"]==json.loads(path.read_bytes())["revision"]
    assert len(fills["contracts"])==76 and len(fills["diagnostics"])==15
    assert len(fills["mutants"])==10 and len(fills["refusals"])==59 and len(fills["contexts"])==5
    assert [x["status"] for x in fills["destinations"].values()]==["ambiguous","unique","missing"]
    assert fills["writers"]["same"]["accepted"]==4 and fills["writers"]["different"]["rejected"]==3
    assert len(fills["demo"]["queries"])==4 and archive["rejected"]==3
    checks=fills["demo"]
    for name,values in (("배송표",[1500,3500,2000,6500]),("무료배송",[1500,5500,2000,5500]),("기본변경",[2500,5500,3000,5500])):
        path=OUT/"fills"/(name+".ons")
        assert digest(path)==checks[name]["sha256"] and checks[name]["value"]==values
        assert ok(EXE,"run",path).decode().strip()==json.dumps(values)
        assert checks[name]["revision"]==json.loads(path.read_bytes())["revision"]
        assert [checks[name]["stats"][k] for k in ("arityChecks","fillChecks","fillPlans","fillReuses","requiredVisits")]==[5,12,2,1,4]
    assert checks["proof"]==dict(verified=True,count=2,revision=checks["무료배송"]["revision"],
                                 baseWordReads=27,candidateWordReads=2,candidateWordReuses=25)
    states=read("fills/states")
    assert states["toolSha256"]==tools and len(states["cases"])==15
    assert sum(c["comparisons"] for c in states["cases"])==408
    assert states["states"]["visible"]=='[없음, 있음(미확인("조사중")), 있음(미확인("조사중")), 있음(확인(0)), 없음]'
    assert list(states["states"]["required"].values())==["E_ARGUMENT"]*3
    assert states["states"]["optionalInput"]=={"omitted":"E_ARGUMENT","supplied":"없음"}
    assert cost["modelCalls"]==0 and len(cost["builds"])==4
    for src,info in cost["builds"].items():
        if src in ("generator.omni","contracts.omni"): assert info["sourceSha256"]==digest(STAGE/src)
        if src==EXAMPLE.name: assert info["sourceSha256"]==digest(EXAMPLE)
        for mode,runs in info["samples"].items():
            assert len(runs)==4 and len(info["orders"])==4 and len(info["samples"])==2
            for field in ("ms","peakWorkingSet"):
                assert info["medians"][mode][field]==round(median(x[field] for x in runs),3)
    paths=read("paths")
    assert paths["toolSha256"]==tools and paths["fresh"]==digest(FRESH) and paths["seed"]==digest(EXE)
    assert paths["prior"]==digest(PRIOR) and len(paths["refusals"])==43
    assert paths["kernels"]["matrices"]==[682,128,72]
    assert len(paths["mutants"]["faults"])==13 and not paths["mutants"]["legacyOverride"]["pathCalls"]
    programs=paths["programs"]
    assert len(programs)==75 and len([v for v in programs.values() if "code" in v])==42
    for tag,(source,want) in examples().items():
        row=programs[tag]
        assert row["sha256"]==sha256(source.encode()).hexdigest()
        if isinstance(want,str): assert row["code"]==want and want in row["error"]
        else: assert row["value"]==want
    checks=paths["demo"]
    assert checks["source"]["sha256"]==digest(EXAMPLE)
    for key in ("게임체력","피격조정","출발과피격","회복조정"):
        path=OUT/(key+".ons")
        assert digest(path)==checks[key]["sha256"]
        assert json.loads(ok(EXE,"run",path))==checks[key]["value"]
    rounds=read("rounds")
    assert rounds==test_round_paths.audit()
    assert rounds["cases"]["2"]["after"]["value"]==[[100,40,80,90],[100,60,80,90]]
    assert rounds["cases"]["3"]["after"]["value"][0]==[100,40,80,90,80]
    assert checks["회복조정"]["value"]==[[100,40,90,90],[100,60,90,90]]
    assert checks["피격조정"]["value"]==[[100,25,80,80],[100,60,80,80]]
    for row in [paths["kernels"],*cost["builds"].values(),*(p for p in programs.values() if "stats" in p)]:
        s=row["stats"]
        assert s["pathStatements"]+s["pathConditions"]+s["pathLoops"]==s["pathCalls"]+s["pathReuses"]
    assert set(cost["cases"])==set(map(str,SIZES))
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d); old=previous(w)
        for n in SIZES:
            case=cost["cases"][str(n)]
            src,tag=fixture(w,n)
            assert digest(src)==case["sha256"]
            for index in range(4):
                record=case[str(index)]
                assert len({tuple(r["images"]) for r in record.values()})==1
                for mode in MODES:
                    replay=one(w/(tag+mode+str(index)),src,tag,mode,old,index,count)
                    for k in ("tokens","events","choice","images"): assert replay[k]==record[mode][k]
            assert summarize(case["samples"])==case["summary"]
            for mode,series in case["samples"].items():
                assert len(series)==6
                for sample in series:
                    assert sample["images"]==case["1"][mode]["images"]
                    assert sample["tokens"]==count(wire(case["1"][mode]["events"]))
                    assert sample["peak"]==max(x["peakWorkingSet"] for x in sample["calls"])
                    assert sample["ms"]==round(sum(x["ms"] for x in sample["calls"]),3)
    print("PASS control contracts, two programs, 36 edit paths and 54 process samples",flush=True)
    scale=read("scale")
    assert scale==scale_check()
    client_scope=read("client-scope")
    assert client_scope==test_write_scope.audit()
    assert client_scope["beforeQueryHolds"]==4 and client_scope["reviewRefusals"]==48
    trial_path_choices.main(True)
    trial_path_scope.main(True)
    models=read("models")
    scope=read("scope")
    assert scope["toolSha256"]==models["toolSha256"]==tools
    assert models["retries"]==0 and scope["scopeModelCalls"]==36
    for model in trial_path_choices.MODELS:
        folder=OUT/"models"/model.replace(":","-")
        for name,n in (("trials",36),("scope",18)):
            rows=list(map(json.loads,(folder/(name+".jsonl")).read_bytes().splitlines()))
            assert len(rows)==len({tuple(r["key"]) for r in rows})==n
    assert [(r["edit"]["correct"],r["missedHolds"]) for r in models["combined"].values()]==[(16,12),(22,12)]
    assert scope["combined"]["scopeCorrect"]==17 and scope["combined"]["wronglyPassed"]==4
    pdf=ROOT/"output/pdf/OMNIS_게임체력과실행경로_0.23-dev.pdf"
    doc=PdfReader(pdf)
    assert len(doc.pages)==len(doc.outline)==2 and all(len(x.get("/Annots",[]))==1 for x in doc.pages)
    first,second=(p.extract_text() for p in doc.pages)
    assert "�" not in first+second and "./체력체험.ps1" in first
    assert all(key in second for key in ("2-3-1-50-2","1,454.81","1,256.91","16,419","801","o200k_base"))
    guide=ROOT/"docs/implementation/BUILD-PATHS.md"
    text=guide.read_text(encoding="utf8")
    for link in re.findall(r"\]\(([^)]+)\)",text):
        target=(guide.parent/link).resolve()
        assert target.exists() or target==OUT/"verification.json",target
    snippets=re.findall(r"\x60{3}powershell\n(.*?)\x60{3}",text,re.S)
    assert len(snippets)==2
    corpus=suites["corpus"]
    assert len(corpus["byteIdentical"])==69 and len(corpus["comparedRejections"])==7
    assert corpus["reference"]["sha256"]==digest(EXE)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        with ZipFile(OUT/NAME) as z:
            assert z.testzip() is None and len(z.namelist())==13
            assert {n:sha256(z.read(n)).hexdigest() for n in z.namelist()}==archive["files"]
            for n in archive["files"]: (work/n).write_bytes(z.read(n))
        for index,snippet in enumerate(snippets):
            proc=subprocess.run(["pwsh","-NoProfile","-Command","$ErrorActionPreference='Stop'\n"+snippet],
                           cwd=work,capture_output=True,timeout=90)
            assert not proc.returncode and not proc.stderr,(proc.stderr,proc.stdout[:700])
            result=proc.stdout.decode()
            if not index:
                assert result.splitlines()[:-1]==archive["preview"]["output"]
                generated,=work.glob("체력결과-*")
                assert {p.name:digest(p) for p in generated.glob("*.obc")}==archive["preview"]["images"]
            else:
                assert json.loads(result)==checks["피격조정"]["proof"],result
                assert digest(work/"검토후보.ons")==checks["피격조정"]["sha256"]
        assert digest(work/"게임체력.ons")==digest(OUT/"게임체력.ons")
        for i,(key,record) in enumerate(corpus["byteIdentical"].items()):
            image=work/(str(i)+".obc")
            ok(FRESH,"build",ROOT/key,image)
            assert digest(image)==record["sha256"]
        for key,code in corpus["comparedRejections"].items():
            dest=work/"invalid.obc"
            before,after=(execute(t,"build",ROOT/key,dest) for t in (EXE,FRESH))
            assert before.returncode==after.returncode==code and before.stderr==after.stderr and not dest.exists()
    files=[EXAMPLE,DEMO,guide,pdf,test_round_paths.SOURCE,
           ROOT/"experiments/ai_view/member_selection.py",ROOT/"experiments/ai_view/write_selection.py",
           ROOT/"src/seed/main.c",ROOT/"src/seed/control_paths.inc",ROOT/"src/seed/result_flow.inc",
           *(ROOT/"src/bootstrap/bind"/n for n in ("흐름검사.omni","인자검사.omni","local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("verify_read.inc","find_reads.inc","prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_paths.py","test_round_paths.py","test_write_scope.py","test_member_selection.py",
              "review_build_paths.py","review_write_scale.py","trial_path_choices.py","trial_path_scope.py",
              "package_build_paths.py","verify_build_paths.py","test_build_fills.py","test_standalone_build.py")),
           ROOT/"tmp/pdfs/review_build_paths.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    for file in sorted(OUT.rglob("*")):
        if file.is_file() and file.name not in ("verification.json",NAME):
            refs[file.relative_to(OUT).as_posix()]=digest(file)
    final={"toolSha256":tools,"priorZip":digest(PRIOR),"zipSha256":digest(OUT/NAME),"newSeed":digest(FRESH),
           "programsMatched":69,"rejectionsMatched":7,"rv64Programs":5,"hardwareInputs":2048,
           "pathCases":sum(paths["kernels"]["matrices"]),"programs":75,"executed":31,"compileOnly":2,"refused":42,
           "badCheckers":13,"invalidWriteRequests":43,"approvedScopeChecks":client_scope,
           "roundCounts":list(map(int,rounds["cases"])),"regressionSuites":len(suites),"fieldComparisons":408,
           "reviewedPaths":36,"pairedTaskRuns":54,"buildRuns":32,"modelSelections":72,"modelScopeQuestions":36,
           "pdfPages":2,"guideExamples":2,"receipts":refs,
           "files":{f.relative_to(ROOT).as_posix():digest(f) for f in files}}
    (OUT/"verification.json").write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS final archive, two examples, contracts, model replay, build comparisons and linked PDF")
if __name__=="__main__": verify()
