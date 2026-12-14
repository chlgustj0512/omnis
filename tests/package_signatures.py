"""Verify the delivered CLI on extracted sample files, including all previous guide steps."""
import package_type_table as old
from test_signatures import (EXE,BEFORE,OUT,ROOT,SOURCE,checked,get,save,Path,digest,json,tempfile,sys,patch,shutil)
from check_signature_map import PAGE
from signature_cases import TASKS
from test_literal_selection import ADAPTER,HELPER,SRC,adapter
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
COPY=OUT/"omnis.exe"
GUIDE=OUT/"먼저읽기.txt"
ARCHIVE=OUT/"OMNIS_함수와검색_Windows-x64.zip"
GUIDE_STEPS=[
    "& '.\\omnis.exe' build 게임입력전달.omni 게임.obc",
    "& '.\\omnis.exe' profile 게임.obc --functions",
    '$번호 = "'+old.UID+'"',
    "$메뉴 = & '.\\omnis.exe' layout 별나누기.omni --signatures $번호 | ConvertFrom-Json",
    "$메뉴.signatures | ConvertTo-Json -Compress",
    "& '.\\omnis.exe' layout 별나누기.omni --find-many $번호 $메뉴.session 3 1 '[1]' '+' 1 '[1,1]' '+' 1 '[]' '+'"]
prior=old.guide
def guide():
    return (prior().decode()+"""
12. 함수의 입출력과 한 번에 여러 위치 찾기
OMNIS_함수와검색.html에서 게임 입력의 첫 번째 함수와 새 질문 20개의 답변을 확인할 수 있습니다.
앞선 11절의 HTML은 직전 시험을 기록한 자료입니다. 새 원문 여덟 개는 새검색예제 폴더에 있습니다.
Windows PowerShell에서 압축을 푼 폴더를 열고 아래 여섯 줄을 실행하세요.

"""+"\n".join(GUIDE_STEPS)+"""

첫 번째 함수 입력보내기는 11번 자료형을 입력으로 받습니다. 내부 변수는 6번과 7번이고 출력은 13번입니다.
2번째 줄에서 --functions를 --types로 바꾸면 이 번호들이 무엇인지 확인할 수 있습니다.
메뉴에서 각 묶음의 맨 앞은 결과 자료형 번호, 그 뒤는 순서대로 읽는 입력 자료형 번호입니다.
마지막 줄에서 3은 질문 개수입니다. 결과는 차례로 명령 14번, 여러 곳, 없음입니다.
같은 함수의 같은 판본에서만 묶을 수 있습니다. 한 묶음은 1~128개 조건입니다.
이 조회는 실행 결과를 바꾸지 않습니다. 함수와 자료형, 문장 번호가 포함되므로 공유 전 확인하세요.

13. 값을 그대로 지정하기
새검색예제에서 채널 함수는 두 자리 0b01과 다섯 자리 0b00011을 사용합니다.
숫자가 같아도 비트 수를 바꾸지 않습니다. 아래 보조 스크립트에는 PowerShell 7.3 이상이 필요합니다.
값은 따옴표를 포함해 예시처럼 입력하세요. 이 스크립트는 정수 상수의 숫자 부분과 1~64자리 비트열만 받습니다.
모델을 거치지 않으며 연결 모듈이 없는 파일용입니다. 검색 대상 코드는 실행하지 않습니다.

./Find-OmnisLiteral.ps1 -Source 새검색예제/채널.omni -FunctionId 4ba28a3f-461e-430c-b47b-43ee1f78f401 -Literal '0b11'
./Find-OmnisLiteral.ps1 -Source 새검색예제/채널.omni -FunctionId 4ba28a3f-461e-430c-b47b-43ee1f78f401 -Literal '0b00011'

첫 검색은 해당 없음, 둘째는 명령 4번입니다. 폭 자체를 찾을 수 없으면 E_WIDTH_UNAVAILABLE로 멈춥니다.
같은 처리를 옴니스로 작성한 원본은 고정검색.omni이며 조립된 파일은 literal.obc입니다.
""").encode()
def files():
    result=old.files()
    result.update({"omnis.exe":COPY,GUIDE.name:GUIDE,PAGE.name:PAGE})
    for k in get("renew-positive")["source"]:result["원문/"+k]=SOURCE/k
    for tag,info in get("frozen")["programs"].items():
        p=TASKS/(tag+".omni")
        assert digest(p)==info["file"]
        result["새검색예제/"+p.name]=p
    result.update({p.name:p for p in [SRC,HELPER,ADAPTER]})
    assert len(result)==89
    return result
def inspect(w):
    sources=files()
    def current(k):return get("queries")["basic"] if k=="find"else get(k)
    with patch.multiple(old,EXE=EXE,ARCHIVE=ARCHIVE,COPY=COPY,GUIDE=GUIDE,guide=guide,get=current,files=lambda:sources):
        r=old.inspect(w)
    root=w/"처음 사용";tool=root/"omnis.exe"
    assert "\n".join(GUIDE_STEPS) in (root/GUIDE.name).read_text("utf8")
    results=[]
    for i in [0,1,3,5]:
        raw=GUIDE_STEPS[i].split("& '.\\omnis.exe' ")[1].split(" |")[0].replace("$번호",old.UID)
        if i==5:raw=raw.replace("$메뉴.session",results[2]["session"])
        results.append(json.loads(checked(tool,*[s.strip("'")for s in raw.split()],cwd=root).stdout))
    assert results[1]["functionTable"]==get("functions")["tables"]["examples/tasks/게임입력전달.omni"]
    assert results[2]==get("queries")["examples"]["stars"]["menu"]
    assert results[3]["results"]==r["types"][3:]
    for tag,info in get("frozen")["programs"].items():
        proof=json.loads(checked(tool,"layout",root/"새검색예제"/(tag+".omni"),"--signatures",info["uid"],cwd=root).stdout)
        assert proof==get("questions")["fixtures"][tag]["signatures"]["doc"]
    assert all(digest(root/k)==digest(p)for k,p in sources.items())
    uid=get("frozen")["programs"]["채널"]["uid"]
    guide_rows=[s for s in (root/GUIDE.name).read_text("utf8").splitlines() if s.startswith("./Find-OmnisLiteral.ps1 ")]
    direct=[]
    for text in ("0b11","0b00011"):
        assert f"./Find-OmnisLiteral.ps1 -Source 새검색예제/채널.omni -FunctionId {uid} -Literal '{text}'"in guide_rows
        direct.append(adapter(root,root/"새검색예제/채널.omni",uid,text))
    assert direct[0]["reason"]=="E_MISSING" and direct[1]["pc"]==4
    return dict(r,signatures=results,examplesChecked=8,direct=direct)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if not COPY.exists():shutil.copyfile(EXE,COPY)
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide() and digest(COPY)==digest(EXE)
    if not ARCHIVE.exists():
        with ZipFile(ARCHIVE,"x")as z:
            for k,p in sorted(files().items()):
                z.writestr(ZipInfo(k,(2026,12,13,0,0,0)),p.read_bytes(),compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=inspect(Path(d))
    save("package",r)
    print("PASS",r["size"],len(r["files"]),r["numberPairs"])
