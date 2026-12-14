"""Offline checks for the reader, exact arithmetic and the per-task token audit."""
import argparse, re, sys, subprocess
from pypdf import PdfReader
import check_number_history as history
import test_number_reader as reader
import test_amounts as amounts
import review_number_cost as audit
import test_expression_buckets as dictionary
import package_number_reader as package
import export_number_reader as page
import check_cost_map as mapper
import measure_number_reader as scale
from test_number_reader import (ROOT,OUT,STAGE,FILES,PRE,TOOL,SEED,PROGRAM,SOURCES,
                               get,save,tools,digest,Path,tempfile,check_table)

PDF=ROOT/"output/pdf/OMNIS_정확한합계_0.23-dev.pdf"
DOCS=[ROOT/"docs/implementation"/k for k in ["NUMBER-READER.md","TASK-COST.md"]]
OUTPUT=OUT/"verification.json"

def checksums(base,paths):
    return {f.relative_to(base).as_posix():digest(f) for f in sorted(set(paths))}

def check_scale(w):
    p=get("performance")
    assert p["summary"]==scale.summarize(p["runs"]) and len(p["runs"])==18
    assert p["image"]==digest(PROGRAM) and p["exe"]==digest(TOOL)
    f=w/"independent.csv"
    for info,n in zip(p["files"],[96,10000,1000000],strict=True):
        assert scale.generate(f,n)==info
        for grouped in [False,True]:
            options=dict(where=scale.FILTER,key="상품" if grouped else None)
            actual=amounts.run_sum(f,tool=SEED,opts=options)
            assert check_table(actual)==scale.expect(n,grouped)
            assert actual["bytesConsumed"]==info["size"]
            for r in p["runs"]:
                if r["rows"]==n and r["grouped"]==grouped:
                    assert r["reply"]==actual and r["ms"]>0 and r["peakWorkingSet"]>0
    assert scale.generate(f,1000000,True)==p["last"]["input"]
    last=amounts.run_sum(f,tool=SEED,opts={"where":scale.FILTER},error=True)
    assert last==p["last"]["reply"] and last["bytesConsumed"]==f.stat().st_size
    assert check_table(last)==dict(code="E_ZERO_DIVIDE",row=1000000,field="단가")
    return dict(runs=18,summary=p["summary"],badRow=last["rows"])

def alias_test():
    before,after=[dictionary.entries(dictionary.extract((p/"generator.omni").read_text(encoding="utf8")))
                  for p in (PRE/"standalone",STAGE)]
    assert len(before)==260 and before.items()<=after.items()
    assert after.items()-before.items()=={("byte_length","byte_length"),("바이트길이","byte_length")}
    assert before["바이트읽기"]==before["byte_at"]=="byte_at"
    delta=sum((STAGE/k).stat().st_size-(PRE/"standalone"/k).stat().st_size for k in FILES)
    assert delta==7227
    return dict(before=len(before),after=len(after),byteChange=delta)

def unit():
    code="import sys,unittest;sys.path.insert(0,'tests');import test_bytecode,test_collections;unittest.main(module=None,argv=['case','test_bytecode','test_collections'])"
    p=subprocess.run([sys.executable,"-X","utf8","-c",code],cwd=ROOT,capture_output=True,timeout=120)
    assert p.returncode==0 and b"Ran 21 tests" in p.stderr and p.stderr.strip().endswith(b"OK"),p.stderr
    return 21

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

def media(w):
    archive=get("package");path=OUT/package.NAME
    assert archive["files"]=={f.name:digest(f) for f in package.files()}
    assert archive["sha256"]==digest(path) and archive["bytes"]==path.stat().st_size
    assert package.inspect(w,path)==archive["checks"]
    assert page.render(page.collect())==page.PAGE.read_bytes()
    assert mapper.render()==mapper.PAGE.read_bytes()
    for key,n,file in (("screen",64,page.PAGE),("cost-screen",228,mapper.PAGE)):
        assert get(key)==dict(widths=[375,1120],cases=n,sha256=digest(file),externalRequests=0)
    pdf=PdfReader(PDF)
    assert len(pdf.pages)==2
    for i,p in enumerate(pdf.pages):
        links=p["/Annots"]
        assert len(links)==1 and links[0].get_object()["/Dest"][0].idnum==pdf.pages[1-i].indirect_reference.idnum
    assert all(t in pdf.pages[0].extract_text() for t in ["./표계산.ps1 -조건열 상태 -조건값 확정","13/10","0.20 × 1 - 1/10"])
    assert all(t in pdf.pages[1].extract_text() for t in ["1,000,000","875,000","225,000","20.34초","21.47초","11.01 MiB","10.82 MiB"])
    return dict(archiveChecks=len(archive["checks"]),screens=[get("screen"),get("cost-screen")],pages=2)

def verify(w,replay):
    def sub(name):
        p=w/name;p.mkdir();return p
    old=get("history")
    assert all(old[k]==v for k,v in history.prior().items())
    assert [old[k] for k in ("oldModelReplies","newerModelReplies","restored","queries")]==[144,96,50,47]
    if replay:
        assert history.replay(sub("history"))==old
        print("PASS re-evaluated stored replies",flush=True)
    compat=regress(tools());compat.update(dictionary=alias_test(),unit=unit())
    print("PASS regression",flush=True)
    a=sub("numbers")
    result=dict(build=reader.build(a),access=reader.primitives(a),numbers=reader.conversions())
    assert result==get("reader")
    tab=amounts.verify(sub("orders"));assert tab==get("amounts")
    rec=audit.verify(sub("audit"));assert rec==get("cost")
    counts=dict(numbers=len(result["numbers"]),bytes=len(result["access"]["byteCases"]),
        rejections=len(result["access"]["rejected"]),examples=len(tab["choices"]),tables=len(tab["compared"]),
        edgeCases=len(tab["edges"]),preservedNodes=rec["priorNodes"],auditEdges=len(rec["edges"]))
    assert counts==dict(numbers=317,bytes=57,rejections=18,examples=32,tables=52,edgeCases=35,
                        preservedNodes=508,auditEdges=10)
    print("PASS reader and AI costs",counts,flush=True)
    scale_data=check_scale(sub("large"))
    print("PASS independent build and 1M",flush=True)
    screens=media(sub("media"))
    for doc in DOCS:
        for href in re.findall(r"\]\(([^)]+)\)",doc.read_text(encoding="utf8")):
            dest=(doc.parent/href).resolve()
            assert dest.is_relative_to(ROOT) and (dest.is_file() or dest==OUTPUT),href
    inputs=[ROOT/"build.ps1",*(ROOT/k for k in get("previous/manifest")), *sorted((ROOT/"src/seed").glob("*.inc")),
        *(ROOT/"tests"/(s+".py") for s in ("verify_number_reader","test_number_reader","test_amounts","check_number_history",
          "package_number_reader","measure_number_reader","export_number_reader","check_number_screen","review_number_cost",
          "check_cost_map","test_expression_buckets","test_bytecode","test_collections","test_row_stream","review_restore_columns",
          "test_restore_columns","review_restore_query","source_fixture","review_fold_file","test_standalone_build")),
        *package.files(),audit.COURSE,audit.CONTROL/"model-trials.jsonl",audit.CONTROL/"model-summary.json",
        mapper.HTML,page.TEMPLATE,PDF,ROOT/"tmp/pdfs/review_number_reader.py",*DOCS]
    return dict(format="omnis-number-reader/1",prior=old["prior"],tools=tools(),regression=compat,counts=counts,
        exact=scale_data,media=screens,sharedLowerCost=rec["sharedLowerCost"],sourceSha256=checksums(ROOT,inputs),
        outputSha256=checksums(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=OUTPUT]))

if __name__=="__main__":
    if not __debug__:raise SystemExit("Run without -O")
    parser=argparse.ArgumentParser()
    parser.add_argument("--record",action="store_true")
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        verified=verify(Path(tmp),args.replay)
    if args.record:save("verification",verified)
    assert verified==get("verification")
    print("PASS",digest(OUTPUT),verified["counts"])
