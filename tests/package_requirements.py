"""Extract the release and execute both the earlier examples and the five new commands."""
from test_requirements import EXE,OUT,ROOT,SOURCE,checked,get,save,Path,digest,json,tempfile,sys,patch,shutil
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import package_wire_profile as old
from check_requirements_map import PAGE
from test_common_table import SOURCE as QUERY
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
ARCHIVE=OUT/"OMNIS_필요기능_Windows-x64.zip"
prior_guide=old.guide
PREFIX="& './omnis.exe' "
COMMANDS=["build 정수한칸.omni 한칸.obc","profile 한칸.obc --why","go 정확한위치.omni",
    "go 정확한위치.omni 별의부호 --arg '[1,1]'","go 정확한위치.omni 별의부호 --arg '[]'"]
def guide():
    return (prior_guide().decode()+"""
10. 어떤 문장 때문에 이 기능이 필요할까요?
OMNIS_필요한기능.html에서 일곱 파일을 살펴보고 ‘위치’ 탭에서 여덟 가지 검색 예를 비교해 보세요.
새 폴더에 압축을 푼 다음 PowerShell에서 한 줄씩 실행합니다.

"""+ "\n".join(PREFIX+x for x in COMMANDS)+"""

첫 두 줄은 정수한칸.omni를 실행용 파일로 만들고 목록 교체 기능이 필요한 이유를 확인합니다.
reasons 안의 listReplace를 보세요. path는 문장 번호, instructionLine은 해당 명령의 원문 줄입니다.
자료형 자체가 근거라면 해당 자료형 번호만 알려 줍니다. 프로그램을 실행하지 않아도 조회됩니다.

나머지 세 줄은 별나누기 예제에서 가져온 고정된 표로 시험합니다. 다른 파일을 자동으로 읽지는 않습니다.
+에 정수 하나가 붙는 경우는 명령 14번 하나뿐입니다. 성공(14)가 나옵니다.
정수 두 개를 더하는 +는 두 곳이므로 E_MULTIPLE, 입력 없는 +는 없으므로 E_MISSING입니다.
실제 도구와 연결할 때는 같은 판본에서 읽은 전체 표와 자료형 번호가 필요합니다.
이 명령은 위치만 찾습니다. 원문을 고치거나 AI를 호출하지 않습니다.
""").encode()
def files():
    result=old.files()
    result.update({"omnis.exe":COPY,GUIDE.name:GUIDE,PAGE.name:PAGE,QUERY.name:QUERY})
    for k in get("renew-positive")["source"]:result["원문/"+k]=SOURCE/k
    assert len(result)==70 and sum(k.startswith("원문/")for k in result)==51
    return result
def inspect(w):
    sources=files()
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,get=get,
                        files=lambda:sources):r=old.inspect(w)
    dest=w/"처음 사용"
    commands=[s[len(PREFIX):]for s in (dest/GUIDE.name).read_text("utf8").splitlines()if s.startswith(PREFIX)]
    assert commands==COMMANDS
    responses=[]
    for n,cmd in enumerate(commands):
        args=[s.strip("'")for s in cmd.split()]
        reply=checked(dest/"omnis.exe",*args,cwd=dest).stdout.decode().strip()
        responses.append(reply if n>=2 else json.loads(reply))
    assert responses[1]==get("evidence")["cases"]["list"]["report"]
    assert responses[1]["sha256"]==digest(dest/"한칸.obc")
    assert responses[2:]==["성공(14)",'실패("E_MULTIPLE")','실패("E_MISSING")']
    assert all(digest(dest/k)==digest(p)for k,p in sources.items())
    return dict(r,reasons=responses)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not COPY.exists():shutil.copyfile(EXE,COPY)
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide() and "원본 51개"in guide().decode()
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(files().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),sum(len(r[k])for k in ("replies","extra","operands","lists","profiles","reasons")),r["numberPairs"])
