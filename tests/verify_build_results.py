"""Verify compiled tools, cross-version diagnostics, edited programs, real
model transcripts, and both commands shipped in the Korean field guide."""
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
from zipfile import ZipFile
from pypdf import PdfReader

from test_build_results import ROOT,OUT,FILES,STAGE,EXAMPLE,TOOL,EXE,FRESH,PRIOR,NAMES,ok,digest,examples,wire
from test_standalone_build import execute
from test_write_history import fixture,values
from review_build_results import MODES,SIZES,Counts
from package_build_results import DEMO,NAME
import test_history_client,trial_history_choices

def read(key):
    return json.loads((OUT/(key+".json")).read_bytes())

def regression(tools):
    suites={k:read("regression/"+k) for k in ("self","corpus","errors","reviews","examples","native","links","hardware","time")}
    for suite in suites.values(): assert suite["toolSha256"]==tools
    assert suites["self"]["generations"]==[[tools["generator.obc"],tools["contracts.obc"]]]*2
    assert suites["self"]["childLaunchControlRejected"] and suites["self"]["activeProcessLimit"]==1
    assert suites["errors"]["rejectedGenerators"]=={"reject":"E_PLAN_CHECK","effect":"E_FOLD_EFFECT"}
    assert suites["reviews"]["matchingBase"]=="renamed" and suites["reviews"]["wrongBase"]=="stale"
    assert len(suites["examples"]["programs"])==13 and sum(len(r["cases"]) for r in suites["examples"]["programs"].values())==27
    assert len(suites["native"]["programs"])==5 and suites["links"]["league"]["value"]=="12"
    h=suites["hardware"]
    assert h["seedVerilogEqual"] and (h["inputs"],h["valid"],h["rangeFailures"])==(2048,1280,768)
    assert suites["time"]["prepared"] and len(suites["time"]["inputs"])==2
    corpus=suites["corpus"]
    assert len(corpus["byteIdentical"])==69 and len(corpus["comparedRejections"])==7
    assert corpus["reference"]["sha256"]==digest(EXE)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        for i,(src,record) in enumerate(corpus["byteIdentical"].items()):
            img=Path(d)/f"{i}.obc"
            ok(FRESH,"build",ROOT/src,img)
            assert digest(img)==record["sha256"]
        for src,code in corpus["comparedRejections"].items():
            img=Path(d)/"never.obc"
            a,b=[execute(t,"build",ROOT/src,img) for t in (EXE,FRESH)]
            assert a.returncode==b.returncode==code and a.stderr==b.stderr and not img.exists()
    for key in ("impact/impact","client","annotations/annotations","types/types","fields/fields","words/words",
                "layout/locations","members/members","space/space","space/publication","names/names","names/contexts",
                "fills/fills","fills/states","paths/paths","paths/rounds","cases/cases","history","results","cost","archive"):
        assert read(key)["toolSha256"]==tools,key
    assert read("referrers/focused")["toolSha256"]==tools[FILES[0]] and read("referrers/focused")["nativeAndReferenceGraphAgree"]
    assert read("annotations/annotations")["total"]["expressions"]==3635
    assert read("types/types")["total"]["statements"]==8047 and read("fields/fields")["total"]["fields"]==8475
    assert read("words/words")["total"]["tokens"]==64894
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10117
    assert sum(x["comparisons"] for x in read("fills/states")["cases"])==408
    assert len(read("paths/paths")["programs"])==75 and len(read("cases/cases")["programs"])==59
    assert read("cases/cases")["demo"]["미확인조정"]["value"]==[[1,0,0],[2,10],[3,25],[4,10]]
    print("PASS recompiled corpus and regression records",flush=True)

def compare_rows():
    data=read("results")
    assert data["source"]["sha256"]==digest(EXAMPLE) and data["seed"]==digest(EXE)
    assert data["fresh"]==digest(FRESH) and data["prior"]==digest(PRIOR)
    assert len(data["mutants"]["faults"])==13 and data["mutants"]["legacyOverride"]["resultCalls"]==0
    assert (data["kernels"]["change"],data["kernels"]["leave"])==(194,464)
    assert len(data["programs"])==60 and sum("error" in x for x in data["programs"].values())==34
    for key,(source,value,detail) in examples().items():
        row=data["programs"][key]
        assert row["sha256"]==sha256(source.encode()).hexdigest()
        if detail: assert detail in row["error"] and "E_UNHANDLED" in row["error"]
        else:
            assert row["value"]==value
            info=row["stats"]
            assert info["resultCalls"]+info["resultReuses"]==info["resultChanges"]+info["resultWords"]
    hist=read("history")
    assert hist["prior"]==digest(PRIOR) and len(hist["paths"])==20 and len(hist["guards"]["errors"])==16
    assert len({tuple(g["order"]) for g in hist["shows"].values()})==6
    for row in hist["shows"].values():
        assert row["original"]["value"]==values(row["order"])
        for j,label in enumerate(NAMES):
            v=row["changes"][label]
            assert v["proof"]["verified"] and v["proof"]["count"]==1 and v["value"]==values(row["order"],j)
    base=hist["shows"]["0"]
    for label,info in [("공연조명",base["original"]),*((n+"뒤",base["changes"][n]) for n in NAMES)]:
        p=OUT/(label+".ons")
        assert digest(p)==info["sha256"] and json.loads(ok(EXE,"run",p))==info["value"]
    report=read("cost")
    assert report["prior"]==digest(PRIOR) and len(report["builds"])==5
    for name,row in report["builds"].items():
        if name in ("contracts.omni","generator.omni"):assert row["sourceSha256"]==digest(STAGE/name)
        for mode,runs in row["samples"].items():
            assert len(runs)==4 and len(row["samples"])==2
            for field in ("ms","peakWorkingSet"):
                assert row["medians"][mode][field]==round(median(v[field] for v in runs),3)
    count=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        for n in SIZES:
            case=report["cases"][str(n)]
            src,text=fixture(Path(folder),case["order"],"show"+str(n),n)
            assert case["source"]==count(text) and digest(src)==case["sha256"]
            for j in range(6):
                rows=case[str(j)]
                assert set(rows)==set(MODES) and len({tuple(r["images"]) for r in rows.values()})==1
                for mode,r in rows.items():
                    q=r["queries"];ev=r["events"]
                    assert q==(2 if mode=="function" else 1) and len(r["calls"])==q+5
                    assert r["tokens"]==count(wire(ev)) and count(wire(ev[:q]))==r["query"]
                    assert r["edit"]==count(wire(ev[q+1]["args"])) and json.loads(ev[-1]["reply"])==values(case["order"],j%3)
                    assert r["peak"]==max(x["peakWorkingSet"] for x in r["calls"])
                    assert r["ms"]==round(sum(x["ms"] for x in r["calls"]),3)
            for mode in MODES:
                for key,val in case["medians"][mode].items():
                    assert val==median(case[str(j)][mode][key] for j in range(6))
    print("PASS 658 rule checks, 60 programs, 18 edits and 54 measured runs",flush=True)

def check_models(tools):
    trial_history_choices.main(True)
    report=read("models")
    for name in trial_history_choices.MODELS:
        p=OUT/"models"/name.replace(":","-")/"trials.jsonl"
        rows=list(map(json.loads,p.read_bytes().splitlines()))
        assert len(rows)==len({tuple(r["key"]) for r in rows})==48
    replay=read("replay")
    assert report["toolSha256"]==replay["toolSha256"]==tools
    assert replay==test_history_client.audit()
    for key in ("history","function"):
        r=report["combined"][key]
        assert r["edit"]["attempts"]==36 and r["all"]["attempts"]==48
        assert replay["counts"][key+"Edits"]==r["edit"]["correct"]
        assert replay["counts"][key+"Blocked"]+r["edit"]["correct"]==48
    print("PASS two local models, 96 decisions and reviewed candidates",flush=True)


def verify():
    tools={n:digest(STAGE/n) for n in FILES}
    regression(tools)
    compare_rows()
    import review_history_controls
    assert review_history_controls.audit()==read("controls")
    print("PASS Python controls, Git edits, Omnis views, identical labels",flush=True)
    check_models(tools)
    archive=read("archive")
    assert archive["sha256"]==digest(OUT/NAME) and archive["archive"]==NAME
    assert archive["activeProcessLimit"]==1 and archive["path"]=="" and archive["rejected"]==3
    assert archive["recompiled"]==["generator.obc","contracts.obc"]
    assert set(archive["preview"])==set(NAMES)
    hist=read("history")["shows"]["0"]
    # OBC1 embeds the input basename for diagnostics. Verify the two names
    # independently against the frozen seed, including each image's checksum.
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        for name,expected in (("show.ons",hist["original"]["image"]),
                              ("공연조명.ons",archive["preview"]["독주"]["images"]["원본.obc"])):
            src=Path(d)/name
            src.write_bytes((OUT/"공연조명.ons").read_bytes())
            for tool in (EXE,FRESH,TOOL):
                image=Path(d)/(tool.name+name+".obc")
                ok(tool,"build",src,image)
                assert digest(image)==expected and name.encode() in image.read_bytes()
                ok(tool,"check",image)
                assert json.loads(ok(tool,"run",image))==hist["original"]["value"]
    original_image=archive["preview"]["독주"]["images"]["원본.obc"]
    for scene in NAMES:
        preview=archive["preview"][scene]
        assert preview["images"]=={"원본.obc":original_image,scene+"뒤.obc":hist["changes"][scene]["image"]}
        assert "E_UNHANDLED" in preview["output"][3]
    pdf=ROOT/"output/pdf/OMNIS_공연조명과결과검사_0.23-dev.pdf"
    doc=PdfReader(pdf)
    assert len(doc.pages)==len(doc.outline)==2 and all(len(x.get("/Annots",[]))==1 for x in doc.pages)
    first,second=(p.extract_text() for p in doc.pages)
    assert "�" not in first+second and "./공연체험.ps1 -Scene 독주" in first
    totals=read("models")["combined"]
    for mode in ("function","history"):
        edit=totals[mode]["edit"]
        assert f'{edit["perCorrect"]["o200k_base"]:,.2f}' in second
        assert f'{edit["correct"]} / {edit["attempts"]}' in second
        assert totals[mode]["correctHolds"]==0 and totals[mode]["missedHolds"]==12
    assert "2-3-1-52-1" in second and "o200k_base" in second
    guide=ROOT/"docs/implementation/BUILD-RESULTS.md"
    text=guide.read_text(encoding="utf8")
    for link in re.findall(r"\]\(([^)]+)\)",text):
        target=(guide.parent/link).resolve()
        assert target.exists() or target==OUT/"verification.json",target
    snippets=re.findall(r"\x60{3}powershell\n(.*?)\x60{3}",text,re.S)
    assert len(snippets)==2
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        with ZipFile(OUT/NAME) as z:
            assert z.testzip() is None and len(z.namelist())==12
            assert {n:sha256(z.read(n)).hexdigest() for n in z.namelist()}==archive["files"]
            for n,h in archive["files"].items():
                assert Path(n).name==n and n not in ("",".","..")
                if n in tools or n in ("contracts.omni","generator.omni"):
                    assert h==digest(STAGE/n)
                (work/n).write_bytes(z.read(n))
        for file in (EXAMPLE,DEMO,OUT/"중단오류.omni"):
            assert digest(work/file.name)==digest(file)
        for index,snippet in enumerate(snippets):
            proc=subprocess.run(["pwsh","-NoProfile","-Command","$ErrorActionPreference='Stop'\n"+snippet],
                                cwd=work,capture_output=True,timeout=90)
            assert not proc.returncode and not proc.stderr,(proc.stderr,proc.stdout[:700])
            result=proc.stdout.decode()
            if not index:
                assert result.splitlines()[:-1]==archive["preview"]["독주"]["output"]
                generated,=work.glob("공연결과-*")
                assert {p.name:digest(p) for p in generated.glob("*.obc")}==archive["preview"]["독주"]["images"]
            else:
                assert json.loads(result)==hist["changes"]["독주"]["proof"],result
                assert digest(work/"검토후보.ons")==digest(OUT/"독주뒤.ons")
        assert digest(work/"공연조명.ons")==digest(OUT/"공연조명.ons")
    files=[EXAMPLE,DEMO,guide,pdf,
           *(ROOT/"tests"/n for n in ("test_build_results.py","verify_build_results.py","package_build_results.py",
              "review_build_results.py","trial_history_choices.py","test_history_client.py","test_write_history.py",
              "review_history_controls.py","review_case_controls.py","review_representation.py",
              "test_build_cases.py","test_case_client.py","trial_case_choices.py","review_build_cases.py",
              "test_build_paths.py","test_round_paths.py","test_write_scope.py","test_member_selection.py",
              "review_build_paths.py","review_write_scale.py","test_standalone_build.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("history_selection.py","member_selection.py","write_selection.py","benchmark.py")),
           *(ROOT/"src/seed"/n for n in ("main.c","result_rules.inc","result_flow.inc","case_plans.inc","control_paths.inc")),
           *(ROOT/"src/bootstrap/bind"/n for n in ("결과검사.omni","대조검사.omni","흐름검사.omni","인자검사.omni",
                                                 "local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("write_history.inc","verify_read.inc","find_reads.inc",
                                                   "prepare_stage.ps1","standalone.inc","expr_link.c")),
           ROOT/"tmp/pdfs/review_build_results.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*"))
          if f.is_file() and f.name not in ("verification.json",NAME)}
    replay=read("replay")["counts"]
    confirmed=replay["historyEdits"]+replay["functionEdits"]
    blocked=replay["historyBlocked"]+replay["functionBlocked"]
    assert (confirmed,blocked,replay["paired"],replay["badSnapshot"])==(41,55,9,15)
    final={"toolSha256":tools,"priorZip":digest(PRIOR),"zipSha256":digest(OUT/NAME),"newSeed":digest(FRESH),
           "programsMatched":69,"rejectionsMatched":7,"rv64Programs":5,"hardwareInputs":2048,
           "pathCases":sum(read("paths/paths")["kernels"]["matrices"]),"resultDecisions":658,"resultPrograms":60,
           "executed":26,"refused":34,"badCheckers":13,"historyPaths":20,"sceneEdits":18,"invalidWriteRequests":16,
           "regressionSuites":9,"fieldComparisons":408,"pairedTaskRuns":54,"buildRuns":40,
           "modelSelections":96,"confirmedReplays":confirmed,"heldOrDenied":blocked,
           "pdfPages":2,"guideExamples":2,"pythonGitEdits":18,"sharedPromptReplays":48,"receipts":refs,
           "files":{f.relative_to(ROOT).as_posix():digest(f) for f in files}}
    (OUT/"verification.json").write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS archived commands, compiled programs, diagnostics, cost records, model replay and linked PDF")

if __name__=="__main__": verify()
