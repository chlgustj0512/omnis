"""Rebuild and run each example in a fresh copy with a spaced, Korean path."""
from test_instruction import (OUT,EXE,get,save,ROOT,Path,checked,tempfile,patch,shutil,digest,json,sys,calls)
from test_instruction_links import SAMPLE
from check_instruction_map import PAGE,THREE,COMMANDS
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import package_portable as pkg
import package_layout as prev

ARCHIVE=OUT/"OMNIS_명령배치_Windows-x64.zip"
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
def guide():
    old=prev.guide().decode().replace("원본 48개","원본 49개")
    return (old+"""
6. 예선 두 경기와 결승 한 경기
OMNIS_세경기.html을 열고 경기마다 더하는 보너스를 바꿔 보세요.
옴니스가 미리 계산한 결과를 담았습니다. 화면에서 원문을 바꾸거나 프로그램을 실행하지 않습니다.

압축을 푼 폴더의 PowerShell에서 아래 명령을 한 줄씩 실행하면 같은 결과를 직접 확인할 수 있습니다.
첫 줄은 총점 39를 표시합니다. 두 번째 줄은 경기 계산을 부르는 세 곳을 알려 줍니다.
세 번째 줄은 보너스 3점인 꾸러미의 판본을 새점수.lock에 기록합니다.
다른 내용의 새점수.lock이 있다면 마지막 두 명령에서 파일 이름을 함께 바꾸세요.
마지막 명령을 실행하면 예선 24점과 결승 18점을 더해 총점 42가 나옵니다.

"""+ "\n".join("./omnis.exe "+cmd for cmd in COMMANDS)+"""

꾸러미와 잠금 파일의 판본이 일치해야 실행할 수 있습니다.
--callers는 실행용 파일에 남은 직접 호출의 위치를 찾습니다. 조건과 반복이 실행된 횟수는 따로 확인해야 합니다.
""").encode()

def files():
    with patch.object(pkg,"read",return_value={"stage":get("renew-positive")}):items=pkg.files()
    items.update({"omnis.exe":COPY,"먼저읽기.txt":GUIDE,"시작.omni":calls.START,
        "점수.lock":calls.LOCK,"점수.ons":calls.LIB,prev.PAGE.name:prev.PAGE,
        SAMPLE.name:SAMPLE,THREE.name:THREE,PAGE.name:PAGE})
    assert len(items)==62 and sum(k.startswith("원문/")for k in items)==49
    return items

def inspect(w):
    assert GUIDE.read_bytes()==guide()
    sources=files()
    with patch.multiple(pkg,EXE=EXE,COPY=COPY,get=get,ARCHIVE=ARCHIVE,files=lambda:sources):r=pkg.inspect(w)
    dest=w/"처음 사용"
    cmds=[line.split() for line in (dest/GUIDE.name).read_text("utf8").splitlines() if line.startswith("./omnis.exe ")]
    assert cmds==[["./omnis.exe",*s.split()]for s in prev.COMMANDS+COMMANDS]
    def snapshot():return {p.relative_to(dest):digest(p) for p in dest.rglob("*") if p.is_file()}
    before=snapshot()
    replies=[]
    for i,cmd in enumerate(cmds):
        replies.append(json.loads(checked(dest/"omnis.exe",*cmd[1:],cwd=dest).stdout))
        after=snapshot()
        if i==3:before[Path("예제.obc")]=replies[0]["artifactSha256"]
        if i==7:before[Path("새점수.lock")]=get("games")["variants"][3]["lock"]
        assert before==after
    data=get("trace")["league"]
    assert replies[0]==data["full"]
    assert replies[1]=={k:v for k,v in replies[0].items()if k!="functions"}
    assert replies[2]==dict(replies[1],target=prev.WHY,path=data["selected"])
    assert all(replies[3][k]==v for k,v in data["stats"].items())
    assert replies[4:6]==[12,39] and replies[6]==get("callers")["demo"]["query"]
    assert replies[7]==json.loads((dest/"새점수.lock").read_bytes()) and replies[8]==42
    return dict(r,extra=replies)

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
