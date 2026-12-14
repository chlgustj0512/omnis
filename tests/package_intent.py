"""Inspect the actual read-only kit and independently recheck the scope guard."""
from map_intent import *
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_review_intent as review
PDF=ROOT/"output/pdf/OMNIS_요청근거_0.23-dev.pdf"
GUIDE=OUT/"먼저읽기.txt"
ZIP=OUT/"OMNIS_요청근거_Windows-x64.zip"
CASES=[
    (DEVQ,"단풍::정가 27 → 31"),
    ("퇴근 요금에 인원당 27원을 34원으로 올려 주세요.","은행::정가 27 → 34"),
    ("거리당 27원에서 31원으로 인상해 주세요.","어느 사용처"),
    ("출근 때 한 번만 27원에서 31원으로 올려 줘.","여럿"),
    ("단풍::공통에서 거리당 27원에서 31원으로 올려 줘.","여러 곳")]
COMMAND="./omnis.exe run 요청근거.obc 근거::차이 --arg 3 --arg 4 --arg '[1,2,5]' --arg '[1,3,2]'"
def demo(q):
    return "python -X utf8 -B omnis_review_intent.py 실습 '"+q+"'"
def guide():
    return ("""옴니스 0.23 개발판   /   요청에서 근거 찾기
Windows x64 · PowerShell 7 · 압축을 푼 폴더에서 사용합니다.

1. 결과를 먼저 보기
OMNIS_요청근거.html을 열면 각 요청과 모델의 답변, 변경한 사용처, 채점 결과를 볼 수 있습니다.
별도 모델이나 인터넷이 필요 없습니다. PDF의 글자는 선택하고 복사할 수 있습니다.

2. 옴니스로 차액 계산하기
출근 요금에서 거리당 27원을 31원으로 바꾸면 거리 1, 3, 2일 때 변화는 각각 4, 12, 8입니다.
다음 명령은 옴니스 실행기만 사용합니다. 기준 3은 두 번째 입력인 거리입니다.

"""+COMMAND+"""

3. 문장으로 검토하기
다음은 Python 3.10 이상의 표준 라이브러리로 옴니스 실행기를 호출합니다.
요청의 표현을 규칙으로 대조합니다. 모델은 호출하지 않습니다.
결과만 보여 주며 원본 수정이나 사본 저장 명령은 없습니다.
각 명령을 따로 실행할 수 있습니다.

"""+ "\n\n".join(demo(q)+"\n예상 표시  "+term for q,term in CASES)+"""

요청은 사용처와 거리당·인원당·한 번만 등 적용 조건을 명시해야 합니다.
금액 두 개를 같은 단위로, 기존 값에서 새 값 순으로 표시하세요.
공통을 지목하면 출근과 퇴근이 함께 사용하기 때문에 보류합니다.
실습 꾸러미는 두 입력의 정수 계산과 목표 함수가 미리 있는 예입니다.
제한된 입력을 확인하며 일반 프로젝트의 정확성을 보장하지 않습니다.
""").encode()

def files():
    # Export the library portion only. No legacy unguarded entry point.
    core=(TOOLS/"omnis_intent.py").read_bytes().split(b"\ndef main():")[0]+b"\n"
    results={p.name:p.read_bytes() for p in (EXE,IMAGE,GUIDE,PDF,PAGE,TOOLS/"요청근거.omni",TOOLS/"omnis_review_intent.py")}
    results["omnis_intent.py"]=core
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:
        p=Path(tmp)/"demo"
        assert build(p,development())==read(OUT/"checks.json")["dev"]
        for x in p.iterdir():results["실습/"+x.name]=x.read_bytes()
    return results

def make():
    if not GUIDE.exists():GUIDE.write_bytes(guide())
    assert GUIDE.read_bytes()==guide()
    if not ZIP.exists():
        with ZipFile(ZIP,"x")as archive:
            for name,b in sorted(files().items()):
                archive.writestr(ZipInfo(name,(2026,12,13,0,0,0)),b,compress_type=ZIP_DEFLATED)

def inspect(w):
    assert guide()==GUIDE.read_bytes()
    expected=files()
    kit=w/"옴니스 실습"
    with ZipFile(ZIP)as z:
        assert z.testzip()is None and len(z.namelist())==len(expected)
        for k,b in expected.items():assert z.read(k)==b
        z.extractall(kit)
    def fingerprint():
        return {p.relative_to(kit).as_posix():digest(p)for p in kit.rglob("*")if p.is_file()}
    before=fingerprint()
    def run(cmd):
        p=subprocess.run([shutil.which("pwsh"),"-NoProfile","-NonInteractive","-Command",cmd],
                         cwd=kit,capture_output=True,timeout=40)
        assert not p.returncode and not p.stderr,(cmd,p.returncode,p.stderr.decode("utf8"))
        return p.stdout.decode().strip()
    assert json.loads(run(COMMAND))==[4,12,8]
    for q,term in CASES:
        output=run(demo(q))
        assert term in output and "파일 변경 없음"in output,output
    assert before==fingerprint()
    p=kit/"실습";meta=ui.read(p/"goals.json")
    a=flags(p);listing=go("literals",*a,"--context",1,128)
    q=CASES[-1][0]
    old_intent=ui.interpret(q,meta,ui.discover(meta,listing),IMAGE,go)
    unsafe=ui.preview(a,meta,listing,old_intent,IMAGE,go,[])
    change,=unsafe["plan"]["plan"]["changes"]
    assert change["function"]=="정가"
    deny=review.review(p,q,IMAGE,go)
    assert deny==ui.hold("shared-or-unknown")
    assert review.review(p,q.replace("공통","없는함수"),IMAGE,go)==deny
    explicit=DEVQ.replace("출근","단풍::정가")
    ok=review.review(p,explicit,IMAGE,go)
    assert ok["where"]=="단풍::정가" and ok["statement"]==change["statement"]["id"]
    def forged(*args):
        result=go(*args)
        if args[0]=="preview-goals":result["plan"]["changes"][0]["functionId"]="different-id"
        return result
    assert review.review(p,explicit,IMAGE,forged)==ui.hold("scope")
    assert before==fingerprint()
    return dict(archive=digest(ZIP),entries=len(expected),guide=digest(GUIDE),cases=len(CASES),
                command=[4,12,8],unchanged=True,sharedBefore=change["function"],sharedAfter=deny,valid=ok)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        data=inspect(Path(d))
    save("package",data)
    print("PASS",data["archive"],data["entries"],data["cases"])
