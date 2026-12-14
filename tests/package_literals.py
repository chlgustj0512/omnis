"""Check packaged, offline Windows examples with a fresh extraction and both runtime versions."""
from trial_literals import *
import package_actions as native
import package_clarify as prior
import package_targets as targets
import package_menu as menus
from check_literals import BOOK
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import subprocess
PAGE=OUT/"OMNIS_계산식수정.html"
ARCHIVE=OUT/"OMNIS_계산식수정_Windows-x64.zip"
COPY=EXE
GUIDE=OUT/"먼저읽기.txt"
def steps():
    return ["$link = @('요금/program.omni','--lock','요금/omnis.lock')",
            "$link += @('--library','요금/unit1.ons','--library','요금/unit2.ons')",
            "$v = ./omnis.exe literals @link --context 1 128 | ConvertFrom-Json",
            "$v.rows | Format-Table site,alias,function,values,paths",
            "$edit = @('--session',$v.session,'--set','2','3','6','--at','2')",
            "$p = ./omnis.exe preview-literals @link @edit | ConvertFrom-Json",
            "$p.changes | Format-Table alias,function,literalPath,old,new",
            "./omnis.exe save-literals @link @edit --expect $p.ticket --out 계산본",
            "./omnis.exe run 계산본/program.obc 앱::비교 --arg 8",
            "./omnis.exe run 계산본/program.obc 앱::비교 --arg 7"]
def verify_steps():
    return ["$check = @('--lock','계산본/omnis.lock')",
            "foreach ($f in Get-ChildItem 계산본/*.ons) { $check += @('--library',$f.FullName) }",
            "./omnis.exe go 요금검산.omni 검산::수정후 @check"]
def guide():
    def block(a,b):return "\n".join("    "+v for v in steps()[a:b])
    return ("""20. 한 식에 같은 수가 두 번 있을 때   |   OMNIS_계산식수정.html을 열어 보세요.

예약과 연습은 각각 같은 계산식을 사용합니다. 인원이 8명 이상이면 인원 × 3 + 3입니다.
예약 때 더하는 기본료 3만 6으로 올립니다. 1인당 단가는 그대로입니다.
동봉한 요금 예제 전용입니다. 압축을 푼 폴더에서 PowerShell 7.3 이상으로 실행합니다.
이 실습에는 Python이나 모델 서비스가 필요 없습니다.

A. 연결된 문장과 숫자의 위치를 봅니다.
"""+block(0,4)+"""

이 예제에서 2번 문장은 판매의 가격 함수 안에 있고 정수가 두 개입니다.
첫 3은 곱셈의 오른쪽($.L.R), 뒤의 3은 덧셈의 오른쪽($.R)에 있습니다.
이 번호는 이 조회 결과에서만 유효합니다. 다른 프로젝트에서는 먼저 다시 조회하세요.

B. 두 번째 정수만 골라 미리 봅니다.
"""+block(4,7)+"""

판매, 가격, $.R, 3, 6이 보이는지 확인하세요. --set은 새 값을, --add는 더할 양을 받습니다.
--at은 그 문장 안에서 1부터 세는 정수 순번입니다. 처음 두 줄은 저장하지 않습니다.

C. 계획을 확인했다면 새 폴더에 사본을 만들고 두 입력을 실행합니다.
"""+block(7,10)+"""

8명일 때 [30, 27], 7명일 때 [18, 18]입니다. 앞은 예약, 뒤는 연습입니다.
계산본 폴더가 이미 있다면 다른 이름을 지정하고 아래 두 줄의 폴더명도 바꾸세요.
원래 요금 폴더는 그대로입니다. 사본에는 앱 원문, 잠금, 새 꾸러미와 실행 파일이 있습니다.
꾸러미의 원래 .omni 파일은 비교용이며 수정되는 원본은 .ons에서 읽은 구조입니다.

D. 결과를 자동으로 검산합니다.
"""+ "\n".join("    "+x for x in verify_steps())+"""

성공(8)은 여덟 인원수에서 예약과 연습 요금이 모두 기대한 대로 나왔다는 뜻입니다.
다르면 실패한 첫 사례의 용도, 인원, 예상과 실제 금액이 표시됩니다. 검산 파일에
직접 적은 여덟 가지 사례만 검사합니다. 변경 범위는 앞의 계획에서 따로 확인하세요.

E. 필요한 문장만 더 보기
    ./omnis.exe literals @link --session $v.session --read 2 1 2

해당 정수와 경로, 문장 전체의 정규 식을 표시합니다. 첫 행은 1부터 시작합니다.
--context에서 moreSites가 참이면 --session과 다음 첫 행 번호로 이어서 조회하세요.
moreValues가 참이면 --read의 시작 번호를 바꿔 다시 읽으세요. 원문과 식에는 개인정보나
텍스트가 포함될 수 있습니다. 공개해도 되는 자료만 모델에 전달하세요.

개발자용 미리보기 도구 omnis_literals.py는 17절의 --stdio 또는 --local-model을 받습니다.
--inline을 추가하면 첫 목록에 식도 함께 표시합니다. 한 번에 128문장, 문장당 128개를
넘으면 멈춥니다. 실행 결과와 사용자 의도를 보장하지 않습니다. AI 도구 자체는 저장하지
않습니다. 이전 19절의 질문 도구는 정수 목록용으로 따로 제공됩니다.

""").encode()+prior.guide()
def sources():
    paths=prior.sources()
    paths.update({p.name:p for p in (GUIDE,COPY,PAGE,OUT/"omnis_review.py",OUT/"omnis_literals.py",OUT/"요금검산.omni",OUT/"Review-OmnisItems.ps1")})
    for p in BOOK.iterdir():paths["요금/"+p.name]=p
    assert len(paths)==126
    return paths

def shell(root,lines):
    script="$ErrorActionPreference='Stop'\n"+'\n'.join(lines)+"\nif ($LASTEXITCODE) { throw 'example failed' }"
    p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",script],cwd=root,capture_output=True,timeout=120)
    assert not p.returncode and not p.stderr,(p.stderr,p.stdout[:320])
    return [json.loads(x)for x in p.stdout.splitlines()if x.startswith((b"{",b"["))]

def inspect(w):
    paths=sources()
    assert GUIDE.read_bytes()==guide()and digest(EXE)==digest(ROOT/"build/literals/omnis.exe")
    # Sections 17-19 were released with a shared, older exe. Replay their
    # actual examples against this new one, retaining the old expected outputs.
    with patch.multiple(native,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,sources=lambda:paths):
        r=native.inspect(w)
    root=w/"처음 사용"
    previous=menus.get("controls")
    assert shell(root,menus.steps())==[i["menu"]for i in previous["examples"][:3]]+[previous["stdio"]]
    scope=targets.get("scope")
    assert shell(root,targets.steps())==[scope["contract"][k]for k in ("all","protected","unique","preview")]+[scope["selector"]["demo"]]
    cli=prior.get("controls")["cli"]
    assert shell(root,prior.steps())==[cli["question"],*cli["options"]]
    rows=shell(root,steps()+["./omnis.exe literals @link --session $v.session --read 2 1 2"])
    demo=get("proof")["demo"]
    assert rows[:3]==[demo["plans"][1]["plan"],[30,27],[18,18]]
    assert rows[3]["row"]["paths"]==["$.L.R","$.R"]and rows[3]["session"]==demo["context"]["session"]
    cmd="\n".join(verify_steps())
    output=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",cmd],
                          capture_output=True,cwd=root,timeout=60)
    assert not output.returncode and not output.stderr and output.stdout.decode().strip()=="성공(8)",output
    image=root/"계산본/program.obc"
    assert digest(image)==rows[0]["imageSha256"]
    assert json.loads(checked(BEFORE,"run",image,"앱::비교","--arg","8").stdout)==[30,27]
    assert all(digest(root/k)==digest(p)for k,p in paths.items())
    return dict(r,literalSteps=len(steps()),checks=len(verify_steps()),earlierExercises=[len(s.steps())for s in (menus,targets,prior)],
                literalImage=digest(image),values=rows[1:3])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(sources().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"],r["literalSteps"])
