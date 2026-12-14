"""Run the checked-in demo commands against an isolated extraction."""
from test_type_table import EXE,OUT,ROOT,SOURCE,checked,get,save,Path,digest,json,tempfile,sys,patch,shutil
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import package_requirements as old
from check_type_map import PAGE
from typed_questions import TASKS
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
ARCHIVE=OUT/"OMNIS_자료형_Windows-x64.zip"
prior_guide=old.guide
UID="abf47383-13f6-4eb5-b215-0dbc4f4a3887"
COMMANDS=[r'& ".\omnis.exe" build 게임입력전달.omni 입력.obc',
          r'& ".\omnis.exe" profile 입력.obc --types',
          r'$함수 = "'+UID+'"',
          r'$표 = & ".\omnis.exe" layout 별나누기.omni --index $함수 | ConvertFrom-Json',
          r"""& ".\omnis.exe" layout 별나누기.omni --find $함수 $표.session 1 '[1]' '+'""",
          r"""& ".\omnis.exe" layout 별나누기.omni --find $함수 $표.session 1 '[1,1]' '+'""",
          r"""& ".\omnis.exe" layout 별나누기.omni --find $함수 $표.session 1 '[]' '+'"""]
def guide():
    return (prior_guide().decode()+"""
11. 실제 파일의 자료형을 따라가고 기호 하나 찾기
OMNIS_자료형과검색.html에서 위치 → 가로를 누르면 16비트 부호 있는 정수에 도달합니다.
AI 답변 비교는 고정된 시험 기록입니다. 검색예제 폴더에는 이 시험의 새 원문 여섯 개가 있습니다.

새 폴더에 압축을 풀고 PowerShell에서 아래 일곱 줄을 순서대로 실행합니다.
"""+ "\n".join(COMMANDS)+"""

두 번째 명령에서 typeTable의 자료형 7번은 입력표본입니다. 위치는 6번 좌표이고, 가로와 세로는 8번입니다.
자료형 표의 번호는 파일 하나에서만 유효합니다. 이름과 칸 이름도 출력하므로 공유 전에 확인하세요.
그다음 두 줄은 별나누기 함수의 고정 번호를 정하고 현재 조회 결과의 지문을 받습니다.
마지막 세 줄에서 1은 정수 결과, [1]은 정수 하나, [1,1]은 정수 둘, []는 입력이 없다는 조건입니다.
올바른 결과는 순서대로 명령 14번, E_MULTIPLE(여러 곳), E_MISSING(없는 값)입니다.
함수나 원문을 바꾸고 옛 지문을 쓰면 E_SNAPSHOT으로 중단합니다. 변경을 확인한 뒤 표를 다시 받으세요.
이 조회는 코드를 고치거나 대상 프로그램의 함수를 실행하지 않습니다.
""").encode()
def files():
    result=old.files()
    result.update({"omnis.exe":COPY,GUIDE.name:GUIDE,PAGE.name:PAGE})
    for k in get("renew-positive")["source"]:result["원문/"+k]=SOURCE/k
    for name,v in get("questions")["cases"].items():
        src=TASKS/(name+".omni");assert digest(src)==v["file"]
        result["검색예제/"+src.name]=src
    assert len(result)==77 and sum(k.startswith("원문/")for k in result)==51
    return result
def inspect(w):
    sources=files()
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,get=get,
                        files=lambda:sources):r=old.inspect(w)
    dest=w/"처음 사용"
    text=(dest/GUIDE.name).read_text("utf8")
    assert "\n".join(COMMANDS) in text
    results=[]
    stamp=get("find")["cross"]["views"]["stars"]["session"]
    for i,cmd in enumerate(COMMANDS):
        if i==2:continue
        argv=cmd.split('".\\omnis.exe" ')[1].split(" |")[0].replace("$함수",UID).replace("$표.session",stamp)
        result=json.loads(checked(dest/"omnis.exe",*[s.strip("'")for s in argv.split()],cwd=dest).stdout)
        results.append(result)
    which="examples/tasks/게임입력전달.omni"
    assert results[1]["typeTable"]==get("tables")["tables"][which]
    assert results[1]["sha256"]==digest(dest/"입력.obc")==get("evidence")["cases"][which]["report"]["sha256"]
    assert results[2]==get("find")["cross"]["views"]["stars"]
    assert results[3:5]==get("find")["cross"]["replies"][:2]
    assert results[-1]==dict(status="unresolved",reason="E_MISSING")
    assert all(digest(dest/k)==digest(p)for k,p in sources.items())
    return dict(r,types=results)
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
    print("PASS",r["size"],len(r["files"]),sum(len(r[k])for k in ("replies","extra","operands","lists","profiles","reasons","types")),r["numberPairs"])
