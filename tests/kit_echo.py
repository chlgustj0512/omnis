"""Build and actually run a standalone trace + Omnis selection + edited-copy kit."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from hashlib import sha256
import json,subprocess,sys
import native_echo as n
from native_echo import ROOT,OUT,read,digest,seal,EXE,LIB,MUSEUM,RULE
SRC=RULE.parent
TEMPLATE=SRC/"경로보기.html"
VIEW=OUT/"OMNIS_실행경로.html"
SCRIPT=SRC/"실행경로.ps1"
KIT=OUT/"OMNIS_실행경로_Windows-x64.zip"
DATA=OUT/"samples.json"
CMD="""@echo off
chcp 65001 >nul
pwsh.exe -NoLogo -NoProfile -File "%~dp0실행경로.ps1"
if errorlevel 1 echo PowerShell 7.3 이상과 압축 해제 여부를 확인해 주세요.
pause
"""
GUIDE="""옴니스 2-3-1-145    |    어느 문장에서 이 값을 읽었을까?

압축을 새 폴더에 풉니다. OMNIS_실행경로.html을 브라우저에서 열어 보세요.
기획전시 관람객이 있을 때만 실행된 문장 두 개에서 고정값을 읽은 문장은 하나입니다.
‘값과 실패’를 눌러 없음과 미확인, 실패를 처리하는 문장도 구별할 수 있습니다.

Windows x64와 PowerShell 7.3 이상에서 실행경로.cmd를 열면 내장 예제의 실제 코드가 실행됩니다.
원본과 분리된 새 폴더에 사본.ons와 실행기록.json, 전후비교.json을 만듭니다.
실행기록.json은 화면의 ‘기록 열기’로 다시 열 수 있습니다.
다른 프로젝트에 실습의 변경 조건을 적용하지 않습니다.

이 폴더에서 PowerShell로 옴니스 선별 함수를 직접 실행해 보는 예입니다.

.\\omnis.exe run .\\경로.obc 경로::선별 --arg '["제외","포함","무관"]' --arg '[[1],[2],[1,2],[2,3],[]]'

답은 성공([2, 4])입니다. 두 번째 예시가 들어 있고 첫 번째 예시가 빠진 행의 번호입니다.
"""
def samples():
    def block(p,doc,flags,prompt):
        def table(lang):
            text=n.run("show",p,"--lang",lang).decode().splitlines()
            code={r.split(" ",1)[0]:r for r in text if r.strip()}
            return {s["id"]:code[s["path"]] for s in doc["trace"]["statements"]}
        assert len(flags)==len(doc["results"])
        return dict(doc=doc,lines={k:table(k) for k in ("ko","en","both")},flags=flags,prompt=prompt)
    museum=block(MUSEUM,n.sample(),[2,2,2,1,2,1],"기획전시에 사람이 있을 때만 500원을 받으려면 어느 0을 바꿔야 할까요? 아래에서 ‘고정값’을 체크해 보세요.")
    variants=block(OUT/"검산.ons",n.checked(OUT/"검산.ons",OUT/"검산.examples"),[2,2,1,2,0,0,0,0],"확인한 빈 값과 아직 모르는 값은 다릅니다. 3번의 ‘미확인’을 돌려준 문장을 찾아보세요.")
    return dict(exhibit=museum,state=variants)

def render():
    text=TEMPLATE.read_text("utf8")
    assert text.count("/*TRACE_DATA*/null")==1
    return text.replace("/*TRACE_DATA*/null",json.dumps(read(DATA),ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")).encode()

def archive(record):
    files={p.name:p.read_bytes() for p in (EXE,LIB,RULE,VIEW,SCRIPT,MUSEUM,MUSEUM.with_suffix(".examples"),OUT/"검산.ons",OUT/"검산.examples",n.BOOK)}
    files["실행경로.cmd"]=CMD.replace("\n","\r\n").encode()
    files["먼저읽기.txt"]=GUIDE.encode("utf-8-sig")
    if record and not KIT.exists():
        with ZipFile(KIT,"x") as z:
            for k,v in sorted(files.items()):z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),v,compress_type=ZIP_DEFLATED)
    with ZipFile(KIT) as z:
        assert sorted(z.namelist())==sorted(files) and z.testzip() is None
        assert all(z.read(k)==v for k,v in files.items())

def execute(home):
    def launch():
        return subprocess.run(["pwsh.exe","-NoProfile","-NonInteractive","-File",home/SCRIPT.name],
                              cwd=home,capture_output=True,timeout=80)
    result=launch()
    assert not result.returncode and not result.stderr,(result.stderr.decode()[-900:],result.stdout.decode()[:150])
    assert "6개 확인 완료" in result.stdout.decode() and "특별::기본요금" in result.stdout.decode()
    folder,=[d for d in home.iterdir() if d.is_dir()]
    assert read(folder/"실행기록.json")==read(DATA)["exhibit"]["doc"]
    report=read(folder/"전후비교.json")
    assert report["changedCases"]==2 and [x["after"] for x in report["results"]]==["0","0","0","500","0","500"]
    p=folder/"사본.ons"
    assert report["afterRevision"]==read(p)["revision"]
    assert n.run("run",p,exe=home/"omnis.exe").decode().strip()=="[0, 500]"
    inputs=home/MUSEUM.with_suffix(".examples").name
    inputs.write_bytes(inputs.read_bytes()+b" ")
    refused=launch()
    assert refused.returncode and len(list(home.glob("실행경로-*")))==1
    assert digest(home/MUSEUM.name)==digest(MUSEUM)
    return dict(revision=report["afterRevision"],changes=report["changedCases"],original=digest(home/MUSEUM.name),rejectChangedInput=True)

def check(record=False):
    if record and not (OUT/"검산.ons").exists():n.variants(OUT)
    doc=samples()
    if record and not DATA.exists():seal(DATA,doc)
    assert doc==read(DATA)
    if record and not VIEW.exists():VIEW.write_bytes(render())
    assert VIEW.read_bytes()==render()
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="앱 확인 ") as td:
        work=Path(td)
        for p in (MUSEUM,MUSEUM.with_suffix(".examples"),SCRIPT,EXE,LIB):(work/p.name).write_bytes(p.read_bytes())
        expected=execute(work)
    archive(record)
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="경로 연습 ") as td:
        home=Path(td)
        with ZipFile(KIT) as z:z.extractall(home)
        assert execute(home)==expected
        assert n.run("run",home/LIB.name,"경로::선별","--arg",'["제외","포함","무관"]',"--arg",'[[1],[2],[1,2],[2,3],[]]',
                     exe=home/"omnis.exe").decode().strip()=="성공([2, 4])"
    return dict(**expected,kit=digest(KIT),view=digest(VIEW),native=digest(EXE))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    data=check(record);path=OUT/"kit.json"
    if record and not path.exists():seal(path,data)
    assert read(path)==data
    print("PASS",data)
