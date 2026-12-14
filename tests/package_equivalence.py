"""Offline examples. The core comparison is an executable command with no Python dependency."""
from map_equivalence import *
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
PDF=ROOT/"output/pdf/OMNIS_대안비교_0.23-dev.pdf"
ZIP=OUT/"OMNIS_대안비교_Windows-x64.zip"
GUIDE=OUT/"먼저읽기.txt"
BASE_CMD="""$a = @('실습/program.omni','--lock','실습/omnis.lock','--library','실습/unit0.ons','--library','실습/unit1.ons')
$list = ./omnis.exe literals @a --context 1 128 | ConvertFrom-Json
$list.rows | Format-Table site,alias,function,values
$site = ($list.rows | Where-Object { $_.alias -eq '단풍' -and $_.function -eq '정가' }).site"""
def compare(pos):
    return f"""$result = ./omnis.exe compare-literals @a --session $list.session --set $site 27 31 --at 4 --set $site 27 31 --at {pos} | ConvertFrom-Json
$result.alternatives | Format-Table position,path,after
$result.status"""
OMNI="""./omnis.exe run 근거확장.obc 근거::우선순위 --arg '"same-value"' --arg '["오른쪽","왼쪽"]' --arg '["왼쪽","오른쪽"]'"""
CASES=[(MULTI,False,"수정 후보 27 → 31 $.R.L.R"),(PHRASE,True,"수정 후보 27 → 34"),
       ("출근 인원 한 명이 한 시간 탈 때마다 27원에서 31원으로 올려 줘.",True,"수량 표현이 둘 이상"),
       ("단풍::공통에서 거리당 27원에서 31원으로 변경해 줘.",False,"shared-or-unknown")]
def demo(q,expand):
    return "python -X utf8 -B omnis_checked_alternatives.py 실습 '"+q+"'"+(" --expand"if expand else "")
def guide():
    return ("""옴니스 0.23 개발판 · 수정 대안 비교
Windows x64용입니다. 압축을 풀고 그 폴더에서 PowerShell 7.3 이상으로 실습합니다.
네트워크나 AI 모델은 필요하지 않습니다. 아래 실습은 원본을 고치지 않습니다.

1. 화면을 눌러 보기
OMNIS_대안비교.html을 엽니다. 27 + 27 - 27에서 각 숫자를 선택해 보세요.
앞의 두 자리는 모두 31원이 됩니다. 세 번째를 고르면 23원이 됩니다.
아래 표에서 경로를 고르고 요청을 펼치면 응답, 비용, 실제 변경을 확인할 수 있습니다.

2. 실행기로 직접 확인하기
다음 명령은 Python을 사용하지 않습니다. 같은 창에서 차례로 실행합니다.
먼저 출근 요금에 연결된 함수와 그 안의 정수 목록을 읽습니다.

"""+BASE_CMD+"""

함수에 나오는 4번째와 5번째 숫자는 위 식의 앞 두 자리입니다.
compare-literals에서 두 --set은 각각 한 번씩 시도할 대안입니다. 동시에 수정하지 않습니다.
기존 27 + 27이 58이 되는 두 대안을 비교하면 same-value가 표시됩니다.

"""+compare(5)+"""

4번째와 6번째는 각각 31과 23입니다. distinct-values가 표시됩니다.

"""+compare(6)+"""

3. 허용 순서를 확인하기
아래는 검증된 두 자리가 모두 허용되고 오른쪽을 먼저 쓰는 경우의 옴니스 함수 예입니다.
실제 실습판은 단어 대신 판본과 문장에 묶인 경로를 대조합니다.
입력 후보가 왼쪽, 오른쪽이면 [2, 1]을 반환합니다. 비교 결과 자체가 저장 권한을 주지는 않습니다.

"""+OMNI+"""

4. 사용자 문장을 검토하기
이 부분은 Python 3.10 이상의 표준 라이브러리를 사용해 옴니스 실행기를 부릅니다.
기본은 계산 대조입니다. --expand를 지정하면 적용 조건이 모호할 때 구절 규칙을 추가로 시험합니다.
여러 수량이 의심되면 보류합니다. 모든 표현을 감지하지는 못합니다. 결과는 검토용입니다.

"""+ "\n\n".join(demo(q,b)+"\n예상 표시  "+s for q,b,s in CASES)+"""
 
프로젝트에 미리 둔 alternatives.json의 수정 허용 범위는 현재 판본에서만 유효합니다.
원문과 잠금, 꾸러미가 바뀌면 적용을 중단합니다. 끝까지 수정 후보가 하나여도 동작 확인이 필요합니다.
""").encode()

def files():
    items={p.name:p.read_bytes()for p in (EXE,IMAGE,OUT/"근거확장.omni",PDF,PAGE,GUIDE,TOOLS/"omnis_checked_alternatives.py")}
    for name in ("omnis_intent.py","omnis_review_intent.py","omnis_alternatives.py"):
        items[name]=(TOOLS/name).read_bytes().split(b"\ndef main():")[0]+b"\n"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        folder=Path(d)/"demo"
        assert build(folder,dev())==read(OUT/"checks.json")["files"]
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
    a=run(BASE_CMD+"\n"+compare(5)+"\n"+compare(6))
    assert "same-value"in a and a.endswith("distinct-values")and all(k in a for k in ("58","31","23"))
    assert json.loads(run(OMNI))==[2,1]
    for q,e,text in CASES:
        msg=run(demo(q,e))
        assert text in msg and "읽기 전용"in msg,msg
    assert fingerprint()==before
    return dict(archive=digest(ZIP),entries=len(expected),guide=digest(GUIDE),examples=len(CASES),
                comparisons=["same-value","distinct-values"],priority=[2,1],unchanged=True)
if __name__=="__main__":
    assert __debug__
    if "--build"in sys.argv:make()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
        data=inspect(Path(w))
    save("package",data)
    print(data)
