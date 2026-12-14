"""Extract the actual archive, run every guide command, and reproduce the linked builds."""
from test_operand import (ROOT,SOURCE,OUT,EXE,PRIOR,Path,get,save,checked,digest,patch,shutil,tempfile,sys,json)
from test_operand_view import SAMPLE
from operand_delta import SOURCE as HELPER
from check_operand_map import PAGE,COMMANDS
import package_instruction as old
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
ARCHIVE=OUT/"OMNIS_피연산자_Windows-x64.zip"
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
base_guide=old.guide
def guide():
    return (base_guide().decode().replace("원본 49개","원본 50개")+"""
7. 같은 줄의 덧셈과 부호 구별하기
OMNIS_한줄안의계산.html을 열어 색이 있는 기호를 눌러 보세요.
별나누기.omni를 직접 확인할 때는 PowerShell에서 아래 명령을 한 줄씩 실행하세요.
각 예제의 첫 줄은 실행 결과를 보여 줍니다. 두 번째 줄은 함수 안의 상수와 연산을 조회합니다.

"""+ "\n".join("& ./omnis.exe "+cmd for cmd in COMMANDS)+"""

순서대로 분수 9/4, 비트열 0b00101, 모름이 나옵니다.
rows의 한 줄은 [명령 번호, 위치 번호, 실제 줄, 결과 자료형 번호, 값 또는 기호, 입력 자료형 번호 목록]입니다.
마지막 목록이 비면 상수이고, 번호가 하나면 입력 한 개, 둘이면 두 개를 쓰는 연산입니다.
9/4를 구하는 예에서 14번 +는 숫자 하나에 붙은 부호이고, 10번과 15번 +는 덧셈입니다.
위치 번호는 sites에서, 자료형 번호는 types에서 확인합니다. 번호는 이 조회 안에서만 쓰세요.
자료를 주고받을 때는 판본과 고정 번호를 확인하세요. --operands는 실제 문자열도 출력합니다.
실행용 파일에 들어간 명령을 보여 주므로 모든 행이 실행됐다고 볼 수는 없습니다.
이 개발판의 실행기는 C 코드도 포함합니다. 원본 50개는 내장 프로그램을 다시 조립하는 데 씁니다.
AI 비교 화면은 미리 측정한 기록입니다. 사용자의 파일을 모델에 보내거나 고치지 않습니다.

8. 목록에서 값 하나만 바꾸기
아래는 계산 결과만 보여 줍니다. 원본 파일은 바뀌지 않습니다.
첫 줄은 1001이 한 곳뿐이어서 9090으로 바꿉니다. 다음 줄은 777이 두 곳이어서 멈춥니다.
마지막 줄은 사람이 세 번째 칸을 지정했고 그 칸 값이 777인 경우입니다.

& .\\omnis.exe go 정수한칸.omni
& .\\omnis.exe go 정수한칸.omni 한곳 --arg "[777,1001,777]" --arg 777 --arg 9090
& .\\omnis.exe go 정수한칸.omni 고른곳 --arg "[777,1001,777]" --arg 3 --arg 777 --arg 9090
""").encode()

def files():
    result=old.files()
    result.update({"omnis.exe":COPY,GUIDE.name:GUIDE,SAMPLE.name:SAMPLE,PAGE.name:PAGE,HELPER.name:HELPER})
    for k in get("renew-positive")["source"]:result["원문/"+k]=SOURCE/k
    assert len(result)==66 and sum(k.startswith("원문/")for k in result)==50
    return result
def inspect(w):
    sources=files()
    with patch.multiple(old,EXE=EXE,COPY=COPY,GUIDE=GUIDE,ARCHIVE=ARCHIVE,get=get,
                       guide=guide,files=lambda:sources):r=old.inspect(w)
    dest=w/"처음 사용"
    cmds=[s.split()for s in (dest/GUIDE.name).read_text("utf8").splitlines()if s.startswith("& ./omnis.exe ")]
    assert cmds==[["&","./omnis.exe",*s.split()]for s in COMMANDS]
    def state():return {p.relative_to(dest):digest(p) for p in dest.rglob("*") if p.is_file()}
    before=state()
    result=[]
    for j,(_,exe,*args)in enumerate(cmds):
        ans=checked(dest/"omnis.exe",*args,cwd=dest).stdout.decode().strip()
        result.append(json.loads(ans)if j%2 else ans)
    assert state()==before
    assert result[::2]==["9/4","0b00101","모름"]
    assert result[1::2]==[get("operand-view")["views"][name]for name in ("stars","lights","signal")]
    lists=[]
    for line in (dest/GUIDE.name).read_text("utf8").splitlines():
        if line.startswith("& .\\omnis.exe "):
            args=[part.strip('"')for part in line.split()[2:]]
            lists.append(checked(dest/"omnis.exe",*args,cwd=dest).stdout.decode().strip())
    assert lists==["성공([777, 9090, 777])",'실패("E_MULTIPLE")',"성공([777, 1001, 9090])"]
    assert state()==before
    return dict(r,operands=result,lists=lists)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not COPY.exists():shutil.copyfile(EXE,COPY)
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide()
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(files().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),sum(len(r[k])for k in ("replies","extra","operands","lists")),r["numberPairs"])
