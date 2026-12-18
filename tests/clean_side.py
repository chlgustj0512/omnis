"""Deliver current source inputs. The archive itself builds without a previous Omnis, Python or models."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import os,subprocess,json,sys
import clean_pages as base
import clean_diagnostics as prior
from text16_vectors import ROOT,read,digest,save as seal

OUT=ROOT/"output/side-0.23"
EXE=OUT/"omnis.exe"

ARCHIVE=OUT/"OMNIS_원문빌드.zip"
FILES=OUT/"source.json"
REPORT=OUT/"clean.json"
GUIDE="""옴니스 2-3-1-144   /   원문으로 새로 빌드하기
Windows x64, PowerShell 7.3 이상, Zig 0.17.0을 사용합니다. Zig는 포함하지 않았습니다.
압축을 새 폴더에 풀고 PowerShell에서 이 폴더로 이동합니다.
Zig가 있는 실제 경로를 지정하고 아래처럼 빌드합니다.

.\\build-side.ps1 -ZigPath 'C:\\zig\\zig.exe' -Destination .\\내빌드
.\\내빌드\\omnis.exe doctor --json
.\\내빌드\\omnis.exe run .\\examples\\edit\\전시요금.omni

.\\내빌드\\omnis.exe build .\\src\\stdlib\\groups\\모으기.omni .\\모으기.obc
.\\내빌드\\omnis.exe run .\\모으기.obc 모으기::위치 --arg '["가","나","가"]'

이전 옴니스 실행 파일과 사전 빌드 결과를 쓰지 않습니다. Python이나 AI 모델도 필요하지 않습니다.
중간 결과는 내빌드 아래에, 캐시는 이 폴더의 .tools 아래에 생깁니다. 기존 출력 폴더에는 쓰지 않습니다.
완료하면 내빌드 바로 아래에 omnis.exe와 rebuild.json이 생깁니다.
도구 자체와 개별 세대의 실행기를 대조하려면 Get-FileHash로 세 파일을 확인할 수 있습니다.
"""
def source_files():
    members=prior.source_files()
    for name in ("build-side.ps1","src/stream/transform.inc","src/stream/transform_contract.inc","src/stdlib/groups/모으기.omni","src/stdlib/groups/side.inc"):
        members[name]=ROOT/name
    return members

def archive(record=False):
    files=source_files()
    with patch.multiple(base,ARCHIVE=ARCHIVE,GUIDE=GUIDE,sources=lambda:files):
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
            return subprocess.run([base.PWSH,"-NoProfile","-NonInteractive","-File",home/"build-side.ps1",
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
            assert digest(dest/name/"모으기.obc")==digest(OUT/"모으기.obc")
        binary=dest/"모으기.obc"
        subprocess.run([dest/"omnis.exe","build",home/"src/stdlib/groups/모으기.omni",binary],
            cwd=home,capture_output=True,timeout=60,check=True)
        assert digest(binary)==digest(OUT/"모으기.obc")
        grouped=subprocess.run([dest/"omnis.exe","run",binary,"모으기::위치","--arg",'["가","나","가"]'],
            cwd=home,capture_output=True,timeout=60,check=True)
        assert grouped.stdout.decode().strip()=="성공([[1, 3], [2]])"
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
            usedPrepared=False,emptyCache=True,checkedPerGeneration=len(old["verified"]),generations=2,groupProgram=digest(binary),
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
