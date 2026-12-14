"""Replay this generation with frozen inputs, old tools and independent expected values."""
import transfer_release as rel
rel.setup()
from test_build_transfer import *
from test_build_flowcheck import RULES
from test_transfer_contract import collect
from package_build_transfer import gallery,inspect_archive,NAME
from test_launch_preview import check_cards,history
from trial_launch_preview import raw,score
from test_task_pc_edit import positions
from test_launch_edit import generate,negative
from review_routes import controls
from statistics import median
from pypdf import PdfReader
from test_build_routes import SIZES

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
    prior=json.loads((ROOT/"output/build-isolation-0.23/regression/corpus.json").read_bytes())
    assert set(corpus["byteIdentical"])==set(prior["byteIdentical"])
    assert len(corpus["byteIdentical"])==71 and len(corpus["comparedRejections"])==7
    for i,(file,item) in enumerate(corpus["byteIdentical"].items()):
        dest=w/f"fresh{i}.obc";ok(FRESH,"build",ROOT/file,dest)
        assert digest(dest)==item["sha256"],file
    for src,code in corpus["comparedRejections"].items():
        dest=w/"refused.obc"
        a,b=[execute(t,"build",ROOT/src,dest) for t in (EXE,FRESH)]
        assert a.returncode==b.returncode==code and a.stderr==b.stderr and not dest.exists()
    for name,key,total in (("annotations","expressions",3807),("types","statements",8458),
                          ("fields","fields",8819),("words","tokens",66685)):
        assert read(name+"/"+name)["total"][key]==total
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10528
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


def historical_profiles(w):
    base=read("audit/audit");duty=read("duty");v=read("clients")
    assert read("transfer")["fresh"]==duty["fresh"]==base["fresh"]==digest(FRESH)
    assert read("transfer")["stress"]==duty["stress"]==base["stress"]==digest(STRESS)
    assert len(base["programs"])==27 and len(read("audit/views")["rejected"])==24
    assert len(read("audit/sites")["mutants"])==7 and len(base["matrix"]["rows"])==41
    assert len(duty["matrix"]["rows"])==30 and len(v["profile"]["mutations"])==6
    assert len(read("records/records")["programs"])==48 and len(read("stages/stages")["programs"])==16
    assert len(read("stages/field")["graphs"])==22 and len(read("stages/stages")["matrix"]["value"])==108
    assert read("legacy-waits/verification")["executable"]==digest(FRESH)
    for name,n in (("cleanups",22),("fuel",2),("scopes",24),("tasks",17),("modules",0)):
        item=json.loads((ROOT/f"build/omnis-transfer-seed-{name}.json").read_bytes())
        assert item["passed"] and item["executable_sha256"]==digest(FRESH) and len(item.get("cases",{}))==n
    assert len(v["negative"])==25 and len(duty["programs"])==len(cases())==40
    assert duty["programs"]==rel.prior("duty")["programs"]
    prev.prior.expectations(duty["programs"])
    for n in SIZES:assert generate(w/str(n),n,verify=True)==read("launch")["cases"][str(n)]
    assert negative(w)==read("launch")["negative"]
    site=w/"positions";site.mkdir()
    assert positions(site)==read("positions")
    assert controls()==read("edits")
    assert read("controls")["cases"]==rel.prior("controls")["cases"]
    assert read("edits")["cases"]==rel.prior("edits")["cases"]
    print("PASS historic profiles, Python and native edits",flush=True)

def replay_checks(w):
    old=rel.previous(w)
    data=read("transfer")
    assert data["prior"]==digest(PRIOR)
    assert historical(w,old)==data["programs"]
    assert rerun(w,old)==data["fixed"]
    assert safety(w,old)==data["fallback"]
    assert prev.matrix(w,old)==data["matrix"]
    assert prev.invalid(w,prev.previous(w))==data["invalid"]
    print("PASS existing flows and short-loop predictions",flush=True)
    d=w/"transfer";d.mkdir()
    contract=read("contract")
    generated=collect(d)
    assert json.loads(json.dumps(generated))==contract
    assert contract["vectors"]["total"]==140 and len(contract["mutations"])==5
    sets=[data["programs"],data["fixed"],data["fallback"],contract["programs"],contract["boundaries"]]
    assert sum(map(len,sets))==190
    assert sum("actual" in r for group in sets for r in group.values())==171
    assert len(data["matrix"]["rows"])==64 and len(data["invalid"]["mutants"])==7
    assert sum(x["flow"]["scanComplete"] for x in data["fixed"].values())==20
    assert all(not x["flow"]["scanComplete"] for x in data["fallback"].values())
    assert sum(x["rejected"] and not x["before"]["counts"]["drop"] for x in data["fixed"].values())==9
    assert check_cards()==read("cards");history()
    responses=raw()
    assert len(responses)==120 and score(responses)==read("suggestions")
    print("PASS 151 preview refusals, 240 historical replays, 120 first suggestions",flush=True)

def costs():
    def check(m):
        a=m["samples"]
        assert len(a)==12 and all(r["ms"]>0 and r["peakWorkingSet"]>0 for r in a)
        for field in ("ms","peakWorkingSet"):assert m[field]==round(median(v[field] for v in a),3)
    for k in ("timings","cost"):assert read(k)["prior"]==digest(PRIOR)
    assert len(read("timings")["cases"])==8
    for pair in read("timings")["cases"].values():
        for v in pair.values():check(v)
    for n in SIZES:
        item=read("cost")["cases"][str(n)]
        last=rel.prior("cost")["cases"][str(n)]
        assert all(item[k]==last[k] for k in ("package","image","imageBytes","sourceBytes"))
        for m in item["measurements"].values():check(m)

def finish(w):
    a=read("archive")
    assert a["sha256"]==digest(OUT/NAME)
    assert a["files"]=={p.name:digest(p) for p in gallery()}
    assert inspect_archive(w,OUT/NAME)==a["outputs"]
    pdf=ROOT/"output/pdf/OMNIS_반복과작업표_0.23-dev.pdf"
    doc=PdfReader(pdf);assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        assert len(page["/Annots"])==1
        assert page["/Annots"][0].get_object()["/Dest"][0]==doc.pages[1-i].indirect_reference
        assert ("표자리체험.ps1 -횟수 127" if i==0 else "보류") in page.extract_text()
    return pdf

def main():
    checks=tools()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);regressions(w,checks);historical_profiles(w);costs()
        d=w/"flow";d.mkdir()
        replay_checks(d)
        pdf=finish(w)

    previous=rel.prior("verification")
    assert digest(PRIOR)==previous["zipSha256"]
    for k,h in previous["receipts"].items():assert digest(rel.LAST/k)==h,k
    files=[*gallery(),pdf,rel.LAST/"verification.json",ROOT/"docs/implementation/BUILD-TRANSFER.md",
           ROOT/"tmp/pdfs/review_build_transfer.py",ROOT/"tests/run_build_transfer.ps1",
           *(ROOT/"tests"/n for n in ("transfer_release.py","test_build_transfer.py","test_transfer_contract.py",
               "test_launch_preview.py","trial_launch_preview.py","review_transfer.py","verify_build_transfer.py",
               "package_build_transfer.py")),ROOT/"experiments/ai_view/launch_preview.py"]
    for k in previous["files"]:
        if k.startswith(("src/","tests/","experiments/ai_view/","tmp/pdfs/review_selected_files","build.ps1")):
            files.append(ROOT/k)
    files.extend((ROOT/"build").glob("omnis-transfer-seed-*.json"))
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*")) if f.is_file() and f not in (OUT/NAME,OUT/"verification.json")}
    result=dict(toolSha256=checks,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),stress=digest(STRESS),
             programsMatched=71,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=64,transferVectors=140,
             stagePrograms=16,fieldGraphs=22,auditPrograms=27,formats=3,invalidLogs=25,dutyPrograms=40,badCheckers=12,
             flowCases=190,joinedCaptures=171,verifiedEdits=11,modelTasks=120,modelCalls=120,priorTrialsReplayed=240,pdfPages=2,
             receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    save("verification",result)
    print("PASS",len(refs),"receipts",len(result["files"]),"files")
if __name__=="__main__":main()
