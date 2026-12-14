"""Test the exact kit as distributed on a read-only, independent project."""
from map_choices import *
import check_motion_units as motion
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
PDF=ROOT/"output/pdf/OMNIS_후보대조_0.23-dev.pdf"
ZIP=OUT/"OMNIS_후보대조_Windows-x64.zip"
GUIDE=OUT/"먼저읽기.txt"
LINK="./omnis.exe project-units 실습/program.omni --lock 실습/omnis.lock --library 실습/unit0.ons --library 실습/unit1.ons --app 실습/app.units --check 실습/unit1.units --check 실습/unit0.units"
SAMPLE="./omnis.exe run 후보판정.obc 후보::승인 --arg 2 --arg 0 --arg 2 --arg 2 --arg '[1,2,3,4]'"
MOTION=LINK.replace("실습/","이동/")
MOTION_RUN="./omnis.exe go 이동/program.omni 장면::이동 --lock 이동/omnis.lock --library 이동/unit0.ons --library 이동/unit1.ons --arg 2 --arg 3 --arg 1"
CONFLICT=SAMPLE.replace("2 --arg 0","2 --arg 3")
CASES=[(DEV[0],"첫째"),(DEV[1],"고정"),(DEV[2],"곱"),("급속은 차량당 말고 시간당 27원에서 33원으로 바꿔 줘.","ask-basis")]
def demo(q):
    return "python -X utf8 -B omnis_choices.py 실습 '"+q+"'"
def guide():
    return ("""옴니스 0.23 개발판 · 앱과 모듈의 수량 대조
Windows x64에서 압축을 풀고 PowerShell 7.3 이상으로 실행합니다.
모델이나 인터넷이 필요하지 않습니다. 아래 명령은 프로젝트를 바꾸지 않습니다.

1. OMNIS_후보대조.html을 열고 입력을 바꿔 보세요.
화면의 ‘대당’은 프로젝트에 따라 첫째 입력이 되기도 하고 둘째 입력이 되기도 합니다.
표 아래에서 문장을 열면 실제 응답과 비용도 볼 수 있습니다.

2. 실습 폴더에서는 급속과 완속에서 차량 수, 대기 시간을 사용합니다.
아래 한 줄로 앱과 두 모듈의 단위표를 확인합니다. 이 단계에는 Python이 필요 없습니다.

"""+LINK+""" | ConvertFrom-Json | Select-Object -ExpandProperty documents | Format-Table package,inferred

첫 줄은 앱입니다. inferred는 물음표로 둔 단위를 계산으로 알아낸 개수입니다.
이름과 순서가 다른 입력도 실제로 어느 선언에 연결됐는지 대조합니다.

3. 옴니스로 작성한 후보 판정기를 실행합니다. 차례로 단위표, 기존 규칙, 원문, 제안의 판단과 허용 목록입니다.
0은 단서 없음, 1은 한 번, 2와 3은 첫째와 둘째 입력, 4는 곱입니다.

"""+SAMPLE+"\n"+CONFLICT+"""

첫 명령은 [2]를 반환합니다. 다음 명령에서는 단위표와 기존 규칙이 달라 []로 거절합니다.
이 단계의 통과만으로 실제 저장이 허용되지는 않습니다.

4. 전체 요청을 확인하려면 Python 3.11 이상에서 한 줄씩 실행합니다.

"""+"\n".join(demo(q)for q,_ in CASES)+"""

원본을 유지하며 사용처, 단위와 후보 계산을 대조하고 예상 변화를 표시합니다.
마지막 요청은 조건이 서로 얽혀 있어 보류합니다. 이 실습판은 모델을 부르지 않습니다.
편집 예제에는 입력 두 개와 네 가지 변경 기준이 있습니다. 다른 프로그램을 자동 변환하는 도구는 아닙니다.

5. 단위 검사는 다른 계산에도 쓸 수 있습니다. 이동 폴더는 3초 동안 2m를 움직인 물체가 같은 속력으로
1초 동안 얼마나 움직이는지를 계산합니다. 첫 명령은 앱에서 두 모듈의 여섯 자리를 추론합니다.
마지막 명령은 옴니스에서 직접 실행합니다. 결과는 2/3입니다.

"""+MOTION+""" | ConvertFrom-Json | Select-Object -ExpandProperty documents | Format-Table package,inferred
"""+MOTION_RUN+"""
""").encode()
def files():
    items={p.name:p.read_bytes()for p in (EXE,IMAGE,ARBITER,PDF,PAGE,GUIDE,TOOLS/"후보판정.omni",TOOLS/"omnis_choices.py")}
    for name in ("omnis_intent.py","omnis_review_intent.py","omnis_alternatives.py","omnis_checked_alternatives.py","omnis_quantities.py"):
        items[name]=(TOOLS/name).read_bytes().split(b"\ndef main():")[0]+b"\n"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        folder=Path(d)/"demo"
        assert build(folder,example())["files"]==read(OUT/"checks.json")["controls"]["files"]
        for x in folder.iterdir():items["실습/"+x.name]=x.read_bytes()
        move=Path(d)/"motion"
        motion.create(move)
        assert signature(move)==read(OUT/"motion.json")["unchanged"]
        for x in move.iterdir():items["이동/"+x.name]=x.read_bytes()
    return items
def make():
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide()
    if not ZIP.exists():
        with ZipFile(ZIP,"x")as z:
            for name,b in sorted(files().items()):
                z.writestr(ZipInfo(name,(2026,12,13,0,0,0)),b,compress_type=ZIP_DEFLATED)
def inspect(w):
    assert GUIDE.read_bytes()==guide()
    expected=files();kit=w/"풀어 본 실습"
    with ZipFile(ZIP)as z:
        assert z.testzip()is None and len(z.namelist())==len(expected)
        assert all(z.read(k)==b for k,b in expected.items())
        z.extractall(kit)
    def fingerprint():
        return {p.relative_to(kit).as_posix():digest(p)for p in kit.rglob("*")if p.is_file()}
    before=fingerprint()
    def run(cmd):
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command","$ErrorActionPreference='Stop'\n"+cmd],
                         cwd=kit,capture_output=True,timeout=60)
        assert not p.returncode and not p.stderr,(p.returncode,p.stderr.decode())
        return p.stdout.decode().strip()
    assert json.loads(run(SAMPLE))==[2]and json.loads(run(CONFLICT))==[]
    doc=json.loads(run(LINK))["documents"]
    assert len(doc)==3 and doc[0]["inferred"]==4
    for q,expected_text in CASES:
        msg=run(demo(q))
        assert expected_text in msg and "읽기 전용"in msg,msg
    assert [d["inferred"]for d in json.loads(run(MOTION))["documents"]]==[0,3,3]
    assert run(MOTION_RUN)=="2/3"
    assert fingerprint()==before
    return dict(archive=digest(ZIP),entries=len(expected),guide=digest(GUIDE),
                examples=len(CASES),native=5,unchanged=True)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:data=inspect(Path(w))
    driver.sealed(OUT/"package.json",data)
    print(data)
