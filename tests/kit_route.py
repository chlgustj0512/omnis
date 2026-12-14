"""Offline report and Windows kit using the real Omnis runner."""
import json,sys,subprocess
from pathlib import Path
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import TemporaryDirectory
from alternatives_route import ITEMS,SHOP,ROOM,STATE,SOURCE,LIB,tool
from witness_route import SOURCE as RULE, PART
from trial_route import ROOT,OUT,EXE,read,seal,digest

VIEW=OUT/"OMNIS_수정안비교.html"
KIT=OUT/"OMNIS_수정안비교_Windows-x64.zip"
TEMPLATE=PART.with_name("수정안.html")
SCRIPT=PART.with_name("수정안.ps1")
SCRIPTS=[ROOT/"src/tools"/f for f in ("alternative_review.py","public_review.py","omnis_values.py")]
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0수정안.ps1"
if errorlevel 1 echo PowerShell 7.3 이상과 압축 해제 여부, 원본을 확인해 주세요.
pause
"""
GUIDE="""옴니스 2-3-1-146　|　어떤 입력이 수정안들을 구별할까?

압축을 새 폴더에 모두 풀고 OMNIS_수정안비교.html을 열면 세 예제의 실행 결과가 보입니다.
각 예제에서 A와 B를 바꾸며 원본과 비교하세요. ‘선별’은 어느 수정안이 옳다는 뜻이 아닙니다.

실제 계산을 반복하려면 Windows x64와 PowerShell 7.3 이상이 필요합니다.
수정안.cmd를 실행하면 새 검토 폴더에 각 사본을 만들고 고정 ID, 판본, 변경 범위와 예시를 검증합니다.
실패하면 일부 사본이 검토 폴더 안에 남을 수 있습니다. 검산 완료 문구를 확인하세요.
실습에는 네트워크, 모델, Python이 필요하지 않습니다.

갈림.omni는 작은 표의 최소 입력을 찾는 함수와 큰 표의 모든 차이를 보존하는 함수를 함께 담습니다.
다른 프로젝트용 Python 연결 코드는 도구 폴더에 있습니다. 입력 경로와 권한은 호스트가 지정합니다.
사본의 이름에 붙은 번호는 화면의 선택 목록에서 원본을 제외하고 센 순서입니다.
"""

def render():
    html=TEMPLATE.read_text("utf8")
    assert html.count("/*EVIDENCE*/null")==1
    return html.replace("/*EVIDENCE*/null",tool.encoded(read(ITEMS)).replace("<","\\u003c")).encode()

def archive(record=False):
    docs=[EXE,LIB,RULE,VIEW,ITEMS,SCRIPT,SOURCE,ROOT/"src/trace/식당요금.omni",ROOT/"src/tools/묶음검산.omni"]
    for p in (SHOP,ROOM,STATE):docs.extend([p,p.with_suffix(".examples")])
    files={p.name:p.read_bytes() for p in docs}
    files.update({"도구/"+p.name:p.read_bytes() for p in SCRIPTS})
    files["먼저읽기.txt"]=GUIDE.encode()
    files["수정안.cmd"]=CMD.replace("\n","\r\n").encode()
    if record and not KIT.exists():
        with ZipFile(KIT,"x",compression=ZIP_DEFLATED) as z:
            for k,v in sorted(files.items()):z.writestr(ZipInfo(k),v,compress_type=ZIP_DEFLATED)
    with ZipFile(KIT) as z:
        assert sorted(z.namelist())==sorted(files) and z.testzip() is None
        assert all(z.read(k)==v for k,v in files.items())
    return files

def check(record=False):
    if record and not VIEW.exists():VIEW.write_bytes(render())
    assert VIEW.read_bytes()==render()
    files=archive(record)
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="두 안 비교 ") as tmp:
        home=Path(tmp)
        with ZipFile(KIT) as z:z.extractall(home)
        def launch():
            return subprocess.run(["pwsh.exe","-NoProfile","-NonInteractive","-File",home/SCRIPT.name],
                              cwd=home,capture_output=True,timeout=180)
        proc=launch()
        assert not proc.returncode and not proc.stderr,(proc.stderr.decode()[-850:],proc.stdout.decode()[:180])
        assert "검산 완료 · 원본 3개, 수정안 13개" in proc.stdout.decode()
        folder,=home.glob("검토-*")
        copies=list(folder.glob("*.ons"))
        assert len(copies)==13
        for k,d in read(ITEMS).items():
            for n,col in enumerate(d["report"]["columns"][1:],1):
                assert read(folder/f"{k}-{n}.ons")["revision"]==col["revision"]
        assert all((home/k).read_bytes()==v for k,v in files.items())
        changed=home/"검산.examples"
        changed.write_bytes(changed.read_bytes()+b" ")
        refused=launch()
        assert refused.returncode and "E_EVIDENCE_FILE" in refused.stderr.decode() and len(list(home.glob("검토-*")))==1
    return dict(kit=digest(KIT),view=digest(VIEW),library=digest(LIB),copies=13,items=len(files),tampered="E_EVIDENCE_FILE")

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    result=check(record)
    proof=OUT/"kit.json"
    if record and not proof.exists():seal(proof,result)
    assert read(proof)==result
    print("PASS",result)
