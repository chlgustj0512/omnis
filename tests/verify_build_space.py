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
from test_build_space import FIRST, OUT, ROOT, FILES, STAGE, EXAMPLE, EXE, FRESH, PRIOR, ok, digest, execute
from package_build_space import DEMO, NAME
from review_build_space import Counts, wire, summarize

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
    data=read("space")
    assert data["toolSha256"]==tools and data["demo"]["source"]["sha256"]==digest(EXAMPLE)
    assert data["prior"]==cost["prior"]==digest(PRIOR)
    assert data["seed"]==digest(EXE) and data["fresh"]==digest(FRESH)
    assert impact["source"]==digest(ROOT/"tests/입장권.omni")
    assert impact["seed"]==digest(EXE) and impact["freshSeed"]==digest(ROOT/"build/omnis-impact-seed.exe")
    assert archive["archive"]==NAME and archive["sha256"]==digest(OUT/NAME)
    assert archive["activeProcessLimit"]==1 and archive["path"]==""
    assert archive["files"][DEMO.name]==digest(DEMO) and len(archive["preview"]["images"])==3
    assert all(archive["files"][k]==v for k,v in tools.items())
    for key in ("generator.omni","contracts.omni"):
        assert ann["documents"][key]["sha256"]==archive["files"][key]==digest(STAGE/key)
    assert len(ann["documents"])==89 and ann["total"]["expressions"]==3515 and len(ann["negative"])==15
    assert len(ann["routes"])==10 and len(ann["faults"]["mutants"])==5
    assert types["total"]["statements"]==7770 and fields["total"]["fields"]==8173
    assert words["total"]["tokens"]==63405
    assert sum(x["nodes"] for x in layout["locations"].values())==9840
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
        path=OUT/(k+".ons")
        assert digest(path)==row["sha256"] and row["value"]==value
        assert json.loads(path.read_bytes())["revision"]==row["revision"]
    proof=data["demo"]["proof"]
    assert proof=={"verified":True,"count":2,"baseWordReads":17,"candidateWordReads":1,
                   "candidateWordReuses":16,"revision":data["demo"]["연습변경"]["revision"]}
    publication=read("publication")
    assert publication["toolSha256"]==tools and len(publication["scope"]["rejected"])==3
    assert publication["races"]["same"]["acknowledged"]==4 and publication["races"]["different"]["conflicts"]==3
    assert cost["firstSha256"]=={n:digest(FIRST/n) for n in FILES}
    assert cost["modelCalls"]==cost["retries"]==0
    for src,info in cost["compilers"].items():
        assert len(info["orders"])==len({tuple(o) for o in info["orders"]})==6
        for mode,runs in info["samples"].items():
            assert len(runs)==6 and set(info["medians"])=={"initial","prior","current"}
            assert info["counters"][mode]["bytes"]==info["bytes"]
            for field in ("ms","peakWorkingSet"):
                assert info["medians"][mode][field]==round(median(x[field] for x in runs),3)
    largest=cost["compilers"]["scopes1364.omni"]["counters"]
    assert largest["initial"]["rootCandidates"]==930930 and largest["current"]["rootCandidates"]<1364
    assert set(cost["sizes"])=={"3","24","97"}
    for n,case in cost["sizes"].items():
        groups=case["runs"]
        assert summarize(groups)==case["summary"]
        assert all(len(items)==4 for items in case["single"].values())
        assert len({wire(r["files"]) for rows in groups.values() for r in rows})==1
        for k,items in groups.items():
            assert len(items)==3
            events=items[0]["events"]
            end=5 if k=="prior" else 3
            assert events[-1]["verified"] and len(events)==end+8
            assert events[0]==groups["prior"][0]["events"][0] and events[end:]==groups["prior"][0]["events"][5:]
            for r in items:
                assert r["tokens"]==count(wire(events)) and r["editTokens"]==count(wire(events[1:end]))
                assert r["peak"]==max(x["peakWorkingSet"] for x in r["calls"])
                assert len(r["calls"])==len(events)-2
    pdf=ROOT/"output/pdf/OMNIS_세경기와동시수정_0.23-dev.pdf"
    doc=PdfReader(pdf)
    assert len(doc.pages)==len(doc.outline)==2 and all(len(x.get("/Annots",[]))==1 for x in doc.pages)
    first,second=(p.extract_text() for p in doc.pages)
    assert "�" not in first+second and "./세경기체험.ps1" in first
    assert all(k in second for k in ("930,930","1,364","97개","o200k_base","128곳"))
    guide=ROOT/"docs/implementation/BUILD-SPACE.md"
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
                generated,=work.glob("경기결과-*")
                assert {p.name:digest(p) for p in generated.glob("*.obc")}==archive["preview"]["images"]
            else:
                assert json.loads(result)==proof,result
        assert digest(work/"세경기.ons")==digest(OUT/"세경기.ons")
        for i,(key,record) in enumerate(corpus["byteIdentical"].items()):
            image=work/(str(i)+".obc")
            ok(FRESH,"build",ROOT/key,image)
            assert digest(image)==record["sha256"]
        for key,code in corpus["comparedRejections"].items():
            dest=work/"invalid.obc"
            before,after=(execute(t,"build",ROOT/key,dest) for t in (EXE,FRESH))
            assert before.returncode==after.returncode==code and before.stderr==after.stderr and not dest.exists()
    files=[EXAMPLE,DEMO,guide,pdf,ROOT/"src/seed/structure_tools.inc",ROOT/"src/seed/main.c",ROOT/"src/seed/records.inc",
           *(ROOT/"src/bootstrap/bind"/n for n in ("공간연결.omni","호출계약.omni","local_vm.h","source_vm.inc","roots_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("verify_read.inc","root_names.inc","statement_words.inc","source_rows.inc",
                                                  "prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_space.py","review_build_space.py","test_space_publication.py",
                                     "package_build_space.py","verify_build_space.py")),
           ROOT/"tmp/pdfs/review_build_space.py",FIRST/"root_names.inc"]
    for ext in ("*.json","*.jsonl","*.ons"):
        for file in OUT.rglob(ext):
            if file.name!="verification.json": refs[file.relative_to(OUT).as_posix()]=digest(file)
    final={"toolSha256":tools,"priorZip":digest(PRIOR),"zipSha256":digest(OUT/NAME),"newSeed":digest(FRESH),
           "programsMatched":69,"rejectionsMatched":7,"rv64Programs":5,"hardwareInputs":2048,"impact":stats,
           "moduleDiagnostics":9,"moduleMutants":5,"lookupCases":12,"batchErrors":36,"lateScopeRejections":3,
           "batchPackages":10,"edits":128,"writers":8,"compilerRuns":108,"pairedTasks":27,"modelCalls":0,
           "pdfPages":2,"guideExamples":2,"receipts":refs,
           "files":{x.relative_to(ROOT).as_posix():digest(x) for x in files}}
    (OUT/"verification.json").write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS archive, example replay, 9 suites, 69 programs, 128 changes, 108 builds, 27 tasks, PDF")

if __name__=="__main__": verify()
