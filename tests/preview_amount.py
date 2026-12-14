"""Standalone preview built from previously released, read-only components."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from hashlib import sha256
import json,sys,subprocess
import trial_amount as t
import preview_consent as previous
from test_amount import PACKAGE
DEMO=t.ROOT/"src/tools/금액확인.ps1"
KIT=t.OUT/"OMNIS_요청금액_Windows-x64.zip"
NOTE="""옴니스 135 · 요청과 변경 제안의 금액 비교

압축을 전부 푼 뒤 금액비교.cmd를 열어 보세요. Windows x64와 PowerShell 7.5에서 점검했습니다.
원래 금액 조건이 맞는 경우, 실제 금액이 다른 경우, 제안 금액이 다른 경우를 보여 줍니다.
다른 요청도 직접 입력할 수 있습니다. 예를 들어 아래처럼 요청하고 9850과 9490을 차례로 적습니다.

현재 9,850원일 때만 운송비를 9,490원으로 내려 줘.

한글 요청 속 정수 금액을 읽고 대조하는 부분은 옴니스가 담당합니다.
금액비교에는 AI 모델, Python, 네트워크가 필요 없습니다. 프로젝트를 수정하지 않습니다.
쉼표로 세 자리씩 구분한 숫자도 지원합니다. 기존 값과 제안에는 쉼표 없는 정수를 씁니다.
여러 항목을 동시에 고치는 문장, 한글 수사, 소수, 범위, 인용문, 다른 통화와 표현은
잘못 읽거나 놓칠 수 있습니다. 금액 대조 통과는 변경 허가나 전체 의도 확인을 뜻하지 않습니다.

직접 실행하는 예
.\\금액확인.ps1 -요청 '기존 요금이 300원일 때만 410원으로 올려 줘.' -현재 321 -제안 410
.\\omnis.exe run .\\금액요청.obc 수읽기::원화대조 --arg '"기존 요금이 300원일 때만 410원으로 올려 줘."' --arg 321 --arg 410
.\\omnis.exe build .\\금액요청.ons .\\재빌드.obc

첫 수는 판정입니다. 0은 금액 대조 통과, 1은 기존 값 불일치, 2는 목표 불일치,
4는 변경이 없거나 방향이 반대인 경우입니다. 겹치면 더합니다. 8은 해석 보류입니다.
이어서 목표 금액·시작·끝, 조건이 있으면 기존 금액·시작·끝이 나옵니다.
위치는 원문 UTF-8 바이트 기준으로 0부터 세고 끝은 포함하지 않습니다.
검사표는 파일의 내용이 바뀌었는지 확인하며 배포자 신원을 증명하지 않습니다.

별도 자연어요청.cmd는 이 PC의 Python 3.14, Ollama와 qwen2.5-coder:7b를 사용합니다.
원문과 조회한 코드를 로컬 모델에 전달합니다. 미리보기만 표시하고 저장하지 않습니다.
이전 조건과 편집 대상 검사 후 금액을 대조합니다. 금액비교.cmd와 달리 편집할 곳도 찾습니다.
예제에서는 '동부 접수 비용 하나를 9원에서 12원으로 올려 줘.' 등을 시도할 수 있습니다.
"""

def content(folder):
    assert t.digest(previous.KIT)=="cf4386fce417dae4549b8ae94367b02cd8331e08becf947680f84706bd89bd89"
    with ZipFile(previous.KIT) as z:
        files={name:z.read(name) for name in z.namelist()}
    for path in (DEMO,t.SOURCE,*t.MODULES,t.IMAGE,PACKAGE):
        files["금액요청.obc" if path==t.IMAGE else path.name]=path.read_bytes()
    assert files["review.py"].count(b"class Review(PendingReview,")==1
    files["review.py"]=files["review.py"].replace(b"class Review(PendingReview,",
        b"from amount_guard import AmountGuard\nclass Review(AmountGuard,PendingReview,")
    script=files["ask.py"].decode()
    assert script.count('    if state=="review":')==1
    files["ask.py"]=script.replace('    if state=="review":',
        '    if "amount" in last:summary["amount"]=last["amount"]\n    if state=="review":').replace(
        '처음 읽은 파일과 현재 파일이 다릅니다. 다시 조회하세요.','파일이나 검사기를 확인할 수 없습니다. 다시 조회하세요.').replace(
        '9원을 12원으로','9원에서 12원으로').encode()
    files["금액비교.cmd"]=('@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0" || exit /b 1\r\n'
        'pwsh -NoProfile -File "금액확인.ps1"\r\npause\r\n').encode("utf8")
    files["안내.txt"]=NOTE.encode("utf-8-sig")
    files["검사표.json"]=json.dumps({k:sha256(b).hexdigest() for k,b in files.items()},
                                     ensure_ascii=False,indent=2,sort_keys=True).encode()
    return files

def test(folder):
    def snapshot():return {p.relative_to(folder).as_posix():t.digest(p) for p in folder.rglob("*") if p.is_file()}
    def process(*args,stdin="",error=None):
        reply=subprocess.run(args,cwd=folder,timeout=45,capture_output=True,input=stdin,encoding="utf8")
        if error:assert reply.returncode and error in reply.stderr,reply.stderr[:500]
        else:assert reply.returncode==0 and not reply.stderr,(reply.stderr[-800:],reply.stdout[-200:])
        return reply.stdout
    before=snapshot()
    assert {k:v for k,v in before.items() if k!="검사표.json"}==t.read(folder/"검사표.json")
    ps=["pwsh","-NoProfile","-File",DEMO.name]
    example=process(*ps,"-시연")
    assert example.count("금액 대조 통과")==1 and example.count("중단")==2 and "9,850 원" in example
    raw=process(*ps,"-요청","기존 요금이 300원일 때만 410원으로 올려 줘.","-현재","321","-제안","420")
    assert "기존 값 조건과 실제" in raw and "제안한 금액과" in raw
    assert "확인 필요" in process(*ps,"-요청","9.2원으로 변경해 줘.","-현재","4","-제안","9")
    process(*ps,"-요청","불명","-현재","-1","-제안","9",error="E_INTEGER")
    def ask(text,actions):
        out=process(sys.executable,"-I","-B","-X","utf8","ask.py","--stdio","--request",text,
                    stdin="".join(json.dumps(a)+"\n" for a in actions))
        return [json.loads(s) for s in out.splitlines()]
    clear="동부 접수 비용 하나를 9원에서 12원으로 올려 줘."
    cond="동부 접수 비용 하나만 8원일 때 12원으로 올려 줘."
    query=dict(tool="list")
    start=ask(clear,[query,dict(tool="ask")])
    site=json.loads(start[1]["messages"][-1]["content"])["편집후보"][0]["target"]
    actions=[query,dict(tool="edit",target=site,at=1,old=9,new=12)]
    results=[]
    for text,amount,code in [(clear,12,0),(cond,12,1),(clear,13,2),(cond,13,3)]:
        answer=ask(text,[query,dict(actions[1],new=amount)])[-1]
        assert not answer["saved"] and answer["status"]==("ask" if code else "review"),answer
        assert ("change" in answer)==(not code) and answer["amount"]["code"]==code
        results.append(answer)
    held=ask("승인이 나면 그때 "+clear,[])[-1]
    assert held["status"]=="ask" and not held["turns"]
    assert before==snapshot()
    corrupt=folder/"금액요청.obc"
    corrupt.write_bytes(corrupt.read_bytes()+b"!")
    blocked=ask(clear,actions)[-1]
    assert blocked["status"]=="stale" and not blocked["saved"] and "change" not in blocked
    process(*ps,"-시연",error="E_CONTENT")
    return dict(files=len(before),development=True,changedFiles=0,modelCalls=0,answers=results,
                corrupt=blocked,standalone=example)

def check(record=False):
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="금액 대조 ") as d:
        home=Path(d)
        work=home/"pack"
        work.mkdir()
        files=content(work)
        archive=home/"candidate.zip"
        with ZipFile(archive,"x") as z:
            for k,v in sorted(files.items()):
                z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),v,compress_type=ZIP_DEFLATED)
        folder=home/"단독 실행"
        with ZipFile(archive) as z:
            assert z.testzip() is None
            z.extractall(folder)
        data=test(folder)
        if record and not KIT.exists(): KIT.write_bytes(archive.read_bytes())
        assert t.digest(KIT)==t.digest(archive)
        data["sha256"]=t.digest(KIT)
        return data

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    path=t.OUT/"preview.json"
    if "--record" in sys.argv:t.seal(path,data)
    assert data==t.read(path)
    print("PASS",data["sha256"],data["files"])
