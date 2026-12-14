"""Verify the single-file release, its source tree, shared test history, guide and installation."""
from test_portable import (ROOT,OUT,EXE,STAGE,FILES,BASE,PRIOR,sys,os,re,shutil,json,subprocess,
                           Path,tempfile,get,read,save,digest,copy_exe,checked,SUITES,regress,ordinary)
from pypdf import PdfReader
import test_portable_values as values
import test_portable_entries as entries
import test_portable_history as history
import test_renew as renew
import package_portable as package
import measure_portable as measures

PDF=ROOT/"output/pdf/OMNIS_한파일_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/PORTABLE.md"
OUTPUT=OUT/"verification.json"
MODS=("verify_portable","test_portable","test_portable_values","test_portable_entries",
      "test_portable_history","test_renew","measure_portable","package_portable","test_assembly",
      "test_standalone_build","test_bootstrap_expr","test_bootstrap_widths","test_bootstrap_calls",
      "review_restore_query","review_restore_columns","test_argument_restore","test_amounts","test_files",
      "test_build_stages","test_build_impact","measure_number_reader","source_fixture","review_fold_file")
def hashes(root,paths):
    return {p.relative_to(root).as_posix():digest(p)for p in sorted(set(paths))}

def evidence():
    old=get("previous/manifest")
    assert old["prior"]==digest(PRIOR/"verification.json")
    for f,h in old["files"].items():assert digest(OUT/"previous"/f)==h
    prior=read(PRIOR/"verification.json")
    for mapping,d in (("sourceSha256",ROOT),("outputSha256",BASE)):
        for f,h in prior[mapping].items():assert digest(d/f)==h,f
    binary=digest(EXE)
    assert binary==digest(package.COPY)
    inputs=get("values")
    for path,v in inputs["programs"].items():assert digest(ROOT/path)==v["source"]
    for name in (*SUITES,"ordinary","history","renew-positive","renew-errors","renew-contention",
                 "package","performance","entries","values"):
        assert get(name)["binary"]==binary,name
    for suite in SUITES:
        earlier=read(BASE/f"checked/{suite}.json")
        assert earlier.pop("toolSha256")=={k:digest(STAGE/k) for k in FILES}
        assert get(suite)["observations"]==earlier,suite
    assert len(get("corpus")["observations"]["byteIdentical"])==72
    assert len(get("corpus")["observations"]["comparedRejections"])==7
    assert inputs["outcomes"]==dict(ok=56,E_ENTRY=15,E_ZERO_DIVIDE=1)
    assert inputs["cases"]==88 and len(inputs["values"])==15 and inputs["forms"]==2
    ext=get("entries")
    assert ext["input"]==digest(ROOT/"examples/files/인사.txt")
    assert len(ext["explicit"])==12 and len(ext["typesOnly"])==3 and ext["hiddenRejected"]
    assert {k for k,d in inputs["programs"].items() if d["result"][0]=="E_ENTRY"}==set(ext["explicit"])|set(ext["typesOnly"])
    assert sum(map(len,get("examples")["direct"].values()))==28
    stage=read(PRIOR/"assembly.json")["stage"]
    assert get("ordinary")["builtins"]==json.loads(checked(EXE,"builtins").stdout)
    assert get("ordinary")["blockedChild"] and get("ordinary")["ignoredNeighbors"]==4
    for k in FILES[-2:]:assert digest(STAGE/k)==get("ordinary")["builtins"][k]==stage["files"][k]
    renewal=get("renew-positive")
    assert renewal["initial"]==renewal["second"]==dict(format="omnis-rebuild/1",passes=2,sources=46,
                                                      plans=[3,16,28],files=stage["files"])
    assert get("renew-contention")==dict(binary=binary,attempts=2,complete=1,partial=0)
    neg=get("renew-errors")
    assert neg["failure"]["newGeneratorUsed"]==["E_REBUILD_STEP","E_SECOND_PASS"] and neg["untouched"] and neg["noChildBlocked"]
    replay=get("history")
    assert replay["replayed"]==[144,96] and sum(replay["outcomes"].values())==240
    assert replay["commands"]["verify-undo"]==replay["outcomes"]["edited"]==39 and replay["newModelCalls"]==0
    assert replay["orders"]["total"]=="225000" and replay["error"]==dict(code="E_ZERO_DIVIDE",row=1000000,field="단가")
    speed=get("performance")
    assert speed["previous"]=={k:digest(STAGE/k) for k in FILES}
    assert speed["sizes"]==[sum((STAGE/k).stat().st_size for k in FILES),EXE.stat().st_size]==[3389160,2955264]
    assert speed["summary"]==measures.summary(speed["runs"]) and len(speed["runs"])==84
    for name,source,args in measures.jobs():assert digest(source)==speed["inputs"][name]["source"]
    return dict(prior=old["prior"],binary=binary,sourceChecks=len(prior["sourceSha256"]),
        oldOutputs=len(prior["outputSha256"]),regression=list(SUITES),
        execution=dict(programs=72,returned=68,zeroDivide=1,declarations=3,forms=30),
        selfBuild=renewal["initial"],concurrent=get("renew-contention"),history=replay,
        sizes=speed["sizes"],measurements=speed["summary"])

def media(w):
    for href in re.findall(r"\]\(([^)]+)\)",DOC.read_text(encoding="utf8")):
        file=(DOC.parent/href).resolve()
        assert file.is_relative_to(ROOT) and (file.is_file()or file==OUTPUT),href
    doc=PdfReader(PDF)
    assert len(doc.pages)==2
    for i,page in enumerate(doc.pages):
        mark,=page["/Annots"]
        assert mark.get_object()["/Dest"][0].idnum==doc.pages[1-i].indirect_reference.idnum
    first,second=[p.extract_text() for p in doc.pages]
    for value in ("26.00 ms","46.91 ms","445.47 ms","2,955,264","3,389,160"):assert value in second
    commands=[s for s in first.splitlines()if s.startswith("./omnis.exe ")]
    assert commands==["./omnis.exe go 첫계산.omni","./omnis.exe go 첫계산.omni 나누기 --arg 7 --arg 3"]
    exe=copy_exe(w)
    shutil.copyfile(ROOT/"src/tools/첫계산.omni",exe.parent/"첫계산.omni")
    for cmd,expected in zip(commands,["성공(2/3)","성공(7/3)"],strict=True):
        result=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-Command",cmd],cwd=exe.parent,capture_output=True,timeout=30)
        assert result.returncode==0 and not result.stderr and result.stdout.decode().strip()==expected
    record=package.inspect(w)
    assert record==get("package") and len(record["replies"])==13 and len(record["files"])==52 and record["numberPairs"]==48
    return dict(pdfPages=2,extractedCommands=2,zip=record["archive"],commands=13,arithmetic=48)

def verify(w,replay=False):
    def sub(k):
        folder=w/k;folder.mkdir();return folder
    report=evidence()
    print("PASS source and prior receipts",report["sourceChecks"],report["oldOutputs"],flush=True)
    if replay:
        for name in SUITES:
            assert regress(sub(name),name)==get(name)
            print("PASS",name,flush=True)
        for name,fn in [("values",values.compare),("entries",entries.compare),("ordinary",ordinary),
            ("renew-positive",renew.positive),("renew-errors",renew.errors),("renew-contention",renew.contention),
            ("history",history.replay)]:
            assert fn(sub(name))==get(name),name
            print("PASS",name,flush=True)
    report["media"]=media(sub("bundle"))
    src=ROOT/"src"
    paths=[ROOT/"build-portable.ps1",ROOT/"build.ps1",DOC,PDF,ROOT/"tmp/pdfs/review_portable.py",EXE,
           *[p for p in package.files().values() if not p.is_relative_to(OUT)],*[ROOT/"tests"/(k+".py")for k in MODS],
           *(ROOT/k for k in get("values")["programs"]),*[STAGE/k for k in FILES]]
    paths.extend(p for p in src.rglob("*") if p.is_file() and p.suffix in {".c",".h",".inc",".omni",".ps1"})
    report.update(format="omnis-portable-review/1",sourceSha256=hashes(ROOT,paths),
                  outputSha256=hashes(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=OUTPUT]))
    return report

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        r=verify(Path(folder),"--replay" in sys.argv)
    if "--record" in sys.argv:save("verification",r)
    assert get("verification")==r
    print("PASS",digest(OUTPUT),len(r["sourceSha256"]),len(r["outputSha256"]))
