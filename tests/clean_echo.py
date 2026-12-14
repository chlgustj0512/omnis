"""Verify a rebuild from a source-only archive. Test harness is separate from the deliverable."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import os,subprocess,json,sys
import clean_pages as base
import clean_side as old
from native_echo import ROOT,OUT,EXE,LIB,read,digest,seal

ARCHIVE=OUT/"OMNIS_원문빌드.zip"
FILES=OUT/"source.json"
REPORT=OUT/"clean.json"
GUIDE="""옴니스 2-3-1-145    |    원문부터 실행기 두 세대 만들기
Windows x64, PowerShell 7.3 이상, Zig 0.17.0에서 검증합니다. Zig는 별도입니다.
새 폴더에 모두 풀고 PowerShell에서 해당 폴더로 이동합니다. Zig 경로를 실제 위치로 지정하세요.

.\\build-trace.ps1 -ZigPath 'C:\\zig\\zig.exe' -Destination .\\내빌드
.\\내빌드\\omnis.exe doctor --json
.\\내빌드\\omnis.exe build .\\src\\trace\\경로.omni .\\경로.obc
.\\내빌드\\omnis.exe run .\\경로.obc 경로::선별 --arg '["제외","포함","무관"]' --arg '[[1],[2],[1,2],[2,3],[]]'

마지막 결과는 성공([2, 4])입니다. 이전 옴니스 실행기와 사전 조립 결과는 사용하지 않습니다.
결과는 내빌드 폴더 아래에, 빌드 캐시는 .tools 아래에 만들어집니다.
이미 존재하는 출력 폴더에는 저장하지 않습니다.
"""
def archive(record=False):
    members=old.source_files()
    for name in ("build-trace.ps1","src/trace/visits.inc","src/trace/emit_visits.inc","src/trace/value_sources.inc","src/trace/경로.omni"):
        members[name]=ROOT/name
    with patch.multiple(base,ARCHIVE=ARCHIVE,GUIDE=GUIDE,sources=lambda:members):
        result=base.archive(record)
    if record and not FILES.exists():seal(FILES,result)
    assert read(FILES)==result
    return result

def check():
    meta=archive()
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="독립 조립 ") as tmp:
        home=Path(tmp)
        with ZipFile(ARCHIVE) as z:z.extractall(home)
        assert not any((home/k).exists() for k in (".tools","build","output","tests"))
        assert not any(p.suffix.lower() in {".exe",".dll",".py",".pyd",".obc",".o",".ons"} for p in home.rglob("*"))
        dest=home/"내빌드"
        env=dict(os.environ,PATH=str(Path(os.environ["SystemRoot"])/"System32"))
        def launch():
            return subprocess.run([base.PWSH,"-NoProfile","-NonInteractive","-File",home/"build-trace.ps1",
                "-ZigPath",base.ZIG,"-Destination",dest],cwd=home,env=env,capture_output=True,
                timeout=900,encoding="utf8",errors="replace")
        r=launch()
        if r.returncode:raise ValueError(r.stdout[-600:]+r.stderr[-1700:])
        assert read(dest/"rebuild.json")==read(OUT/"rebuild.json")==json.loads(r.stdout)
        old=base.verify_generation(dest/"base")
        assert old==read(ROOT/"build/values138clean/rebuild.json")
        for stage in ("first","second",""):
            assert digest(dest/stage/"omnis.exe")==digest(EXE)
        for name in ("first","second"):
            assert digest(dest/name/"모으기.obc")==digest(ROOT/"output/side-0.23/모으기.obc")
        binary=dest/"모으기.obc"
        subprocess.run([dest/"omnis.exe","build",home/"src/stdlib/groups/모으기.omni",binary],
            cwd=home,capture_output=True,timeout=60,check=True)
        assert digest(binary)==digest(ROOT/"output/side-0.23/모으기.obc")
        grouped=subprocess.run([dest/"omnis.exe","run",binary,"모으기::위치","--arg",'["가","나","가"]'],
            cwd=home,capture_output=True,timeout=60,check=True)
        assert grouped.stdout.decode().strip()=="성공([[1, 3], [2]])"
        addon=dest/"경로.obc"
        host=dest/"omnis.exe"
        def run(*args):
            return subprocess.run([host,*args],cwd=home,env=env,capture_output=True,timeout=60,check=True).stdout.decode()
        run("build",home/"src/trace/경로.omni",addon)
        assert digest(addon)==digest(LIB)
        assert run("run",addon,"경로::선별","--arg",'["제외","포함","무관"]',"--arg",'[[1],[2],[1,2],[2,3],[]]').strip()=="성공([2, 4])"
        target=dest/"전시.ons";examples=dest/"실행.examples"
        run("pack",target,home/"examples/edit/전시요금.omni")
        rev=read(target)["revision"]
        run("pin-examples",target,rev,examples,"--case","기획전시요금","--arg","0","--case","기획전시요금","--arg","4")
        data=json.loads(run("trace-examples",target,rev,examples,digest(examples)))
        assert [s["visits"] for s in data["trace"]["statements"] if s.get("module")=="특별"]==[[[2,4,1]]]
        result=subprocess.run([dest/"omnis.exe","run",home/"examples/edit/전시요금.omni"],
            cwd=home,env=env,capture_output=True,timeout=45)
        assert not result.returncode and not result.stderr
        assert result.stdout.decode().strip()=='[0, 0]'
        assert (home/".tools/zig-cache/global").is_dir()
        checked=subprocess.run([dest/"omnis.exe","diagnose",home/"examples/edit/전시요금.omni"],
            cwd=home,env=env,capture_output=True,timeout=45)
        assert not checked.returncode and not checked.stderr and json.loads(checked.stdout)["ok"]
        refused=launch()
        assert refused.returncode and "E_BUILD_EXISTS" in refused.stderr and digest(dest/"omnis.exe")==digest(EXE)
        return dict(archive=meta["archive"],sources=len(meta["sources"]),compiler=digest(EXE),priorExecutableCount=0,
            usedPrepared=False,emptyCache=True,checkedPerGeneration=len(old["verified"]),generations=2,groupProgram=digest(binary),library=digest(addon),tracedCases=2,
            powershell=Path(base.PWSH).name,zigSha256=digest(base.ZIG),example=result.stdout.decode().strip(),
            reusedDestination="E_BUILD_EXISTS")

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--archive" in sys.argv:
        print("source files",len(archive("--record" in sys.argv)["sources"]))
    elif "--build" in sys.argv:
        data=check()
        if not REPORT.exists():seal(REPORT,data)
        assert data==read(REPORT)
        print("PASS",data)
    else:raise ValueError("--archive or --build")
