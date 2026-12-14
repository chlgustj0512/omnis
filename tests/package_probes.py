"""Offline guide. Check the examples on a fresh Windows extraction."""
from trial_probes import *
from check_probes import GAME
import package_literals as prior
import check_probe_guard as guard
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess
GUIDE=OUT/"먼저읽기.txt"
PAGE=OUT/"OMNIS_저장전검산.html"
ARCHIVE=OUT/"OMNIS_저장전검산_Windows-x64.zip"

def steps():
    return ["$link = @('점수판/program.omni','--lock','점수판/omnis.lock')",
            "$link += @('--library','점수판/unit1.ons','--library','점수판/unit2.ons')",
            "$v = ./omnis.exe literals @link --context 1 128 | ConvertFrom-Json",
            "$v.rows | Format-Table site,alias,function,values,paths",
            "$e = @('--session',$v.session,'--set','2','5','9','--at','2')",
            "$a = @('--probe','판::표시','--arg','참','--arg','4','--arg','100')",
            "$a += @('--want','성공(확인(있음(129)))')",
            "$a += @('--probe','판::연습','--arg','4','--arg','100','--keep')",
            "$p = ./omnis.exe preview-literals @link @e @a | ConvertFrom-Json",
            "$p.probes | Format-Table entry,before,after,rule,pass",
            "./omnis.exe save-literals @link @e @a --expect $p.ticket --out 점수본",
            "./omnis.exe run 점수본/program.obc 판::표시 --arg 참 --arg 4 --arg 100"]
def guide():
    def block(a,b):return "\n".join("    "+v for v in steps()[a:b])
    return ("""21. 저장 전에 경기 점수와 연습 점수를 검산하기   |   OMNIS_저장전검산.html

퍼즐을 네 번 연속 맞히면 마지막에 보너스를 한 번 더합니다.
경기 보너스만 5점에서 9점으로 바꿉니다. 연습과 회당 점수는 유지합니다.
Windows 실습판을 푼 폴더에서 PowerShell 7.3 이상으로 실행하세요.
이 실습에 Python, 모델 서비스, 인터넷 연결은 필요 없습니다.

A. 이번 조회에서 경기 점수의 정수 위치를 확인합니다.
"""+block(0,4)+"""

경기 쪽 2번 문장의 식은 기본 + 연속 × 5 + 5입니다. 뒤의 5만 바꿉니다.
다른 프로젝트에서는 번호를 다시 확인하세요. 번호는 조회 판본에만 유효합니다.

B. 새 경기 점수를 지정하고 연습 점수는 그대로 두도록 설정합니다.
"""+block(4,8)+"""

--probe마다 함수 이름과 입력을 적습니다. --want는 변경 뒤 정확한 기대값,
--keep은 전후의 값과 상태 보존입니다. 둘 다 빼면 결과를 관찰만 합니다.

C. 예상이 맞는지 확인합니다. 아직 저장하지 않습니다.
"""+block(8,10)+"""

표시는 성공(확인(있음(125)))에서 성공(확인(있음(129)))으로 바뀝니다.
연습은 125를 유지합니다. 두 행의 pass가 모두 True일 때 다음 단계로 가세요.
수정이 틀렸다면 $e를 다시 만들고 C부터 반복하세요. 검토 지문은 입력, 조건,
실행 결과와 제안을 함께 묶습니다. 검산을 지우고 같은 지문을 쓸 수 없습니다.

D. 확인한 사본만 새 폴더에 저장합니다.
"""+block(10,12)+"""

기존 점수본 폴더는 덮어쓰지 않습니다. 원본 점수판 폴더도 수정하지 않습니다.
추가로 판::표시 첫 입력을 거짓, 논리.모름으로 바꿔 보세요. 기록이 없는 경우와
판정을 기다리는 경우를 구분합니다. 두 번째 입력을 -1로 바꾸면 실패를 돌려줍니다.

개발자용   |   AI 제안에는 같은 폴더의 omnis_checked.py를 사용하세요.
17절의 --stdio 또는 --local-model과 같은 옵션을 지원합니다. 요금 예제에서는
--run-examples를 명시하면 식에서 읽은 기준 전후의 실제 값을 표시합니다.
이 자동 선택은 정수 한 개로 호출할 수 있는 단일 대상별 공개 함수에 한정합니다.
여러 입력이 있는 점수판에는 위의 검산 명령을 사용하세요. 원문과 실제 실행 결과를
모델이 볼 수 있습니다. 질문하면 즉시 멈춥니다. 확정해도 사본을 저장하지 않습니다.
omnis_probes.py는 비교용으로 보존한 실험 코드이며 공개 진입점은 omnis_checked.py입니다.

""").encode()+prior.guide()

def sources():
    items=prior.sources()
    items.update({p.name:p for p in [EXE,PAGE,GUIDE,OUT/"omnis_probes.py",OUT/"omnis_checked.py"]})
    for p in GAME.iterdir():items["점수판/"+p.name]=p
    assert len(items)==135,len(items)
    return items

def exercise(root):
    def invoke(lines):
        script="$ErrorActionPreference='Stop'\n"+"\n".join(lines)+"\nif ($LASTEXITCODE) {throw 'example failed'}"
        result=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True,timeout=80)
        assert not result.returncode and not result.stderr,(result.stderr,result.stdout[:350])
        return result.stdout.decode().splitlines()
    rows=invoke(steps())
    assert rows[-1]=="성공(확인(있음(129)))",rows[-1]
    receipt,=[json.loads(line)for line in rows if line.startswith("{")]
    assert receipt["checksPassed"]and receipt["imageSha256"]==digest(root/"점수본/program.obc")
    assert receipt["probes"]==get("proof")["game"]["plan"]["probes"][4:6]
    assert digest(root/"점수본/omnis.lock")==receipt["nextLockSha256"]
    assert checked(BEFORE,"run",root/"점수본/program.obc","판::연습","--arg","4","--arg","100").stdout.strip()==b"125"
    return dict(commands=steps(),receipt=receipt)

def inspect(w):
    items=sources()
    assert GUIDE.read_bytes()==guide()and digest(EXE)==digest(ROOT/"build/probes/omnis.exe")
    native=prior.native
    with patch.multiple(native,EXE=EXE,ARCHIVE=ARCHIVE,COPY=EXE,GUIDE=GUIDE,guide=guide,sources=lambda:items):
        r=native.inspect(w)
    root=w/"처음 사용"
    shell=prior.shell
    menus=prior.menus;targets=prior.targets;clarify=prior.prior
    expected=menus.get("controls")
    assert shell(root,menus.steps())==[i["menu"]for i in expected["examples"][:3]]+[expected["stdio"]]
    scope=targets.get("scope")
    assert shell(root,targets.steps())==[scope["contract"][k]for k in ("all","protected","unique","preview")]+[scope["selector"]["demo"]]
    cli=clarify.get("controls")["cli"]
    assert shell(root,clarify.steps())==[cli["question"],*cli["options"]]
    assert shell(root,prior.steps())==[last.get("proof")["demo"]["plans"][1]["plan"],[30,27],[18,18]]
    result=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command","\n".join(prior.verify_steps())],
                      capture_output=True,cwd=root,timeout=60)
    assert not result.returncode and not result.stderr and result.stdout.decode().strip()=="성공(8)"
    demo=exercise(root)
    assert guard.direct(root)==get("guard")["cli"]
    assert all(digest(root/f)==digest(p) for f,p in items.items())
    return dict(r,examples=demo)
def make():
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"],len(r["examples"]["commands"]))
