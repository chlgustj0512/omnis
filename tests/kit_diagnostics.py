"""Offline walkthrough for a rejected and a valid proposal, plus the general pinned engine."""
from pathlib import Path
import sys,subprocess,json
from hashlib import sha256
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from trial_diagnostics import ROOT,OUT,EXE,read,digest,seal
from test_scalar import cli

SCRIPT=ROOT/"src/values/오류확인.ps1"
DEMO=ROOT/"output/roles-0.23"/"전시요금.ons"
SOURCE=ROOT/"examples/edit/전시요금.omni"
KIT=OUT/"OMNIS_오류확인_Windows-x64.zip"
NOTE="""옴니스 143 · 제안이 거절된 이유 확인하기

Windows x64와 PowerShell 7.3 이상이 필요합니다. 모두 풀고 오류확인.cmd를 실행하세요.
두 곳의 요금을 함께 바꾸다가 거절된 항목을 찾고, 단위를 뺀 뒤 확인표를 비교합니다.
실제 편집은 하지 않습니다. 연습에는 Python이나 AI가 필요하지 않습니다.
다른 파일은 PowerShell에서 .\\오류확인.ps1 -대상 .\\전시요금.omni 형태로 검사합니다.
자세한 기계 판독 결과는 .\\omnis.exe diagnose .\\전시요금.ons 로 확인할 수 있습니다.
원문 검사가 통과해도 실행 중의 오류나 사용자의 의도가 맞는지까지 검증한 것은 아닙니다.
"""
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0오류확인.ps1"
if errorlevel 1 echo 실행에 실패했습니다. 압축과 PowerShell 7.3 이상을 확인하세요.
pause
"""
def members():
    files={p.name:p.read_bytes() for p in (EXE,SCRIPT,DEMO,SOURCE)}
    files["먼저읽기.txt"]=NOTE.encode("utf-8-sig")
    files["오류확인.cmd"]=CMD.replace("\n","\r\n").encode()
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
        bad=dest/"잘못된 예제.omni"
        bad.write_bytes('1 함수 주함수\n1-1 출력 정수\n1-2 반환 "문자"'.encode())
        base=set(dest.iterdir())
        for target,status,words in [(None,0,["거절   2번째 변경의 새 값","검사 통과","원본 유지"]),
            (dest/SOURCE.name,0,["검사 통과","문장 25개"]),(dest/DEMO.name,0,["검사 통과","문장 25개"]),
            (bad,2,["E_TYPE","3행","문장 1-2"])]:
            p=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",dest/SCRIPT.name,
                *(["-대상",target] if target else [])],cwd=dest,capture_output=True,timeout=60)
            assert p.returncode==status and not p.stderr,(p.stdout.decode()[:800],p.stderr.decode()[:800])
            assert all(w in p.stdout.decode() for w in words),p.stdout.decode()
            assert set(dest.iterdir())==base and all((dest/k).read_bytes()==b for k,b in files.items())
        if record and not KIT.exists():
            with KIT.open("xb") as f:f.write(kit.read_bytes())
        assert KIT.read_bytes()==kit.read_bytes()
        return dict(sha256=digest(KIT),files=len(files),originalUnchanged=True,modelCalls=0,
                    tested=["pwsh -File","source","package","type error"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=check(record)
    if record and not (OUT/"kit.json").exists():seal(OUT/"kit.json",doc)
    assert doc==read(OUT/"kit.json")
    print("PASS",doc["sha256"])
