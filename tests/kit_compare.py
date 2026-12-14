"""Offline walkthrough for two real edits, plus the general pinned engine."""
from pathlib import Path
import sys,subprocess,json
from hashlib import sha256
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
from trial_compare import ROOT,OUT,EXE,read,digest,seal
from test_scalar import cli

SCRIPT=ROOT/"src/values/바뀐기능.ps1"
DEMO=OUT/"공용안내.ons"
SOURCE=ROOT/"examples/edit/공용안내.omni"
KIT=OUT/"OMNIS_바뀐기능_Windows-x64.zip"
NOTE="""옴니스 · 오후반만 마감하기

Windows x64와 PowerShell 7.3 이상에서 압축을 전부 푼 다음 바뀐기능.cmd를 실행하세요.
PowerShell로 직접 실행하려면 ./바뀐기능.ps1 을 사용하세요.
오전반과 오후반 모두 ‘신청 가능’에서 시작합니다. 공용 문구와 오후반 전용 문구를 각각 바꿔 봅니다.
두 사본과 실제 관찰 결과가 대조 폴더에 생깁니다. 원래 파일은 그대로 둡니다.
이 실습은 사람이 정한 예제를 실행하며 인터넷이나 AI 모델을 사용하지 않습니다.

직접 선택할 때는 ./바뀐기능.ps1 -실험 '한 곳' 또는 ./바뀐기능.ps1 -실험 '공용' 을 씁니다.
관찰한 줄에서 차이가 났다고 해서 원하는 값으로 바뀐 것은 아닙니다.
실습은 오전반을 유지했는지, 오후반이 달라졌는지 그리고 문구가 맞는지 각각 확인합니다.
실행기에는 파일 권한이나 작업 실행이 필요한 함수를 이 비교에 넣지 마세요.
"""
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0바뀐기능.ps1"
if errorlevel 1 echo 실행에 실패했습니다. 압축과 PowerShell 7.3 이상을 확인하세요.
pause
"""
def members():
    files={p.name:p.read_bytes() for p in (EXE,SCRIPT,DEMO,SOURCE,ROOT/"src/values/관찰범위.omni")}
    files["먼저읽기.txt"]=NOTE.encode("utf-8-sig")
    files["바뀐기능.cmd"]=CMD.replace("\n","\r\n").encode()
    files["검사표.json"]=json.dumps({k:sha256(v).hexdigest() for k,v in files.items()},indent=2,ensure_ascii=False).encode()
    return files

def check(record=False):
    files=members()
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="실행 예제 ") as tmp:
        work=Path(tmp); kit=work/"kit.zip"
        with ZipFile(kit,"x") as z:
            for name,b in sorted(files.items()):
                z.writestr(ZipInfo(name,(2026,12,14,0,0,0)),b,compress_type=ZIP_DEFLATED)
        dest=work/"수업 안내"
        with ZipFile(kit) as z:
            assert z.testzip() is None
            z.extractall(dest)
        exe=dest/"omnis.exe"
        assert cli("run",dest/SOURCE.name,exe=exe)==cli("run",dest/DEMO.name,exe=exe)=='["신청 가능", "신청 가능"]'
        expected={"한 곳":(['신청 가능','마감'],0,1),"공용":(['마감 / 신청 가능']*2,1,2)}
        results={}
        for selected in (None,"한 곳","공용"):
            names=[selected] if selected else list(expected)
            old=set(dest.iterdir())
            p=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",dest/SCRIPT.name,
                *(["-실험",selected] if selected else [])],cwd=dest,capture_output=True,timeout=60)
            assert p.returncode==0 and not p.stderr,(p.stdout.decode()[:800],p.stderr.decode()[:800])
            text=p.stdout.decode()
            assert ("통과    " in text)==("한 곳" in names) and ("보류    " in text)==("공용" in names)
            folder,=set(dest.iterdir())-old
            assert {p.name for p in folder.iterdir()}=={k+ext for k in names for ext in (".ons",".json")}
            for k in names:
                changed=folder/(k+".ons")
                report=read(folder/(k+".json"))
                values,failed,count=expected[k]
                assert json.loads(cli("run",changed,exe=exe))==values
                assert report["checks"]==2 and report["failed"]==failed and report["changed"]==count
                assert report["afterRevision"]==read(changed)["revision"]
                assert results.setdefault(k,report)==report
            assert all((dest/k).read_bytes()==b for k,b in files.items())
        if record and not KIT.exists():
            with KIT.open("xb") as f:f.write(kit.read_bytes())
        assert KIT.read_bytes()==kit.read_bytes()
        return dict(sha256=digest(KIT),files=len(files),originalUnchanged=True,results=results,modelCalls=0,
                    tested=["pwsh -File","한 곳","공용"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=check(record)
    if record and not (OUT/"kit.json").exists():seal(OUT/"kit.json",doc)
    assert doc==read(OUT/"kit.json")
    print("PASS",doc["sha256"])
