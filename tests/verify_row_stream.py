"""Re-run checked programs and the extracted distribution. Keep timings and older releases intact."""
import argparse
import re
import tempfile
from pathlib import Path
from pypdf import PdfReader
from test_row_stream import (ROOT, OUT, TOOL, STAGE, FILES, SEED, PROBE, STRESS, PROGRAM, SOURCES,
                             COUNT, SEARCH, check, get, save, digest, report, groups, terms, val)
import check_row_history as history
import package_row_stream as package
import measure_row_stream as scale
import export_row_stream as page

PDF=ROOT/"output/pdf/OMNIS_표읽기_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/ROW-STREAM.md"
OUTPUT=OUT/"verification.json"
SOURCES_USED=[
    ROOT/"build.ps1", ROOT/"src/seed/main.c", *sorted((ROOT/"src/seed").glob("*.inc")),
    ROOT/"src/bootstrap/lower/expr_link.c",ROOT/"tests/file_probe.c",
    *(SOURCES/f for f in ("조건찾기.omni","표누적.omni","마지막행.omni","표찾기.ps1","주문현황.csv","표읽기안내.txt")),
    *(ROOT/"tests"/(f+".py") for f in ("test_row_stream","check_row_history","measure_row_stream",
        "package_row_stream","export_row_stream","check_row_screen","verify_row_stream","test_standalone_build",
        "test_entry_cases","test_file_chunks","test_fold_file","review_fold_file","source_fixture")),
    SEED, PROBE, STRESS, *(STAGE/f for f in FILES), page.TEMPLATE, PDF, DOC, ROOT/"tmp/pdfs/review_row_stream.py"]

def checksums(base,paths):
    return {f.relative_to(base).as_posix():digest(f) for f in sorted(paths)}

def check_scale(w):
    p=get("performance")
    assert p["summary"]==scale.summary(p["runs"]) and len(p["runs"])==35
    assert p["methods"]==scale.sizes()
    assert len(set((r["mode"],r["n"],r["round"]) for r in p["runs"]))==35
    changes=[sum(v[i]-v[0] for v in p["methods"].values()) for i in [1,2]]
    assert changes==[21504,7168]
    f=w/"independent.csv"
    for n in scale.SIZES:
        rec=p["fixtures"][str(n)]
        assert rec["sha256"]==scale.fixture(f,n) and f.stat().st_size==rec["bytes"]==15+153*n
        # Check the independently built seed too. Durations are not equality constraints.
        for mode,calls,arg,want in (("find",SEARCH,groups([(1,scale.P)]),[1]),("count",COUNT,terms(scale.P),1)):
            obs=report(SEED,PROGRAM,calls,f,"--arg",arg)
            assert obs==rec[mode] and val(obs)==want and obs["rows"]==n
    assert scale.fixture(f,1000000,True)==p["late"]["sha256"]
    late=report(SEED,PROGRAM,SEARCH,f,"--arg",groups([(1,scale.P)]),"--require-ok",code=1)
    assert late==p["late"]["output"] and late["bytesConsumed"]==153000015
    assert late["rows"]==1000000 and val(late)=="E_QUERY_MANY" and late["phase"]=="step"
    return dict(samples=35,latestDuplicate=late["rows"],sizeChanges=changes,summary=p["summary"])

def regress(tools):
    names="corpus self hardware native examples reviews links errors".split()
    results={k:get("checked/"+k) for k in names}
    assert all(r["toolSha256"]==tools for r in results.values())
    corpus=results["corpus"]; hw=results["hardware"]; self=results["self"]
    assert len(corpus["byteIdentical"])==72 and len(corpus["comparedRejections"])==7
    assert corpus["reference"]["sha256"]==digest(SEED) and self["files"]==tools
    assert self["generations"]==[[tools["generator.obc"],tools["contracts.obc"]]]*2 and self["activeProcessLimit"]==1 and self["childLaunchControlRejected"]
    assert hw["inputs"]==2048 and hw["valid"]==1280 and hw["rangeFailures"]==768
    assert len(results["native"]["programs"])==5 and len(results["examples"]["programs"])==13
    entry,chunks,fold=[get("checked/"+k+"/verification") for k in ("entry","chunks","fold")]
    assert entry["exe"]==chunks["runtime"]==fold["runtime"]==digest(SEED)
    assert len(entry["native"])==18 and len(entry["rejected"])==10 and entry["oldImageIdentical"]
    assert len(fold["boundaryCases"])==14 and len(fold["host"])==8
    return dict(standalone=names,byteIdentical=72,hardwareInputs=2048,generations=2,seed=["entry","chunks","fold"])

def check_media():
    archive=get("package");path=OUT/package.NAME
    assert archive["files"]=={f.name:digest(f) for f in package.files()}
    assert archive["sha256"]==digest(path) and archive["bytes"]==path.stat().st_size
    examples=page.collect()
    assert examples==get("examples") and page.render(examples)==page.PAGE.read_bytes()
    assert len(examples["cases"])==36
    assert get("screen")==dict(widths=[375,1120],cases=72,sha256=digest(page.PAGE),externalRequests=0)
    pdf=PdfReader(PDF)
    assert len(pdf.pages)==2
    for i,p in enumerate(pdf.pages):
        links=p["/Annots"]
        assert len(links)==1 and links[0].get_object()["/Dest"][0].idnum==pdf.pages[1-i].indirect_reference.idnum
    assert "./표찾기.ps1 -열 상품,주문 -값 차,추가 -개수 2" in pdf.pages[0].extract_text()
    text=pdf.pages[1].extract_text()
    assert all(s in text for s in ["1,000,000","153,000,015","145.91 MiB","10.07 MiB","10.63 MiB","1.81초","2.48초"])
    return dict(archiveChecks=len(archive["checks"]),examples=36,screen=get("screen"),selectablePages=2)

def verify(w,replay):
    rows=get("rows");tools={k:digest(STAGE/k) for k in FILES}
    assert tools==rows["tools"] and check(w)==rows
    counts={k:len(rows[k]) for k in ("programs","compare_random","contracts","host_checks")}
    counts.update(refusals=len(rows["check_edges"]["refused"]),boundaries=rows["check_edges"]["boundaries"])
    assert counts==dict(programs=12,compare_random=52,contracts=15,host_checks=8,refusals=30,boundaries=35)
    old=get("history")
    assert old["binaries"]==tools and all(old[k]==v for k,v in history.sources().items())
    assert old["replayed"]==144 and old["subsets"]==50 and old["data"]==47
    if replay:
        private=w/"history";private.mkdir()
        assert history.main(private)==old
        print("PASS prior checks, 144 stored replies",flush=True)
    compat=regress(tools)
    scale_data=check_scale(w)
    print("PASS independent seed, including last-row duplicate",flush=True)
    assert package.inspect(w,OUT/package.NAME)==get("package")["checks"]
    media=check_media()
    for href in re.findall(r"\]\(([^)]+)\)",DOC.read_text(encoding="utf8")):
        target=(DOC.parent/href).resolve()
        assert target.is_relative_to(ROOT) and (target.is_file() or target==OUTPUT),href
    return dict(format="omnis-row-stream-check/1",tools=tools,priorReceipt=old["prior"],
                counts=counts,regression=compat,performance=scale_data,media=media,
                sourceSha256=checksums(ROOT,SOURCES_USED),
                outputSha256=checksums(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=OUTPUT]))

if __name__=="__main__":
    if not __debug__:raise SystemExit("Run without -O")
    parser=argparse.ArgumentParser()
    parser.add_argument("--record",action="store_true",help="write initial receipt only")
    parser.add_argument("--replay",action="store_true",help="recheck older behavior from stored responses")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        verified=verify(Path(tmp),args.replay)
    if args.record and not OUTPUT.exists():
        assert args.replay,"initial receipt requires replay"
        save("verification",verified)
    assert verified==get("verification")
    print("PASS",digest(OUTPUT),verified["counts"])
