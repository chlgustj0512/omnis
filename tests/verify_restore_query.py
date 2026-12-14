"""Repeat on frozen replies, without network or overwriting an earlier release."""
from test_restore_query import ROOT,OUT,SRC,SCRIPT,IMAGE,get,record,compare,read,digest,wire,tempfile,Path,base
from review_restore_query import evaluate,metrics
from test_restore_trace import compare as project,no_model
from package_restore_query import inspect,NAME,gallery
from export_restore_query import PAGE,render,build,TEMPLATE
from pypdf import PdfReader
from concurrent.futures import ThreadPoolExecutor
import sys,json,re
from statistics import median

PDF=ROOT/"output/pdf/OMNIS_조건으로찾기_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/RESTORE-QUERY.md"
SOURCES=[SRC,SCRIPT,SCRIPT.with_name("먼저읽기.txt"),TEMPLATE,ROOT/"tmp/pdfs/review_restore_query.py",DOC,
    ROOT/"experiments/ai_view/restore_query.py",ROOT/"experiments/ai_view/restore_trace.py",
    *[ROOT/"tests"/(name+".py") for name in ("trial_restore_query","test_restore_query","review_restore_query",
      "test_restore_trace","package_restore_query","export_restore_query","check_restore_query","verify_restore_query")]]
def verify(w):
    checks=get("checks");scores=get("scores");timing=get("timing");proj=get("projection");archive=get("package")
    with ThreadPoolExecutor(max_workers=3) as pool:
        dirs=[w/str(i) for i in range(3)]
        for d in dirs:d.mkdir()
        a=pool.submit(compare,dirs[0])
        b=pool.submit(evaluate,dirs[1])
        c=pool.submit(inspect,dirs[2],OUT/NAME)
        assert wire(a.result())==wire(checks)
        assert wire(b.result()[0])==wire(scores)
        assert c.result()==archive["checks"]
    assert scores["toolSha256"]==base.tools()==checks["tools"]
    assert scores["program"]==digest(IMAGE)==checks["image"] and digest(SRC)==checks["source"]
    assert archive["files"]=={p.name:digest(p) for p in gallery()}
    assert archive["sha256"]==digest(OUT/NAME)
    assert all(digest(OUT/f.name)==digest(f) for f in gallery() if (OUT/f.name).exists())
    assert metrics(scores,timing["calls"])==timing
    assert proj==project(scores)[0] and no_model()[0]==get("control")
    assert len(checks["matrix"])==47 and len(checks["rejected"])==36
    assert sum(len(r) for r in checks["subsets"].values())==50 and len(checks["edges"])==16
    assert len(checks["direct"])==12 and sum(bool(r["picked"]) for r in checks["direct"])==8
    stats=get("projection-time")
    assert [r["key"] for r in stats["calls"]]==[r["key"] for r in proj["items"]]
    assert [r["index"] for r in stats["extra"]]==[r["index"] for r in get("control")["trials"]]
    assert proj["used"]==131 and proj["count"]==144 and proj["refused"]==1433
    assert proj["overall"]=={"o200k_base":[225421,183915,184010],"cl100k_base":[237691,197118,196849],"qwen":[274483,223216,223518]}
    assert len(scores["trials"])==scores["modelCalls"]==144
    for arm,counts in (("digits",(12,3,29,4)),("filter",(3,16,0,29)),("catalog",(2,14,3,29))):
        g=scores["summary"][arm]["both"]
        assert tuple(g[k] for k in ("edited","hold","wrong","missed"))==counts
    for r in scores["trials"]:
        assert bool(r["candidate"])==bool(r["expected"] and r["expected"]==r["picked"])
        if not r["candidate"]:assert all(x["command"][0] in ("run","diff-args","plan-undo") for x in r["commands"])
    screen=get("screen")
    assert screen==dict(sha256=digest(PAGE),cases=12,downloads=6,views=288,widths=[1120,375],requests=0)
    assert render(build())==PAGE.read_bytes()
    print("PASS selection, portable archive, 144 fresh-response replays and 144 restored records",flush=True)
    previous=read("verification")
    for parent,key in [(base.OUT,"receipts"),(ROOT,"files")]:
        for filename,h in previous[key].items():assert digest(parent/filename)==h,filename
    assert previous["toolSha256"]==scores["toolSha256"]
    assert len(archive["checks"])==26
    pdf=PdfReader(PDF)
    assert len(pdf.pages)==2
    for index,p in enumerate(pdf.pages):
        assert len(p["/Annots"])==1 and p["/Annots"][0].get_object()["/Dest"][0]==pdf.pages[1-index].indirect_reference
        assert ("./입력찾기.ps1 -입력 수량 -오른쪽 1" if index==0 else "184,010") in p.extract_text()
    # Allow writing the first verification receipt after checking its future link.
    for doc in [DOC, ROOT/"README.md",DOC.with_name("AI-EDIT-REVIEW.md"),ROOT/"experiments/ai_view/README.md",DOC.with_name("STANDALONE-BUILD.md")]:
        body=doc.read_text(encoding="utf8")
        if doc!=DOC:body="\n".join(body.splitlines()[:10])
        for link in re.findall(r"\]\(([^)]+)\)",body):
            if link.startswith(("https://","http://","#")):continue
            dest=(doc.parent/link.split("#")[0]).resolve()
            assert dest.is_file() or dest==OUT/"verification.json",dest
    return dict(sha256={str(f.relative_to(ROOT).as_posix()):digest(f) for f in [*SOURCES,PDF]},
        output={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*")) if f.is_file() and f.name!="verification.json"
          and (len(f.relative_to(OUT).parts)==1 or "trial" in f.relative_to(OUT).parts)},
        priorReceipt=digest(base.OUT/"verification.json"),priorFiles=len(previous["files"]),priorRecords=len(previous["receipts"]),
        omTests=len(checks["matrix"]),refusals=len(checks["rejected"]),edges=len(checks["edges"]),
        combinations=50,manual=12,archiveTests=26,modelReplays=144,roundTrips=144,invalidProjections=1433,
        projectionTotals=proj["overall"],browser=screen,pdfPages=2)

if __name__=="__main__":
    assert __debug__,"Assertions are required"
    if "--legacy" in sys.argv:
        import verify_build_undo as old
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            old.rerun(Path(d));old.finish(Path(d))
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        verified=verify(Path(tmp))
    if (OUT/"verification.json").exists() and "--record" not in sys.argv:
        assert verified==get("verification")
    else:record("verification",verified)
    print("PASS",digest(OUT/"verification.json"))
