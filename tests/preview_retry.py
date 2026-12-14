"""Standalone preview built from previously released, read-only components."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from hashlib import sha256
import json,sys,subprocess
import trial_retry as t
import preview_consent as previous
import binding_retry as binding
from binding_retry import DEMO
KIT=t.OUT/"OMNIS_조회값선택_Windows-x64.zip"

NOTE="""옴니스 134 · 조회한 값을 다시 입력하지 않고 변경 미리 보기

압축을 푼 다음 값선택.cmd를 열어 보세요. Windows x64와 Python 3.14에서 확인했습니다.
모델 호출이나 파일 저장 없이 동부 접수 금액을 바꾸는 과정을 연습합니다.

기존 값이 조건이라면 그 숫자를 적으세요. 예제의 실제 금액은 9입니다.
8을 적으면 금액이 맞지 않아서 거절합니다. 값을 자동으로 뒤집거나 조건을 지우지 않습니다.
기존 값 조건이 없다면 조회라고 입력하고, 보이는 두 후보 중 번호 하나와 새 금액을 입력하세요.
예를 들어 조회, 1, 12 순으로 입력하면 첫 함수의 금액을 9에서 12로 바꾼 미리보기가 나옵니다.

두 후보는 동부에만 쓰입니다. 조회마다 선택표를 새로 만들고 한 번만 씁니다.
기존 값이 사용자 조건인지는 이 연습에서 사람이 직접 지정합니다. 일반 문장을 자동으로 해석해
조건을 생략하지 않습니다. 이 기능은 실험용이며 현재 편집기의 기본값을 바꾸지 않습니다.

명령줄에서 예제를 실행하는 방법
python -I -B -X utf8 choose_demo.py --reviewed --item 1 --new 12 --json
python -I -B -X utf8 choose_demo.py --expect 9 --item 2 --new 12 --side 서부 --json

후보조회.cmd와 조건비교.cmd는 이전 판과 같은 역할을 합니다.
자연어요청.cmd는 위 실습과 별개입니다. 이 PC의 Ollama와 qwen2.5-coder:7b를 사용합니다.
기존 값이 틀리면 AI에게 현재 값을 다시 보여 줍니다. 선택표는 AI에 제공하지 않습니다.
제안에 오류가 남을 수 있어 미리보기만 표시합니다. 자동 저장하지 않습니다.
"""

def content(folder):
    assert t.digest(previous.KIT)=="cf4386fce417dae4549b8ae94367b02cd8331e08becf947680f84706bd89bd89"
    with ZipFile(previous.KIT) as z:
        files={name:z.read(name) for name in z.namelist()}
    for path in (DEMO,t.SOURCE,binding.HOST,binding.SOURCE,binding.IMAGE,binding.PKG):
        files["변경결속.obc" if path==binding.IMAGE else path.name]=path.read_bytes()
    assert files["review.py"].count(b"class Review(PendingReview,")==1
    files["review.py"]=files["review.py"].replace(b"class Review(PendingReview,",
        b"from value_feedback import ValueFeedback\nclass Review(ValueFeedback,PendingReview,")
    files["값선택.cmd"]=files["후보조회.cmd"].replace(b"sites.py",b"choose_demo.py")
    files["안내.txt"]=NOTE.encode("utf-8-sig")
    return files

def test(folder):
    def snapshot():return {p.relative_to(folder).as_posix():t.digest(p) for p in folder.rglob("*") if p.is_file()}
    def cmd(*args,stdin="",error=None):
        reply=subprocess.run([sys.executable,"-I","-B","-X","utf8",*args],cwd=folder,timeout=35,
                             capture_output=True,input=stdin,encoding="utf8")
        if error:
            assert reply.returncode==2 and error in reply.stderr,(reply.returncode,reply.stderr)
        else:assert reply.returncode==0 and not reply.stderr,(reply.stderr[-800:],reply.stdout[-200:])
        return reply.stdout
    before=snapshot()
    demo=DEMO.name
    args=["--item","1","--new","12","--json"]
    a=json.loads(cmd(demo,"--reviewed",*args))
    b=json.loads(cmd(demo,"--expect","9",*args))
    assert a==b and a["status"]=="review" and not a["saved"]
    assert (a["change"]["old"],a["change"]["new"],a["change"]["alias"])==("9","12","봄빛")
    other=json.loads(cmd(demo,"--side","서부","--reviewed",*args))
    assert other["change"]["alias"]=="여름빛" and not other["saved"]
    cmd(demo,"--expect","8",*args,error="E_PRECONDITION")
    cmd(demo,"--expect","12","--new","9","--item","2","--json",error="E_PRECONDITION")
    cmd(demo,"--reviewed","--item","0","--new","12","--json",error="E_SELECTION")
    cmd(demo,"--reviewed","--item","2","--new","9","--json",error="E_UNCHANGED")
    assert "9 → 12" in cmd(demo,"--reviewed","--new","12","--item","1")
    reqs=json.loads(cmd("check_consent.py","--json"))["requests"]
    def ask(actions):
        raw=cmd("ask.py","--stdio","--request",reqs[0]["request"],
                stdin="".join(json.dumps(a)+"\n" for a in actions))
        return [json.loads(s) for s in raw.splitlines()]
    query=dict(tool="list")
    initial=ask([query,dict(tool="ask")])
    target=json.loads(initial[1]["messages"][-1]["content"])["편집후보"][0]["target"]
    op=dict(tool="edit",target=target,at=1,old=12,new=9)
    replies=ask([query,op,dict(op,old=9,new=12)])
    note=json.loads(replies[2]["messages"][-1]["content"])
    assert note["현재값"]==9 and "방향" in note["안내"] and "new" not in note
    final=replies[-1]
    assert final["change"]==a["change"] and not final["saved"] and final["turns"]==3
    stop=json.loads(cmd("ask.py","--stdio","--request",reqs[1]["request"]))
    assert stop["status"]=="ask" and not stop["saved"] and stop["turns"]==0
    assert snapshot()==before
    image=folder/"변경결속.obc"
    image.write_bytes(image.read_bytes()+b"!")
    cmd(demo,"--reviewed",*args,error="E_IMAGE")
    return dict(files=len(before),changedFiles=0,modelCalls=0,explicitEqualsReviewed=True,
                precondition="rejected",corrupt="E_IMAGE",feedback=note,plan=a,second=other)

def check(record=False):
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="선택 실습 ") as d:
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
