"""Inspect a fresh extraction and run its guide, including readers compiled from its own source."""
from test_wire_profile import EXE,OUT,ROOT,SOURCE,checked,get,save,Path,digest,json,tempfile,sys,patch,shutil
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from check_wire_map import PAGE
import package_operand as old
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
ARCHIVE=OUT/"OMNIS_실행규격_Windows-x64.zip"
prior_guide=old.guide
COMMANDS=["build 별나누기.omni 별.obc","profile 별.obc","run 별.obc","run 별.obc 표시등",
          "build 원문/lower/실행규격.omni 판독기.obc","profile 판독기.obc"]
def guide():
    return (prior_guide().decode().replace("원본 50개","원본 51개")+"""
9. 실행하기 전에 확인하기
OMNIS_실행전확인.html을 열면 파일 다섯 개를 골라 볼 수 있습니다.
예전 단계의 화면과 AI 비교표는 당시의 고정 예제입니다. 아래는 새 판본에서 직접 시험하는 방법입니다.
압축을 푼 폴더의 PowerShell에서 다음 명령을 차례로 실행하세요. 기존 파일을 덮어쓰지 않습니다.

"""+ "\n".join('& "./omnis.exe" '+x for x in COMMANDS)+"""

첫 줄은 파일을 만듭니다. 두 번째 줄은 계산을 시작하지 않고 파일 전체를 검사합니다.
bits가 true이면 이 파일을 읽으려면 비트열을 지원해야 합니다. bytes는 파일 전체 크기입니다.
세 번째 줄은 9/4를 계산하고 네 번째 줄은 같은 파일의 표시등 함수를 실행해 0b00101을 돌려줍니다.
마지막 두 줄은 동봉한 옴니스 원문으로 판독기 자체를 만들고 그 파일을 검사합니다.
여기서 sha256과 readerSha256은 같아야 합니다. 각각 검사한 파일과 내장 판독기의 지문입니다.

기능 표지는 파일의 형식에 관한 정보입니다. 파일 접근 권한이나 실제 실행 이력을 알려 주지 않습니다.
실행 중에 일어날 모든 오류까지 미리 알아낼 수는 없습니다.
4번의 builtins는 계속해서 생성기와 검사기 지문 두 개를 표시합니다. 판독기 지문은 profile에 있습니다.
""").encode()
def files():
    result=old.files()
    result.update({"omnis.exe":COPY,GUIDE.name:GUIDE,PAGE.name:PAGE})
    for k in get("renew-positive")["source"]:result["원문/"+k]=SOURCE/k
    assert len(result)==68 and sum(k.startswith("원문/")for k in result)==51
    return result
def inspect(w):
    sources=files()
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,get=get,
                        files=lambda:sources):r=old.inspect(w)
    dest=w/"처음 사용"
    commands=[s.split() for s in (dest/GUIDE.name).read_text("utf8").splitlines()if s.startswith('& "./omnis.exe" ')]
    assert [a[2:]for a in commands]==[c.split()for c in COMMANDS]
    responses=[]
    for n,(_,exe,*args)in enumerate(commands):
        p=checked(dest/"omnis.exe",*args,cwd=dest).stdout.decode().strip()
        responses.append(p if n in (2,3)else json.loads(p))
    assert responses[2:4]==["9/4","0b00101"]
    assert responses[1]==get("rules")["examples"]["bits"]
    assert responses[5]==get("rules")["examples"]["profile"]
    assert responses[5]["sha256"]==responses[5]["readerSha256"]==digest(dest/"판독기.obc")
    assert all(digest(dest/k)==digest(p)for k,p in sources.items())
    return dict(r,profiles=responses)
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
    print("PASS",r["size"],len(r["files"]),sum(len(r[k])for k in ("replies","extra","operands","lists","profiles")),r["numberPairs"])
