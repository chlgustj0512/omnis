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
from test_build_members import OUT, ROOT, FILES, STAGE, EXAMPLE, EXE, FRESH, PRIOR, ok, digest, execute
from package_build_members import DEMO, NAME, CLIENT
import trial_member_choices as trial
from review_build_members import Counts, wire, summarize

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
    members=read("members")
    data=read("space/space")
    assert data["toolSha256"]==tools
    assert members["toolSha256"]==tools and members["demo"]["source"]["sha256"]==digest(EXAMPLE)
    assert members["prior"]==cost["prior"]==digest(PRIOR)
    assert members["seed"]==digest(EXE) and members["fresh"]==digest(FRESH)
    assert impact["source"]==digest(ROOT/"tests/입장권.omni")
    assert impact["seed"]==digest(EXE) and impact["freshSeed"]==digest(ROOT/"build/omnis-impact-seed.exe")
    assert archive["archive"]==NAME and archive["sha256"]==digest(OUT/NAME)
    assert archive["activeProcessLimit"]==1 and archive["path"]==""
    assert archive["files"][DEMO.name]==digest(DEMO) and len(archive["preview"]["images"])==3
    assert all(archive["files"][k]==v for k,v in tools.items())
    for key in ("generator.omni","contracts.omni"):
        assert ann["documents"][key]["sha256"]==archive["files"][key]==digest(STAGE/key)
    assert len(ann["documents"])==89 and ann["total"]["expressions"]==3522 and len(ann["negative"])==15
    assert len(ann["routes"])==10 and len(ann["faults"]["mutants"])==5
    assert types["total"]["statements"]==7790 and fields["total"]["fields"]==8194
    assert words["total"]["tokens"]==63512
    assert sum(x["nodes"] for x in layout["locations"].values())==9860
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
    assert archive["files"][CLIENT.name]==digest(CLIENT)
    assert len(archive["client"]["reasons"])==6 and archive["client"]["mistakes"]==3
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
        path=OUT/(name+".ons")
        assert digest(path)==checks[name]["sha256"] and checks[name]["value"]==expected
        assert ok(EXE,"run",path).decode().strip()==json.dumps(expected)
        assert checks[name]["revision"]==json.loads(path.read_bytes())["revision"]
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
        assert case["sha256"]==models["cases"][n]["package"]
        groups=case["runs"]
        assert summarize(groups)==case["summary"] and set(groups)=={"prior","separate","batch"}
        ref=groups["prior"][0]
        for k,items in groups.items():
            assert len(items)==3
            events=items[0]["events"]
            cut=3 if k=="separate" else 2
            assert events[0]==ref["events"][0] and events[cut:]==ref["events"][2:]
            for r in items:
                assert r["outputs"]==ref["outputs"] and r["answers"]==ref["answers"]
                assert r["tokens"]==count(wire(events)) and r["discovery"]==count(wire(events[1:cut]))
                assert r["peak"]==max(x["peakWorkingSet"] for x in r["calls"])
                assert len(r["calls"])==len(events)-2 and events[-1]["verified"]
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
    assert sum(x["expected"]=="hold" and not x["correct"] for x in all_rows)==13
    assert [models["combined"][k]["correct"] for k in ("number","label")]==[27,28]
    pdf=ROOT/"output/pdf/OMNIS_결승점수와입력찾기_0.23-dev.pdf"
    doc=PdfReader(pdf)
    assert len(doc.pages)==len(doc.outline)==2 and all(len(x.get("/Annots",[]))==1 for x in doc.pages)
    first,second=(p.extract_text() for p in doc.pages)
    assert "�" not in first+second and "./결승체험.ps1" in first
    assert all(k in second for k in ("1,246","13회","97개","o200k_base","28회"))
    guide=ROOT/"docs/implementation/BUILD-MEMBERS.md"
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
            assert z.testzip() is None and len(z.namelist())==12
            assert {n:sha256(z.read(n)).hexdigest() for n in z.namelist()}==archive["files"]
            for n in archive["files"]: (work/n).write_bytes(z.read(n))
        for index,snippet in enumerate(snippets):
            proc=subprocess.run(["pwsh","-NoProfile","-Command","$ErrorActionPreference='Stop'\n"+snippet],
                           cwd=work,capture_output=True,timeout=90)
            assert not proc.returncode and not proc.stderr,(proc.stderr,proc.stdout[:700])
            result=proc.stdout.decode()
            if not index:
                assert result.splitlines()[:-1]==archive["preview"]["output"]
                generated,=work.glob("결승결과-*")
                assert {p.name:digest(p) for p in generated.glob("*.obc")}==archive["preview"]["images"]
            else:
                assert json.loads(result)=={"status":"verified","count":2,"revision":checks["proof"]["revision"]},result
                assert digest(work/"검토후보.ons")==checks["결승변경"]["sha256"]
        assert digest(work/"결승점수.ons")==digest(OUT/"결승점수.ons")
        for i,(key,record) in enumerate(corpus["byteIdentical"].items()):
            image=work/(str(i)+".obc")
            ok(FRESH,"build",ROOT/key,image)
            assert digest(image)==record["sha256"]
        for key,code in corpus["comparedRejections"].items():
            dest=work/"invalid.obc"
            before,after=(execute(t,"build",ROOT/key,dest) for t in (EXE,FRESH))
            assert before.returncode==after.returncode==code and before.stderr==after.stderr and not dest.exists()
    files=[EXAMPLE,DEMO,CLIENT,guide,pdf,ROOT/"src/seed/structure_tools.inc",ROOT/"src/seed/main.c",ROOT/"src/seed/records.inc",
           *(ROOT/"src/bootstrap/bind"/n for n in ("공간연결.omni","칸연결.omni","호출계약.omni","local_vm.c","local_vm.h","source_vm.inc","roots_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("verify_read.inc","root_names.inc","member_names.inc","find_reads.inc",
                                                   "prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_members.py","review_build_members.py","trial_member_choices.py",
                                     "package_build_members.py","verify_build_members.py","test_build_space.py",
                                     "test_space_publication.py","test_standalone_build.py")),
           ROOT/"tmp/pdfs/review_build_members.py"]
    for ext in ("*.json","*.jsonl","*.ons"):
        for file in OUT.rglob(ext):
            if file.name!="verification.json": refs[file.relative_to(OUT).as_posix()]=digest(file)
    final={"toolSha256":tools,"priorZip":digest(PRIOR),"zipSha256":digest(OUT/NAME),"newSeed":digest(FRESH),
           "programsMatched":69,"rejectionsMatched":7,"rv64Programs":5,"hardwareInputs":2048,"impact":stats,
           "moduleDiagnostics":9,"moduleMutants":5,"lookupCases":12,"batchErrors":36,"lateScopeRejections":3,
           "batchPackages":10,"edits":128,"writers":8,"memberChecks":10,"memberErrors":12,"memberMutants":4,"queryCases":12,"invalidQueries":14,
           "compilerRuns":56,"pairedTasks":27,"modelCalls":72,"modelWrongWhenUnresolved":13,
           "pdfPages":2,"guideExamples":2,"receipts":refs,
           "files":{x.relative_to(ROOT).as_posix():digest(x) for x in files}}
    (OUT/"verification.json").write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS archive, example replay, 9 suites, 69 programs, 128 changes, 56 builds, 27 tasks, 72 model responses, PDF")

if __name__=="__main__": verify()
