"""Offline walkthrough for two real edits, plus the general pinned engine."""
from pathlib import Path
import sys,subprocess,json
from hashlib import sha256
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from trial_roles import ROOT,OUT,EXE,read,digest,seal
from test_scalar import cli

SCRIPT=ROOT/"src/values/값의역할.ps1"
DEMO=OUT/"전시요금.ons"
SOURCE=ROOT/"examples/edit/전시요금.omni"
KIT=OUT/"OMNIS_값의역할_Windows-x64.zip"
NOTE="""옴니스 · 전시 요금에서 같은 0의 역할 구별하기

Windows x64 및 PowerShell 7.3 이상에서 모두 압축을 풀고 값의역할.cmd를 실행하세요.
기획전시 관람객이 있을 때만 500원을 받으려 합니다. 상설전시와 관람객이 없을 때는 무료입니다.
조건과 반환값을 동시에 바꾼 사본, 실제 요금만 바꾼 사본을 입력 0명, 1명, 8명으로 대조합니다.
대표 결과는 둘 다 같지만 첫 번째 사본에는 오류가 있습니다. 실제 원본은 그대로 둡니다.
직접 호출하려면 ./값의역할.ps1 -실험 혼동 또는 ./값의역할.ps1 -실험 요금 을 사용하세요.
다른 패키지의 값 목록만 조회하려면 -패키지 및 -판본 인자를 함께 전달하세요.
이 실습은 사전에 정한 두 가지 수정을 재현합니다. 인터넷과 AI 모델을 사용하지 않습니다.
"""
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0값의역할.ps1"
if errorlevel 1 echo 실행에 실패했습니다. 압축과 PowerShell 7.3 이상을 확인하세요.
pause
"""
def members():
    files={p.name:p.read_bytes() for p in (EXE,SCRIPT,DEMO,SOURCE,OUT/"전시요금.examples",ROOT/"src/values/관찰범위.omni")}
    files["먼저읽기.txt"]=NOTE.encode("utf-8-sig")
    files["값의역할.cmd"]=CMD.replace("\n","\r\n").encode()
    files["검사표.json"]=json.dumps({k:sha256(v).hexdigest() for k,v in files.items()},indent=2,ensure_ascii=False).encode()
    return files

def check(record=False):
    files=members()
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="실행 예제 ") as tmp:
        work=Path(tmp); kit=work/"kit.zip"
        with ZipFile(kit,"x") as z:
            for name,b in sorted(files.items()):
                z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),b,compress_type=ZIP_DEFLATED)
        dest=work/"전시 요금"
        with ZipFile(kit) as z:
            assert z.testzip() is None
            z.extractall(dest)
        exe=dest/"omnis.exe"
        assert cli("run",dest/SOURCE.name,exe=exe)==cli("run",dest/DEMO.name,exe=exe)=='[0, 0]'
        expected={"혼동":([0,500],3),"요금":([0,500],2)}
        base=set(dest.iterdir())
        listed=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",dest/SCRIPT.name,
            "-패키지",dest/DEMO.name,"-판본",read(DEMO)["revision"]],cwd=dest,capture_output=True,timeout=60)
        assert listed.returncode==0 and not listed.stderr and set(dest.iterdir())==base,listed.stderr.decode()[:700]
        assert all(s in listed.stdout.decode() for s in ("거짓일 때","조건식","인자","특별::기본요금"))
        results={}
        for selected in (None,"혼동","요금"):
            names=[selected] if selected else list(expected)
            old=set(dest.iterdir())
            p=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",dest/SCRIPT.name,
                *(["-실험",selected] if selected else [])],cwd=dest,capture_output=True,timeout=60)
            assert p.returncode==0 and not p.stderr,(p.stdout.decode()[:800],p.stderr.decode()[:800])
            text=p.stdout.decode()
            assert ("통과   " in text)==("요금" in names) and ("오답   " in text)==("혼동" in names)
            folder,=set(dest.iterdir())-old
            assert {p.name for p in folder.iterdir()}=={k+ext for k in names for ext in (".ons",".json")}
            for k in names:
                changed=folder/(k+".ons")
                report=read(folder/(k+".json"))
                values,count=expected[k]
                assert json.loads(cli("run",changed,exe=exe))==values
                assert report["entries"]==2 and report["scopePassed"] and report["changedEntries"]==1
                assert report["changedCases"]==count and len(report["results"])==6
                assert report["afterRevision"]==read(changed)["revision"]
                assert results.setdefault(k,report)==report
            assert all((dest/k).read_bytes()==b for k,b in files.items())
        if record and not KIT.exists():
            with KIT.open("xb") as f:f.write(kit.read_bytes())
        assert KIT.read_bytes()==kit.read_bytes()
        return dict(sha256=digest(KIT),files=len(files),originalUnchanged=True,results=results,modelCalls=0,
                    tested=["pwsh -File","혼동","요금"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=check(record)
    if record and not (OUT/"kit.json").exists():seal(OUT/"kit.json",doc)
    assert doc==read(OUT/"kit.json")
    print("PASS",doc["sha256"])
