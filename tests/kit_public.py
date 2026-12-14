"""Offline walkthrough for two real edits, plus the general pinned engine."""
from pathlib import Path
import sys,subprocess,json
from hashlib import sha256
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from trial_public import ROOT,OUT,EXE,read,digest,seal
from test_scalar import cli

SCRIPT=ROOT/"src/values/입력예시.ps1"
DEMO=OUT/"좌석안내.ons"
SOURCE=ROOT/"examples/edit/좌석안내.omni"
KIT=OUT/"OMNIS_입력예시_Windows-x64.zip"
NOTE="""옴니스 · 주말에만 현장 접수 안내하기

Windows x64와 PowerShell 7.3 이상에서 압축을 전부 푼 다음 입력예시.cmd를 실행하세요.
PowerShell에서 직접 실행할 때는 ./입력예시.ps1 을 사용하세요.

좌석이 0개, 1개, 7개인 평일과 주말을 각각 검사합니다.
공용 문구를 바꾸면 평일에도 영향이 갑니다. 평일만 바꾸면 개수는 맞지만 요청과 다릅니다.
주말에 자리가 남을 때만 현장 접수로 바꾼 예제가 통과합니다.
세 사본과 비교 기록이 새 폴더에 생깁니다. 원래 파일은 그대로 둡니다.

한 가지씩 보려면 ./입력예시.ps1 -실험 '평일' 처럼 공용, 평일, 주말 중 하나를 지정하세요.
이 실습은 미리 정한 예제를 실행합니다. 인터넷이나 AI 모델을 사용하지 않습니다.
"""
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0입력예시.ps1"
if errorlevel 1 echo 실행에 실패했습니다. 압축과 PowerShell 7.3 이상을 확인하세요.
pause
"""
def members():
    files={p.name:p.read_bytes() for p in (EXE,SCRIPT,DEMO,SOURCE,OUT/"좌석안내.examples",ROOT/"src/values/관찰범위.omni")}
    files["먼저읽기.txt"]=NOTE.encode("utf-8-sig")
    files["입력예시.cmd"]=CMD.replace("\n","\r\n").encode()
    files["검사표.json"]=json.dumps({k:sha256(v).hexdigest() for k,v in files.items()},indent=2,ensure_ascii=False).encode()
    return files

def check(record=False):
    files=members()
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="실행 예제 ") as tmp:
        work=Path(tmp); kit=work/"kit.zip"
        with ZipFile(kit,"x") as z:
            for name,b in sorted(files.items()):
                z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),b,compress_type=ZIP_DEFLATED)
        dest=work/"좌석 안내"
        with ZipFile(kit) as z:
            assert z.testzip() is None
            z.extractall(dest)
        exe=dest/"omnis.exe"
        assert cli("run",dest/SOURCE.name,exe=exe)==cli("run",dest/DEMO.name,exe=exe)=='["예약 가능", "예약 가능"]'
        expected={"주말":(['예약 가능','현장 접수'],0,1),"평일":(['현장 접수','예약 가능'],0,1),
                  "공용":(['현장 접수 / 예약 가능']*2,1,2)}
        results={}
        for selected in (None,"주말","평일","공용"):
            names=[selected] if selected else list(expected)
            old=set(dest.iterdir())
            p=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",dest/SCRIPT.name,
                *(["-실험",selected] if selected else [])],cwd=dest,capture_output=True,timeout=60)
            assert p.returncode==0 and not p.stderr,(p.stdout.decode()[:800],p.stderr.decode()[:800])
            text=p.stdout.decode()
            assert ("통과    " in text)==("주말" in names) and ("오답    " in text)==("평일" in names) and ("보류    " in text)==("공용" in names)
            folder,=set(dest.iterdir())-old
            assert {p.name for p in folder.iterdir()}=={k+ext for k in names for ext in (".ons",".json")}
            for k in names:
                changed=folder/(k+".ons")
                report=read(folder/(k+".json"))
                values,failed,count=expected[k]
                assert json.loads(cli("run",changed,exe=exe))==values
                assert report["entries"]==2 and report["scopePassed"]==(not failed) and report["changedEntries"]==count
                assert report["changedCases"]==count*2 and len(report["results"])==6
                assert report["afterRevision"]==read(changed)["revision"]
                assert results.setdefault(k,report)==report
            assert all((dest/k).read_bytes()==b for k,b in files.items())
        if record and not KIT.exists():
            with KIT.open("xb") as f:f.write(kit.read_bytes())
        assert KIT.read_bytes()==kit.read_bytes()
        return dict(sha256=digest(KIT),files=len(files),originalUnchanged=True,results=results,modelCalls=0,
                    tested=["pwsh -File","주말","평일","공용"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=check(record)
    if record and not (OUT/"kit.json").exists():seal(OUT/"kit.json",doc)
    assert doc==read(OUT/"kit.json")
    print("PASS",doc["sha256"])
