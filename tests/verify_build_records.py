"""Release evidence for 10-1-3-24 / 2-3-1-54 on a single compiler generation."""
from pathlib import Path
from zipfile import ZipFile
import tempfile,json
from hashlib import sha256
from pypdf import PdfReader
from test_build_record_results import (EXE,FRESH,PRIOR,ROOT,OUT,SAFE,LOSS,STAGE,FILES,TOOL,digest,revision,uid,ok,
                                      programs,wire,execute,previous,wide,RULES)
from package_build_records import gallery,run_demo,DEMO,NAME
from review_build_records import SIZES,MODES,DEPTH,fixture,Counts,expand
from review_record_controls import replay
from test_copy_uses import cases
from test_expression_buckets import fixture as word_test
from test_result_review import examples as payment_examples

def read(name):
    return json.loads((OUT/(name+".json")).read_bytes())

def regressions(w,tools):
    for f in OUT.rglob("*.json"):
        if f.name in ("verification.json","예약조회.json"):continue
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
    for name,key,total in (("annotations","expressions",3709),("types","statements",8239),
                          ("fields","fields",8617),("words","tokens",65785)):
        assert read(name+"/"+name)["total"][key]==total
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10309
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

def contracts(w):
    records=read("records");keys=read("keywords")
    assert records["seed"]==digest(EXE) and records["fresh"]==digest(FRESH) and records["prior"]==digest(PRIOR)
    assert len(records["mutants"]["faults"])==12 and records["mutants"]["legacy"]["recordCalls"]==0
    matrix=records["matrix"]
    assert (matrix["valid"],matrix["invalid"])==(492,8)
    src,groups,flags=word_test()
    assert keys["source"]==sha256(src.encode()).hexdigest() and all(keys[k]==v for k,v in flags.items())
    assert keys["tested"]==1002 and keys["aliases"]==239
    rows=records["programs"]
    assert len(rows)==48 and sum("error" in r for r in rows.values())==26
    for key,(source,value,detail) in programs().items():
        row=rows[key]
        assert sha256(source.encode()).hexdigest()==row["sha256"]
        if detail:assert "E_UNHANDLED" in row["error"] and detail in row["error"]
        else:
            assert row["value"]==value and bool(row["priorError"])==(key in ("clear255","clear256"))
            stats=row["stats"]
            assert stats["recordWords"]==stats["recordCalls"]+stats["recordReuses"]
    assert rows["clear256"]["stats"]["recordReuses"]>0
    reviews=read("comparison-review")["programs"]
    assert len(reviews)==11
    for tag,source,value,expected in payment_examples():
        record=reviews[tag]
        assert record["compiled"]["value"]==value and source==record["source"]
        assert [(r["comparison"],r["operator"],r["side"]) for r in record["report"]["temporaryCallComparisons"]]==expected
    copied=read("copies")
    assert len(copied["paths"])==17 and copied["guards"]["malformedTables"]==9
    for tag,(text,roots,expected,dead) in cases().items():
        row=copied["paths"][tag]
        assert text==row["source"] and expected==row["expected"]
    p=OUT/"예약확인.ons";rev=revision(p)
    ran=json.loads(ok(TOOL,"uses-of",p,rev,"--copies",uid("1-2","booking")))
    assert expand(read("예약조회"),rev)==copied["paths"]["booking"]["report"]==ran
    print("PASS comparison review, 500 decisions and 17 copy graphs",flush=True)

def costs(w):
    c=read("cost");a=read("controls");counts=Counts()
    assert digest(OUT/"cost.json")==a["cost"] and a["newModelCalls"]==c["modelCalls"]==0
    assert replay(c,counts)==a["replay"]
    historical=ROOT/"output/ai-selected-0.23/comparison.json"
    cases=json.loads(historical.read_bytes())["cases"]
    views=cases["97-functions"]["views"]
    oldCounts={k:counts(row["text"]) for k,row in views.items()}
    assert all(oldCounts[k]==row["tokens"] for k,row in views.items())
    assert [oldCounts[k]["o200k_base"] for k in ("omnis-explicit","omnis-historical-compact","omnis-historical-minimal",
             "omnis-deps-explicit","python-signatures","python-ast-signatures","python-plain","python-ast-plain")]==[3621,2645,2249,143,1668,70,1185,57]
    for size in SIZES:
        case=c["cases"][str(size)]
        p,text,tag,order,roots=fixture(w,size)
        assert case["sha256"]==digest(p) and case["options"]==roots
        for i in range(6):
            run=case[str(i)]
            assert run["images"]==case[str(i%3)]["images"]
            assert len(run["graph"])==3*(DEPTH[size]+2)
            for route in MODES:
                r=run[route];ev=r["events"];q=r["queries"]
                assert counts(wire(ev))==r["tokens"] and counts(wire(ev[:q]))==r["query"]
                assert ev[q:]==run["copies"]["events"][2:]
                assert q==(DEPTH[size]+2 if route=="steps" else 2)
            assert expand(json.loads(run["table"]["events"][1]["reply"]),case["revision"])==json.loads(run["copies"]["events"][1]["reply"])
        ctrl=a["sizes"][str(size)]
        for mode in ("plain","typed"):
            assert counts(ctrl[mode]["text"])==ctrl[mode]["tokens"]
            assert len(ctrl[mode]["edits"])==3
        for r in ctrl["omnis"].values():assert counts(r["text"])==r["tokens"]
    for n,case in c["wide"].items():
        record=read("records")["programs"]["clear"+n]
        assert case["sha256"]==record["sha256"]
        path=w/f"wide{n}.omni";path.write_bytes(wide(int(n)).encode())
        image=w/f"wide{n}.obc";ok(EXE,"build",path,image)
        assert digest(path)==case["sha256"]
        for key,items in case["samples"].items():
            assert len(items)==4
            for row in items:
                if key=="previous" and int(n)>129:assert "E_RESOURCE" in row["error"]
                else:assert row["image"]==digest(image)
    assert len(c["builds"])==5 and all(len(r["orders"])==4 for r in c["builds"].values())
    print("PASS 36 real change sequences + 18 restored views, 18 Python changes, 48 archived answers",flush=True)

def bundle(w):
    a=read("archive")
    assert a["sha256"]==digest(OUT/NAME)
    stage=w/"배포 검수";stage.mkdir()
    with ZipFile(OUT/NAME) as z:
        assert z.testzip() is None and len(z.namelist())==len(gallery())==len(a["files"])==16
        for f in gallery():
            assert z.read(f.name)==f.read_bytes() and digest(f)==a["files"][f.name]
            (stage/f.name).write_bytes(z.read(f.name))
    assert run_demo(stage,a["products"])==a["preview"]
    pdf=ROOT/"output/pdf/OMNIS_예약확인과실패검사_0.23-dev.pdf"
    reader=PdfReader(pdf)
    assert len(reader.pages)==2
    for i,page in enumerate(reader.pages):
        assert len(page["/Annots"])==1
        assert ("잔액 부족" if not i else "2,715.78") in page.extract_text()
    return pdf

def main():
    tools={n:digest(STAGE/n) for n in FILES}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);regressions(w,tools);contracts(w);costs(w);pdf=bundle(w)
    guide=ROOT/"docs/implementation/BUILD-RECORDS.md"
    files=[*gallery(),RULES,guide,pdf,ROOT/"build.ps1",ROOT/"src/bootstrap/expr/식표기.omni",
           *(ROOT/"src/seed"/n for n in ("main.c","result_rules.inc","result_flow.inc","collection_rules.inc","structure_tools.inc","record_results.inc")),
           *(ROOT/"src/bootstrap/bind"/n for n in ("결과검사.omni","모음검사.omni","대조검사.omni","흐름검사.omni","인자검사.omni","local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("write_history.inc","write_uses.inc","verify_read.inc","find_reads.inc","prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_record_results.py","test_copy_uses.py","test_result_review.py","test_expression_buckets.py",
                "package_build_records.py","review_build_records.py","review_record_controls.py","verify_build_records.py","run_build_records.ps1",
                "test_build_collections.py","test_build_results.py","test_write_uses.py","trial_use_choices.py","trial_history_choices.py",
                "test_history_client.py","test_use_client.py","review_use_controls.py","test_build_paths.py","test_standalone_build.py",
                "test_round_paths.py","test_build_cases.py","review_build_types.py","review_build_paths.py","review_fold_file.py","review_representation.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("copy_table.py","use_selection.py","write_selection.py","benchmark.py","compare.py")),
           ROOT/"tmp/pdfs/review_build_records.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    files.append(ROOT/"output/ai-selected-0.23/comparison.json")
    files.extend(sorted((PRIOR.parent/"models").glob("*/trials.jsonl")))
    refs={p.relative_to(OUT).as_posix():digest(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p.name not in (NAME,"verification.json")}
    result=dict(toolSha256=tools,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),
                historicalViewsRecounted=12,programsMatched=69,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,recordDecisions=500,
                recordPrograms=48,executed=22,refused=26,badCheckers=12,newWideCases=2,keywordCases=1002,
                directReviewCases=11,copyGraphs=17,fieldComparisons=408,changeRuns=36,projectedViews=18,
                pythonGitEdits=18,replayedAnswers=48,newModelCalls=0,pdfPages=2,receipts=refs,
                files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    (OUT/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS release",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
