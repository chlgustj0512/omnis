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
from test_build_fills import OUT, ROOT, FILES, STAGE, EXAMPLE, EXE, FRESH, PRIOR, ok, digest, execute
from package_build_fills import DEMO, NAME
import trial_fill_choices as trial
import review_fill_routes
import test_member_selection
from review_build_fills import Counts, wire, summarize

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
    fills=read("fills")
    assert members["toolSha256"]==tools
    data=read("space/space")
    assert data["toolSha256"]==tools
    assert fills["toolSha256"]==tools and fills["demo"]["source"]["sha256"]==digest(EXAMPLE)
    assert fills["prior"]==cost["prior"]==digest(PRIOR)
    assert fills["seed"]==digest(EXE) and fills["fresh"]==digest(FRESH)
    assert impact["source"]==digest(ROOT/"tests/입장권.omni")
    assert impact["seed"]==digest(EXE) and impact["freshSeed"]==digest(ROOT/"build/omnis-impact-seed.exe")
    assert archive["archive"]==NAME and archive["sha256"]==digest(OUT/NAME)
    assert archive["activeProcessLimit"]==1 and archive["path"]==""
    assert archive["files"][DEMO.name]==digest(DEMO) and len(archive["preview"]["images"])==3
    assert all(archive["files"][k]==v for k,v in tools.items())
    for key in ("generator.omni","contracts.omni"):
        assert ann["documents"][key]["sha256"]==archive["files"][key]==digest(STAGE/key)
    assert len(ann["documents"])==89 and ann["total"]["expressions"]==3537 and len(ann["negative"])==15
    assert len(ann["routes"])==10 and len(ann["faults"]["mutants"])==5
    assert types["total"]["statements"]==7826 and fields["total"]["fields"]==8243
    assert words["total"]["tokens"]==63679
    assert sum(x["nodes"] for x in layout["locations"].values())==9896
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
        path=OUT/(name+".ons")
        assert digest(path)==checks[name]["sha256"] and checks[name]["value"]==values
        assert ok(EXE,"run",path).decode().strip()==json.dumps(values)
        assert checks[name]["revision"]==json.loads(path.read_bytes())["revision"]
        assert [checks[name]["stats"][k] for k in ("arityChecks","fillChecks","fillPlans","fillReuses","requiredVisits")]==[5,12,2,1,4]
    assert checks["proof"]==dict(verified=True,count=2,revision=checks["무료배송"]["revision"],
                                 baseWordReads=27,candidateWordReads=2,candidateWordReuses=25)
    states=read("states")
    assert states["toolSha256"]==tools and len(states["cases"])==15
    assert sum(c["comparisons"] for c in states["cases"])==408
    assert states["states"]["visible"]=='[없음, 있음(미확인("조사중")), 있음(미확인("조사중")), 있음(확인(0)), 없음]'
    assert list(states["states"]["required"].values())==["E_ARGUMENT"]*3
    assert states["states"]["optionalInput"]=={"omitted":"E_ARGUMENT","supplied":"없음"}
    assert cost["modelCalls"]==cost["retries"]==0 and len(cost["builds"])==7
    for src,info in cost["builds"].items():
        if src in ("generator.omni","contracts.omni"): assert info["sourceSha256"]==digest(STAGE/src)
        if src==EXAMPLE.name: assert info["sourceSha256"]==digest(EXAMPLE)
        for mode,runs in info["samples"].items():
            assert len(runs)==4 and len(info["orders"])==4 and len(info["samples"])==2
            for field in ("ms","peakWorkingSet"):
                assert info["medians"][mode][field]==round(median(x[field] for x in runs),3)
    assert [cost["builds"]["fields"+str(n)+".omni"]["stats"]["memberCandidates"] for n in (16,128,512)]==[97,97,194]
    models=read("models")
    assert models["toolSha256"]==tools and models["retries"]==0
    assert set(cost["sizes"])==set(models["cases"])=={"3","24","97"}
    for n,case in cost["sizes"].items():
        groups=case["runs"]
        assert summarize(groups)==case["summary"] and set(groups)=={"python","previous","separate","integrated"}
        baseline=groups["previous"][0]
        assert groups["separate"][0]["events"]==baseline["events"]
        assert len({tuple(row) for row in case["orders"]})==4
        for k,items in groups.items():
            assert len(items)==4
            events=items[0]["events"]
            cut=3 if k=="integrated" else 4
            assert events[0]==baseline["events"][0] and events[cut:]==baseline["events"][4:]
            for r in items:
                assert r["outputs"]==baseline["outputs"]
                assert r["tokens"]==count(wire(events)) and r["edit"]==count(wire(events[1:cut]))
                assert r["peak"]==max(x["peakWorkingSet"] for x in r["calls"])
                assert len(r["calls"])==len(events)-2 and events[-1]["verified"]
        for tag,answer in models["cases"][n]["outcomes"].items():
            if tag!="hold":
                assert answer["number"]["files"]==answer["label"]["files"]
                assert answer["number"]["value"]==answer["label"]["value"]
    for n in (16,128,512):
        stats_wide=cost["builds"][f"fields{n}.omni"]["stats"]
        assert [stats_wide[key] for key in ("fillPlans","fillReuses","requiredVisits")]==[1,95,96]
    # Replay the checked variants and actual transcripts. No model is
    # loaded or called during audit. Validate the recorded order and costs.
    trial.main(True)
    all_rows=[]
    for model in trial.MODELS:
        folder=OUT/"models"/model.replace(":","-")
        cfg=read("models/"+folder.name+"/config")
        assert cfg["model"]==model and len(cfg["modelDigest"])==64 and cfg["toolSha256"]==tools
        rows=[json.loads(line) for line in (folder/"trials.jsonl").read_bytes().splitlines()]
        assert len(rows)==len({tuple(r["key"]) for r in rows})==36
        all_rows.extend(rows)
    assert trial.summarize(all_rows)==models["combined"]
    routes=read("routes")
    assert routes==review_fill_routes.calculate()
    assert [(x["correctEdits"],x["unnecessaryHolds"],x["wrongTarget"],x["correctHolds"])
            for x in routes["summary"].values()]==[(14,2,8,12),(13,10,1,12)]
    selection=read("selection")
    assert selection==test_member_selection.audit()
    assert selection["sameDecision"]==72 and selection["plans"]==36 and selection["newModelCalls"]==0
    assert selection["guards"]==dict(invalidAnswers=13,invalidMenus=8,samePath=True,
                                     editedMenuIsolated=True,changedRevisionRejected=True)
    numbers=selection["summary"]["number"]
    assert [numbers[k]["o200k_base"] for k in ("before","after")]==[1757.36,1368.0]
    assert numbers["requests"]==24 and numbers["correctEdits"]==14
    width=read("width-recheck")
    wide=cost["builds"]["fields512.omni"]
    assert width["toolSha256"]==tools and width["prior"]==digest(PRIOR)
    assert width["image"]==wide["obcSha256"] and width["source"]==wide["sourceSha256"]
    assert len(width["samples"])==12
    for mode in ("previous","current"):
        assert width["ms"][mode]==median(x[mode]["ms"] for x in width["samples"])
    missed=sum(x["expected"]=="hold" and not x["correct"] for x in all_rows)
    assert len(all_rows)==72 and sum(x["expected"]=="hold" for x in all_rows)==24
    pdf=ROOT/"output/pdf/OMNIS_주문복사와필수입력_0.23-dev.pdf"
    doc=PdfReader(pdf)
    assert len(doc.pages)==len(doc.outline)==2 and all(len(x.get("/Annots",[]))==1 for x in doc.pages)
    first,second=(p.extract_text() for p in doc.pages)
    assert "�" not in first+second and "./배송체험.ps1" in first
    assert all(k in second for k in ("2-3-1-49-5","1,757.36","1,368"))
    assert all(k in second for k in (f'{cost["sizes"]["97"]["summary"]["integrated"]["tokens"]["o200k_base"]:,}',f"{missed}회","97개","o200k_base"))
    guide=ROOT/"docs/implementation/BUILD-FILLS.md"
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
            assert z.testzip() is None and len(z.namelist())==11
            assert {n:sha256(z.read(n)).hexdigest() for n in z.namelist()}==archive["files"]
            for n in archive["files"]: (work/n).write_bytes(z.read(n))
        for index,snippet in enumerate(snippets):
            proc=subprocess.run(["pwsh","-NoProfile","-Command","$ErrorActionPreference='Stop'\n"+snippet],
                           cwd=work,capture_output=True,timeout=90)
            assert not proc.returncode and not proc.stderr,(proc.stderr,proc.stdout[:700])
            result=proc.stdout.decode()
            if not index:
                assert result.splitlines()[:-1]==archive["preview"]["output"]
                generated,=work.glob("배송결과-*")
                assert {p.name:digest(p) for p in generated.glob("*.obc")}==archive["preview"]["images"]
            else:
                assert json.loads(result)==checks["proof"],result
                assert digest(work/"검토후보.ons")==checks["무료배송"]["sha256"]
        assert digest(work/"배송표.ons")==digest(OUT/"배송표.ons")
        for i,(key,record) in enumerate(corpus["byteIdentical"].items()):
            image=work/(str(i)+".obc")
            ok(FRESH,"build",ROOT/key,image)
            assert digest(image)==record["sha256"]
        for key,code in corpus["comparedRejections"].items():
            dest=work/"invalid.obc"
            before,after=(execute(t,"build",ROOT/key,dest) for t in (EXE,FRESH))
            assert before.returncode==after.returncode==code and before.stderr==after.stderr and not dest.exists()
    files=[EXAMPLE,DEMO,guide,pdf,ROOT/"experiments/ai_view/member_selection.py",ROOT/"tests/test_member_selection.py",
           ROOT/"src/seed/structure_tools.inc",ROOT/"src/seed/main.c",ROOT/"src/seed/records.inc",
           *(ROOT/"src/bootstrap/bind"/n for n in ("공간연결.omni","칸연결.omni","인자검사.omni","호출계약.omni","local_vm.c","local_vm.h","source_vm.inc","roots_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("verify_read.inc","root_names.inc","member_names.inc","fill_plans.inc","find_reads.inc",
                                                   "prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_members.py","review_build_members.py","trial_member_choices.py","test_build_fills.py",
                                     "review_build_fills.py","test_fill_states.py","trial_fill_choices.py",
                                     "review_fill_routes.py","recheck_fill_width.py",
                                     "package_build_fills.py","verify_build_fills.py","test_build_space.py",
                                     "test_space_publication.py","test_standalone_build.py")),
           ROOT/"tmp/pdfs/review_build_fills.py"]
    for ext in ("*.json","*.jsonl","*.ons"):
        for file in OUT.rglob(ext):
            if file.name!="verification.json": refs[file.relative_to(OUT).as_posix()]=digest(file)
    final={"toolSha256":tools,"priorZip":digest(PRIOR),"zipSha256":digest(OUT/NAME),"newSeed":digest(FRESH),
           "programsMatched":69,"rejectionsMatched":7,"rv64Programs":5,"hardwareInputs":2048,"impact":stats,
           "moduleDiagnostics":9,"moduleMutants":5,"lookupCases":12,"batchErrors":36,"lateScopeRejections":3,
           "batchPackages":10,"edits":128,"writers":8,"memberChecks":10,"memberErrors":12,"memberMutants":4,"queryCases":12,"invalidQueries":14,
           "compilerRuns":56,"widthRecheckRuns":24,"pairedTasks":48,"modelCalls":72,"modelWrongWhenUnresolved":missed,
           "decisionReplays":selection["sameDecision"],"selectionGuards":selection["guards"],
           "fillDiagnostics":15,"fillContractCases":76,"fillMutants":10,"refusals":59,"fieldComparisons":408,"memberWriters":8,
           "pdfPages":2,"guideExamples":2,"receipts":refs,
           "files":{x.relative_to(ROOT).as_posix():digest(x) for x in files}}
    (OUT/"verification.json").write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS archive, example replay, 9 suites, 69 programs, 128 changes, 56 builds, 48 tasks, 72 model responses, PDF")

if __name__=="__main__": verify()
