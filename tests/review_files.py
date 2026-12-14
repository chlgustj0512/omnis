"""Gather native resource tests and compare old programs against the archived cleanup runtime."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from source_fixture import pin

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
EXE = BUILD / "omnis.exe"
OUT = ROOT / "output/seed-0.23-dev-files"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def call(exe, *args):
    return subprocess.run([exe,*args],capture_output=True,check=True,timeout=45).stdout


def main():
    OUT.mkdir(exist_ok=True)
    reports=["omnis-files","omnis-debug-files","omnis-gc-stress-files","file-regressions",
             "omnis-clock","test-report","test-report-debug","analysis-report","pe-report"]
    data={key:json.loads((BUILD/(key+".json")).read_bytes()) for key in reports}
    checks=data["file-regressions"]
    assert len(checks)==34 and all(r["exit"]==0 for r in checks.values())
    focus=data["omnis-files"]
    assert len(focus["host_checks"])==11 and len(focus["cases"])==19 and len(focus["views"])==6
    expected={k:{f:v for f,v in c.items() if f!="observed_os_handles"} for k,c in focus["cases"].items()}
    for stem in ("omnis","omnis-debug","omnis-gc-stress"):
        report=data[stem+"-files"]
        assert report["passed"] and report["executable_sha256"]==digest(BUILD/(stem+".exe"))
        if stem!="omnis":
            assert report["cases"]==expected and report["views"]==focus["views"]
    for unit in data["analysis-report"]:
        assert unit["exit"]==unit["warnings"]==0
        assert all(digest(ROOT/"src/seed"/f)==d for f,d in unit["inputs"].items())
    assert data["test-report"]["sha256"]==data["omnis-clock"]["executable_sha256"]==data["pe-report"]["sha256"]==digest(EXE)
    assert data["test-report"]["passed"] and data["test-report-debug"]["passed"] and data["omnis-clock"]["passed"]
    older=ROOT/"output/seed-0.23-dev-cleanup"
    equal={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work=Path(temp)
        old=work/"previous.exe"
        with zipfile.ZipFile(older/"development.zip") as z:
            old.write_bytes(z.read("build/omnis.exe"))
        for name in ("정리순서","화면닫기","저녁준비"):
            source=ROOT/"examples/tasks"/(name+".omni")
            previous,current=work/(name+"-previous.obc"),work/(name+"-current.obc")
            call(old,"build",source,previous)
            call(EXE,"build",source,current)
            assert previous.read_bytes()==current.read_bytes()
            trace=call(EXE,"trace-tasks",current)
            assert call(old,"trace-tasks",previous)==trace
            equal[name]={"image_sha256":digest(current),"trace_sha256":hashlib.sha256(trace).hexdigest()}
        source=ROOT/"examples/files/첫바이트.omni"
        datafile=ROOT/"examples/files/인사.txt"
        raw,pkg,image=[work/file for file in ("source.omni","package.ons","image.obc")]
        raw.write_bytes(pin(source.read_text(encoding="utf8"),"file/korean",0,True).encode())
        call(EXE,"pack",pkg,raw)
        call(EXE,"build",pkg,image)
        assert digest(image)==focus["cases"]["korean"]["image_sha256"]
        for file in (source,pkg,image):
            assert call(EXE,"run",file,"--read-file",datafile).decode().strip()==focus["cases"]["korean"]["value"]
        shutil.copyfile(pkg,OUT/"첫바이트.ons")
        shutil.copyfile(image,OUT/"첫바이트.obc")
        (OUT/"첫바이트.trace.jsonl").write_bytes(call(EXE,"trace-tasks",image,"--read-file",datafile))
    archive=[*sorted((ROOT/"src/seed").glob("*.*")),ROOT/"build.ps1",EXE,BUILD/"omnis-file-probe.exe",
             *(ROOT/"tests"/n for n in ("file_probe.c","test_files.py","source_fixture.py","review_files.py")),source,datafile]
    with zipfile.ZipFile(OUT/"development.zip","w",compression=zipfile.ZIP_DEFLATED) as z:
        for path in archive:
            z.write(path,path.relative_to(ROOT))
    for name in reports:
        shutil.copyfile(BUILD/(name+".json"),OUT/(name+".json"))
    manifest={"host":"Windows x64","programs":len(expected),"host_checks":list(focus["host_checks"]),
              "views":list(focus["views"]),"unchanged_bytecode_and_traces":equal,
              "regression_commands_passed":len(checks),"program_inputs":{p.relative_to(ROOT).as_posix():digest(p) for p in archive},
              "evidence":{p.name:digest(p) for p in sorted(OUT.iterdir()) if p.name!="verification.json"}}
    (OUT/"verification.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding="utf8")
    print(len(expected),"programs; 3 frozen program comparisons;",len(checks),"regression commands")


if __name__=="__main__":
    main()
