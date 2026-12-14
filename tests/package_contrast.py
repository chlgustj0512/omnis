"""Run the exact instructions out of a newly extracted, offline Windows kit."""
from map_contrast import *
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
PDF=ROOT/"output/pdf/OMNIS_계산예시_0.23-dev.pdf"
GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_계산예시_Windows-x64.zip"
DEMO=BASE/"0"
def guide():
    return """옴니스 0.23 개발판 · 어떤 입력을 써야 차이가 보일까?

1. 압축을 모두 푼 다음 OMNIS_계산예시.html을 여세요.
상자 하나를 하루 맡기면 네 방식 모두 10원입니다. 상자 두 개를 하루, 상자 한 개를 사흘
맡기는 예시를 각각 선택해 보세요. 아래쪽에는 실제 AI의 요청별 응답과 비용을 담았습니다.
오프라인 화면과 두 쪽 PDF만 보셔도 됩니다.

2. 계산기를 직접 실행해 보려면 압축을 푼 폴더에서 PowerShell 7.3 이상으로 실행하세요.
Windows x64용 단일 실행 파일입니다. 이 부분은 Python이나 모델이 필요 없습니다.

./omnis.exe build 계산비교.omni 비교.obc
./omnis.exe contrast 비교.obc --fn 보관::시작비 --fn 보관::상자당 --fn 보관::하루당 --fn 보관::상자하루당 --case --arg 1 --arg 1 --case --arg 2 --arg 1 --case --arg 1 --arg 3

selected는 [2,3]입니다. 첫 번째 예시가 없어도 나머지 둘로 네 계산법을 구별할 수 있습니다.
unresolved가 비어 있지 않다면 그 함수 쌍은 이번 입력들로 구별할 수 없었습니다.
함수와 입력은 전달한 순서대로 1부터 셉니다. 이미 있는 파일에는 덮어쓰지 않습니다.

3. 없음, 미확인, 실패, 숫자 0을 구별하는 예시입니다.

./omnis.exe build 상태구별.omni 상태.obc
./omnis.exe contrast 상태.obc --fn 확인표::비어있음 --fn 확인표::대기 --fn 확인표::연결오류 --fn 확인표::영점 --case --arg 참 --case --arg 거짓

두 번째 입력에서 네 상태의 차이를 확인할 수 있습니다.

4. 프로젝트의 목표 함수로 계산한 예시를 보려면 Python 3.11 이상에서 실행하세요.

python -X utf8 -B omnis_examples.py 실습

자동 등록된 실습 프로젝트의 단가를 1 올리는 네 방법을 보여 줍니다. 모델을 호출하거나 사본을
저장하지 않습니다. 결과의 원문이 필요하면 마지막에 --json을 붙이세요.
구별입력.omni는 내장한 선택 알고리즘의 옴니스 소스입니다. 판정 범위는 주어진 입력으로 한정합니다.
""".encode()
def files():
    prior=t.OUT/"OMNIS_원문위치_Windows-x64.zip"
    assert digest(prior)==read(PREV)["archive"]
    with ZipFile(prior) as z:
        result={k:z.read(k) for k in z.namelist() if k.endswith(".py") and "/" not in k}
    for f in (EXE,checks.KERNEL,checks.ENGINE,checks.DEMO,checks.STATES,TOOLS/"omnis_examples.py",PDF,PAGE,GUIDE):
        result[f.name]=f.read_bytes()
    for f in DEMO.iterdir():
        if f.is_file():result["실습/"+f.name]=f.read_bytes()
    return result
def pack():
    GUIDE.write_bytes(guide())
    with ZipFile(ZIP,"w") as z:
        for name,b in sorted(files().items()):
            z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),b,compress_type=ZIP_DEFLATED)
def inspect(w):
    contents=files();dest=w/"시험 폴더"
    with ZipFile(ZIP)as z:
        assert z.testzip() is None and len(z.namelist())==len(contents)
        assert all(z.read(k)==b for k,b in contents.items())
        z.extractall(dest)
    initial=signature(dest/"실습")
    def execute(cmd):
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",
            "$ErrorActionPreference='Stop'\n"+cmd],cwd=dest,capture_output=True,timeout=120)
        assert not p.returncode and not p.stderr,(p.returncode,p.stderr.decode(),p.stdout.decode()[-350:])
        return p.stdout.decode().strip()
    commands=[s for s in guide().decode().splitlines() if s.startswith(("./","python "))]
    assert len(commands)==5
    expected=read(OUT/"checks.json")
    for k,key in enumerate(("demos","states")):
        execute(commands[2*k])
        assert json.loads(execute(commands[2*k+1]))==expected[key]
    s=execute(commands[4])
    assert "봉지수 2" in s and "납품횟수 3" in s
    info=json.loads(execute(commands[4]+" --json"))
    assert info["evidence"]["selected"]==[2,3] and info["evidence"]["unresolved"]==[]
    assert signature(dest/"실습")==initial
    return dict(archive=digest(ZIP),entries=len(contents),guide=digest(GUIDE),commandCount=len(commands),
                unchanged=True,compiler=digest(dest/"omnis.exe"),examples=info["evidence"]["imageSha256"])
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:pack()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=inspect(Path(d))
    driver.sealed(OUT/"package.json",result);print(result)
