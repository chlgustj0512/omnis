"""Offline kit on the development counterexample. No hidden answers."""
from map_quantities import *
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
PDF=ROOT/"output/pdf/OMNIS_수량근거_0.23-dev.pdf"
ZIP=OUT/"OMNIS_수량근거_Windows-x64.zip"
GUIDE=OUT/"먼저읽기.txt"
BASIS=[("상자당",2,0),("주마다",3,0),("per box 주당",4,0),("주와 무관하게 박스마다",2,2),("상자당 하루마다",0,0)]
CASES=[("보관 쪽은 박스 하나를 한 주 맡길 때마다 받는 금액을 63원에서 66원으로 바꿔 줘.","원/상자/주"),
       ("보관은 주와 무관하게 상자당 63원에서 66원으로 바꿔 줘.","제외한 입력 주차수"),
       ("보관은 per box 주마다 63원에서 66원으로 바꿔 줘.","원/상자/주"),
       ("보관은 박스당 하루마다 63원에서 66원으로 바꿔 줘.","ask-basis")]
def native(text):
    return "./omnis.exe quantities 실습/unit0.ons --check 실습/unit0.units --words 실습/unit0.words --basis '"+text+"'"
def demo(q):
    return "python -X utf8 -B omnis_quantities.py 실습 '"+q+"'"
def guide():
    return ("""옴니스 0.23 개발판 · 편집할 때 수량 확인하기
Windows x64에서 압축을 푼 다음 그 폴더 안에서 PowerShell 7로 실습합니다.
아래 명령은 문서를 고치지 않습니다. 인터넷이나 AI 모델이 필요하지 않습니다.

1. OMNIS_수량근거.html을 열어 보세요. 예시의 시간 단위는 하루입니다.
단위표 사용을 껐다 켜 보거나 표 아래에서 과제를 펼치면 각 요청의 비용도 확인할 수 있습니다.

2. 직접 검사할 프로젝트는 이전에 잘못 수정했던 주 단위 보관 예제입니다.
실행기 하나에 옴니스로 쓴 판독기가 내장돼 있습니다. 한 줄씩 실행해 보세요.

"""+"\n".join(native(t)+" | ConvertFrom-Json | Format-List basis,rule,excluded,axes,candidates"for t,k,e in BASIS)+"""

rule이 1이면 고정, 2면 상자당, 3이면 주마다, 4면 상자당 한 주마다입니다.
0은 조건을 읽지 못했다는 뜻입니다. excluded는 명시적으로 제외한 입력 순번입니다.
이 예제의 시간 단위는 주입니다. 마지막 명령은 하루를 주로 자동 환산하지 않아 0입니다.
candidates는 단위가 맞는 자리입니다. 이 목록만으로 저장을 승인할 수 없습니다.

3. 전체 요청을 검사하려면 Python 3.11 이상에서 다음을 실행해 보세요.

"""+"\n".join(demo(q)for q,_ in CASES)+"""

사용처, 단위, 식의 동등성과 허용 범위, 예제 입력의 실행 결과를 함께 검사합니다.
규칙이 읽지 못하는 문장이 있습니다. 확인할 수 없는 경우 질문하거나 검토를 중단합니다.
이름표와 단위표는 현재 프로젝트에만 유효합니다. 코드가 바뀌면 다시 확인해야 합니다.
""").encode()
def files():
    items={p.name:p.read_bytes()for p in (EXE,IMAGE,PDF,PAGE,GUIDE,TOOLS/"수량근거.omni",TOOLS/"omnis_quantities.py")}
    for name in ("omnis_intent.py","omnis_review_intent.py","omnis_alternatives.py","omnis_checked_alternatives.py"):
        items[name]=(TOOLS/name).read_bytes().split(b"\ndef main():")[0]+b"\n"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        folder=Path(d)/"demo"
        assert counterexample(folder)["files"]==read(OUT/"checks.json")["files"]
        for x in folder.iterdir():items["실습/"+x.name]=x.read_bytes()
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
    for text,rule,excluded in BASIS:
        r=json.loads(run(native(text)))
        assert r["rule"]==rule and r["excluded"]==excluded
        assert bool(r["candidates"])==bool(rule)
    for q,expected_text in CASES:
        msg=run(demo(q))
        assert expected_text in msg and "읽기 전용"in msg,msg
    assert fingerprint()==before
    return dict(archive=digest(ZIP),entries=len(expected),guide=digest(GUIDE),
                examples=len(CASES),native=len(BASIS),unchanged=True)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:data=inspect(Path(w))
    driver.sealed(OUT/"package.json",data)
    print(data)
