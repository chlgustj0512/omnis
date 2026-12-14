"""Ship the checked implementation and a network-free practice project."""
from map_phrases import *
from check_batch import BATCH,DEST,DEMO
from check_phrases import DEV
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
PDF=ROOT/"output/pdf/OMNIS_원문대조_0.23-dev.pdf"
GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_원문대조_Windows-x64.zip"
BATCH_CMD="./omnis.exe run-many 묶음검산.obc --case 검산::판독 --arg 거짓 --arg 0 --case 검산::판독 --arg 논리.모름 --arg 0 --case 검산::판독 --arg 참 --arg -1 --case 검산::삼등분 --arg 2/7"
def lines():
    return ["$q = '"+DEV+"'",
        "$r = python -X utf8 -B omnis_phrases.py 실습 $q --json | ConvertFrom-Json",
        "$r.review.plan.changes | Format-Table alias,function,literalPath,old,new",
        "$r.review.contract.cases | Format-Table entry,args,before,goal",
        "python -X utf8 -B omnis_phrases.py 실습 $q --expect $r.proof.key --out 사본",
        "./omnis.exe run-many 사본/program.obc --case 앱::등반계산 --arg 2 --arg 3 --case 앱::하산계산 --arg 2 --arg 3"]
def guide():
    return ("""옴니스 0.23 개발판 · 같은 요청에서 실제 AI와 규칙 대조하기
Windows x64용 압축을 푼 다음 아래에서 원하는 부분만 확인하면 됩니다.

1. OMNIS_원문대조.html을 열고 과제와 모델을 선택합니다. 결과 아래에서 요청을 누르면
당시에 받은 모델 응답을 볼 수 있습니다. 재생 화면과 동봉 실습은 외부 통신을 하지 않습니다.
모델 파일은 포함하지 않습니다. 실습은 모델 없이 확장한 규칙으로 진행합니다.

2. 묶음 실행을 확인하려면 PowerShell 7.3 이상에서 아래 두 줄을 실행합니다.
첫째 줄은 예제를 새 실행 파일로 만듭니다. 같은 파일이 이미 있으면 두 번째 줄만 실행합니다.

./omnis.exe build 묶음검산.omni 묶음검산.obc
"""+BATCH_CMD+""" | ConvertFrom-Json | Select-Object -ExpandProperty results | Format-Table entry,value

앞의 세 결과에서 없음, 미확인, 실패가 다르게 나타납니다. 마지막 결과는 정확한 분수 2/21입니다.
run-many는 자원·작업을 쓰지 않는 실행 파일을 한 번 읽어 요청 순서대로 검산합니다.
입력이 잘못되면 중간 결과를 내보내지 않습니다. 한 번에 최대 128건입니다.

3. 자연어 편집은 Python 3.11 이상이 필요합니다. 별도 패키지는 필요 없습니다.
실습의 등반과 하산은 출발점에서 모두 같은 계산을 사용합니다.
한 줄씩 실행한 뒤 표에서 사용처와 바뀌는 값을 확인하세요.
다섯 번째 줄은 원한 변경과 일치할 때만 실행합니다. 기존 폴더를 덮어쓰지 않습니다.

"""+"\n".join(lines())+"""

마지막 결과의 value는 차례로 366과 358입니다. 사본에서는 등반의 구간당 값만
27m에서 31m로 변했습니다. 하산은 유지됩니다. 원본은 그대로 남습니다.
사본에 이어서 바꾸려면 아래 명령으로 두 번째 검토를 할 수 있습니다.

python -X utf8 -B omnis_phrases.py 사본 '등반은 구간당 31m에서 35m로 올려 줘.'

실습의 꾸러미 원문은 참고 자료입니다. 편집 사본에는 실제 정규 꾸러미와 연결표, 단위표,
이름표, 검산 목표, 허용 위치와 실행 파일을 저장합니다. 임의의 다른 파일은 복사하지 않습니다.
이번 비교에서 쓰인 실행기는 직전 개발판입니다. 이 압축에는 별도 검증한 run-many 추가판이 있습니다.
""").encode()
def files():
    data={f.name:f.read_bytes() for f in (BATCH,READER,DEMO,IMAGE,OUT/"후보판정.obc",TOOLS/"구절검사.omni",
        TOOLS/"후보판정.omni",TOOLS/"omnis_phrases.py",PDF,PAGE,GUIDE)}
    for part in ("successor","choices","quantities","intent","review_intent","alternatives","checked_alternatives"):
        f=TOOLS/("omnis_"+part+".py")
        data[f.name]=f.read_bytes().split(b"\ndef main():")[0]+b"\n"
    helper=(TOOLS/"omnis_rebind.py").read_bytes().split(b"\ndef only_change(",1)[1].split(b"\ndef native_text(",1)[0]
    data["omnis_rebind.py"]=(b"from copy import deepcopy\nfrom omnis_intent import wire\n"
        b"def require(ok,code):\n    if not ok:raise ValueError(code)\n\ndef only_change("+helper)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        folder=Path(d)/"demo"
        assert old.example(folder)["files"]==read(OUT/"checks.json")["files"]
        for p in folder.iterdir():data["실습/"+p.name]=p.read_bytes()
    return data
def pack():
    GUIDE.write_bytes(guide())
    with ZipFile(ZIP,"w") as z:
        for name,b in sorted(files().items()):
            z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),b,compress_type=ZIP_DEFLATED)
def inspect(w):
    assert GUIDE.read_bytes()==guide()
    contents=files()
    kit=w/"연습 폴더"
    with ZipFile(ZIP)as z:
        assert z.testzip() is None and len(z.namelist())==len(contents)
        assert all(z.read(k)==b for k,b in contents.items())
        z.extractall(kit)
    before=signature(kit/"실습")
    def execute(cmd):
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command","$ErrorActionPreference='Stop'\n"+cmd],
                         cwd=kit,capture_output=True,timeout=120)
        assert not p.returncode and not p.stderr,(p.returncode,p.stderr.decode(),p.stdout.decode()[-360:])
        return p.stdout.decode().strip()
    execute("./omnis.exe build 묶음검산.omni 묶음검산.obc")
    results=json.loads(execute(BATCH_CMD))["results"]
    assert [x["value"]for x in results]==['성공(확인(없음))','성공(미확인("대기"))','실패("범위 밖")','2/21']
    msg=execute("\n".join(lines()[:-1]))
    assert "새 사본" not in msg and "저장한 사본" in msg and "앱::하산계산" in msg and "앱::등반계산" in msg
    assert read(kit/"사본"/"quantities.json")["session"]==read(OUT/"checks.json")["session"]
    values=[x["value"] for x in json.loads(execute(lines()[-1]))["results"]]
    assert values==["366","358"] and before==signature(kit/"실습")
    assert "검토값" in execute("python -X utf8 -B omnis_phrases.py 사본 '등반은 구간당 31m에서 35m로 올려 줘.'")
    return dict(archive=digest(ZIP),entries=len(contents),guide=digest(GUIDE),outputs=values,
                unchanged=True,compiler=digest(kit/"omnis.exe"))
if __name__=="__main__":
    assert __debug__
    if "--build" in sys.argv:pack()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=inspect(Path(d))
    driver.sealed(OUT/"package.json",result);print(result)
