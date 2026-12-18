"""Only the test harness needs Python. The extracted sources build via PowerShell and Zig."""
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from hashlib import sha256
import shutil,subprocess,sys,tempfile,os,json
from build_pages import BASE,ROOT,BUILD,verify_generation,verify_predecessor,digest
from check_frames import driver,read

ARCHIVE=BASE/"OMNIS_원문빌드.zip"
REPORT=BASE/"clean.json"
ZIG=ROOT/".tools/zig-x86_64-windows-0.17.0/zig.exe"
PWSH=shutil.which("pwsh")
GUIDE="""옴니스 10-2-2-21 · 원문에서 실행기 만들기

Windows x64와 PowerShell 7에서 확인했습니다. 외부 제작 도구는 Zig 0.17.0입니다.
이 압축에는 이전 실행기와 중간 빌드 결과가 없습니다. 원문은 UTF-8, 줄바꿈은 원본 그대로 보존합니다.
압축을 풀고 이 폴더에서 Zig 경로를 실제 위치로 바꿔 실행합니다.

.\\build-pages.ps1 -ZigPath 'C:\\zig\\zig.exe' -Destination .\\내빌드

출력 폴더는 새 이름을 사용합니다. 두 세대가 일치하면 내빌드 폴더에 omnis.exe와 rebuild.json이 생깁니다.
중간 파일만 남은 경우 완성된 빌드로 사용하지 마세요. 기존 파일을 덮어쓰지 않습니다.

.\\내빌드\\omnis.exe run .\\src\\targets\\frames\\전달예제.omni 순서

성공(7)이 나옵니다. 빌드용 캐시는 이 폴더 아래 .tools에 생성됩니다.
"""


def sources():
    files=[ROOT/"build-pages.ps1",ROOT/"src/assembly/build-variant.ps1",ROOT/"src/bootstrap/lower/prepare_stage.ps1",
           ROOT/"src/assembly/host.psd1",ROOT/"src/assembly/inputs.ps1",
           ROOT/"src/tools/수량근거.omni"]
    for sub in ("pages","dense","rom","states","assembly","bootstrap","targets","seed"):
        files.extend(p for p in (ROOT/"src"/sub).rglob("*") if p.suffix in {".c",".h",".inc",".omni"})
    return {f.relative_to(ROOT).as_posix():f for f in sorted(files)}


def archive(record=False):
    members={name:p.read_bytes() for name,p in sources().items()}
    members["먼저읽기.txt"]=GUIDE.encode("utf-8-sig")
    if record and not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x") as z:
            for name,b in sorted(members.items()):
                z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),b,compress_type=ZIP_DEFLATED)
    with ZipFile(ARCHIVE) as z:
        assert z.testzip() is None and sorted(z.namelist())==sorted(members)
        assert all(z.read(n)==data for n,data in members.items())
    return dict(archive=digest(ARCHIVE),members=len(members),
                sources={k:sha256(b).hexdigest() for k,b in members.items() if k!="먼저읽기.txt"})


def check(record=False):
    data=archive(record)
    reference=verify_predecessor()
    assert PWSH and ZIG.is_file()
    # Keep the build inputs in their own new folder. No old compiler on PATH.
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp",prefix="새 빌드 ") as tmp:
        folder=Path(tmp)
        with ZipFile(ARCHIVE) as z:
            z.extractall(folder)
        assert not any((folder/p).exists() for p in ["build","output","tests",".tools"])
        assert not any(p.suffix in {".exe",".dll",".py",".obc",".o"} for p in folder.rglob("*"))
        env=dict(os.environ,PATH=str(Path(os.environ["SystemRoot"])/"System32"))
        def build(target):
            return subprocess.run([PWSH,"-NoProfile","-NonInteractive","-File",folder/"build-pages.ps1",
                                  "-ZigPath",ZIG,"-Destination",target],cwd=folder,env=env,
                                  capture_output=True,timeout=900,encoding="utf8",errors="replace")
        fresh=folder/"내빌드"
        r=build(fresh)
        if r.returncode:
            raise ValueError(r.stdout[-400:]+r.stderr[-1500:])
        trial=verify_generation(fresh)
        assert reference==trial==json.loads(r.stdout),{k:(v,trial.get(k)) for k,v in reference.items() if trial.get(k)!=v}
        assert (folder/".tools/zig-cache/global").is_dir()
        again=build(fresh)
        assert again.returncode and "E_BUILD_EXISTS" in again.stderr
        assert verify_generation(fresh)==reference
        data.update(emptyCache=True,previousExecutables=0,previousObjects=0,reusedDirectory="E_BUILD_EXISTS",
                    reproduced=trial,zigSha256=digest(ZIG))
    return data


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(REPORT,data)
    assert read(REPORT)==data
    print("PASS",data["members"],len(data["reproduced"]["verified"]),data["archive"])
