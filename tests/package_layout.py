"""Validate the actual distributed archive and every example in the guide."""
from test_layout import (ROOT,OUT,EXE,checked,get,save,Path,shutil,patch,tempfile,digest,calls,json,sys)
from check_layout_map import PAGE
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import package_portable as pkg

COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
ARCHIVE=OUT/"OMNIS_실행배치_Windows-x64.zip"
WHY="9856e635-03a5-45f6-97b9-63ec1a184d30"
LAYOUT="layout 시작.omni --lock 점수.lock --library 점수.ons"
COMMANDS=[LAYOUT,LAYOUT+" --summary",LAYOUT+" --why "+WHY,
          "build 시작.omni 예제.obc --lock 점수.lock --library 점수.ons --stats","run 예제.obc"]
def guide():
    text=pkg.READ.read_text("utf8")
    assert text.count("46개")==1
    return (text.replace("46개","48개")+"""
5. 같은 이름을 가진 두 보너스
OMNIS_실행배치.html을 열면 아래 예제에서 확인한 결과를 눌러 볼 수 있습니다.
이 화면은 저장한 검사 결과를 사용합니다. 원문을 바꾼 경우 아래 명령으로 다시 확인하세요.

압축을 푼 폴더의 PowerShell에서 다음 세 줄을 각각 실행해 보세요.
전체 목록, 개수 요약, 경기 보너스를 포함한 이유가 차례로 나옵니다.
각 명령은 프로그램을 검사하고 실행용 파일의 구성을 계산합니다. 프로그램을 실행하거나 파일을 남기지 않습니다.

"""+'\n'.join("./omnis.exe "+x for x in COMMANDS[:3])+"""

마지막 두 줄은 실행용 파일 예제.obc를 만들고 실제 점수를 계산합니다.
이미 예제.obc가 있으면 두 줄 모두에서 아직 쓰지 않은 새 파일 이름으로 바꾸세요.

"""+'\n'.join("./omnis.exe "+x for x in COMMANDS[3:])+"""

선수의 10점에 경기 보너스 2점이 더해져 12가 나옵니다.
훈련 보너스 3점은 훈련 규칙을 가져오지 않아 이번 실행용 파일에서 빠집니다.
경기 보너스는 선언 5번에서 실행 3번으로 옮겨집니다. --why 뒤의 긴 고정 번호는 그대로입니다.
""").encode()

def files():
    with patch.object(pkg,"read",return_value={"stage":get("renew-positive")}):
        items=pkg.files()
    items.update({"omnis.exe":COPY,"먼저읽기.txt":GUIDE,"시작.omni":calls.START,
                  "점수.lock":calls.LOCK,"점수.ons":calls.LIB,PAGE.name:PAGE})
    assert len(items)==58 and sum(k.startswith("원문/") for k in items)==48
    return items

def inspect(w):
    assert GUIDE.read_bytes()==guide()
    with patch.multiple(pkg,EXE=EXE,COPY=COPY,get=get,ARCHIVE=ARCHIVE,files=files_proxy(files())):
        r=pkg.inspect(w)
    dest=w/"처음 사용"
    commands=[x.split() for x in (dest/GUIDE.name).read_text("utf8").splitlines() if x.startswith("./omnis.exe ")]
    assert commands==[["./omnis.exe",*line.split()] for line in COMMANDS]
    def snapshot():return {p.relative_to(dest):digest(p) for p in dest.rglob("*") if p.is_file()}
    before=snapshot()
    replies=[]
    for i,cmd in enumerate(commands):
        replies.append(json.loads(checked(dest/"omnis.exe",*cmd[1:],cwd=dest).stdout))
        if i<3:assert before==snapshot()
    data=get("trace")["league"]
    assert replies[0]==data["full"]
    assert replies[1]=={k:v for k,v in replies[0].items()if k!="functions"}
    assert replies[2]==dict(replies[1],target=WHY,path=data["selected"])
    assert all(replies[3][k]==v for k,v in data["stats"].items())
    assert replies[4]==12 and digest(dest/"예제.obc")==replies[0]["artifactSha256"]
    assert snapshot()=={**before,Path("예제.obc"):replies[0]["artifactSha256"]}
    return dict(r,extra=replies)

def files_proxy(items):
    return lambda:items

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not COPY.exists():shutil.copyfile(EXE,COPY)
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(files().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),len(r["replies"])+len(r["extra"]),r["numberPairs"],r["extra"][-1])
