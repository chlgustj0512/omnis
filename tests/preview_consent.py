"""Standalone preview built from previously released, read-only components."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from hashlib import sha256
import json,sys,subprocess
import trial_consent as t

KIT=t.OUT/"OMNIS_조건구분_Windows-x64.zip"
PREV=t.last.last.kit.ZIP
FOLDER=t.SOURCE.parent
DEMO=FOLDER/"check_consent.py"
NOTE="""옴니스 133 · 요청에서 조건이 걸리는 곳 찾기

압축을 모두 푼 뒤 조건비교.cmd를 열어 보세요. Windows x64와 Python 3.14에서 점검했습니다.
기존 금액과 두 요청을 비교합니다. 고객의 동의에 따라 실제로 달라지는 값을 실행한 뒤
어느 요청에서 변경 후보를 찾고 어느 요청에서는 확인을 요청하는지 보여 줍니다.
예제는 동부와 서부 접수비를 계산합니다. 고객이 동의하면 각각 9원 세 항목, 미동의 시 0원입니다.

조건확인.cmd는 직접 입력한 한국어 요청의 조건을 살펴봅니다.
후보조회.cmd는 조건부터 확인한 다음 사용처와 현재 값도 보여 줍니다.
두 기능은 모델과 인터넷 없이 쓸 수 있습니다. 프로젝트를 수정하지 않습니다.

자연어요청.cmd를 따로 선택하면 이 PC의 Ollama에 요청과 조회한 코드를 전달합니다.
Ollama와 qwen2.5-coder:7b가 있어야 합니다. 자동으로 설치하지 않습니다.
AI의 답도 미리보기까지만 제공합니다. 일부 표현을 놓칠 수 있어 편집 권한으로 쓸 수 없습니다.
실험에 쓰인 새 프로젝트와 구별하기 위해 예전의 개발용 접수 예제에 조건 분기를 붙였습니다.

Python이 한글 표현을 읽어 단서를 순서대로 뽑습니다. 조건범위.omni가 단서를 판정합니다.
조건과 동작이 같은 문장에 있고 지금 수정할 요청이 확인되어야 기능의 동작 조건으로 읽습니다.
검사가 실패하거나 시점이 모호하면 질문으로 멈춥니다. 단서가 없으면 기존 편집 검사로 이어집니다.
언어의 문법이나 자동 편집 기본값을 설치하거나 바꾸지 않습니다.

명령줄에서 각 단계의 결과를 별도로 볼 수 있습니다.
python -I -B -X utf8 check_consent.py --json
python -I -B -X utf8 decision_scope.py --request "승인이 나면 그때 수정해 줘." --json
python -I -B -X utf8 sites.py --request "고객이 동의하면 붙는 동부 접수 요금 하나를 지금 12원으로 올려 줘." --json

예제와 같은 형태의 두 패키지 프로젝트를 조회할 때는 sites.py에 아래 경로들을 함께 지정합니다.
--source 예제/program.omni --lock 예제/omnis.lock --library 예제/unit1.ons --library 예제/unit2.ons
"""

def content(folder):
    assert t.digest(PREV)=="dac1c41d2d4673367842cfe0a5e7732a157218d1e0c339619a47743c55658725"
    with ZipFile(PREV) as z:
        files={n:z.read(n) for n in z.namelist() if n not in ("pending_demo.py","evidence_demo.py","근거보기.cmd","후보근거요청.cmd","미리보기.cmd")}
    assert files["phrases.py"]==t.last.language.deployed.adjusted()
    assert files["usage_focus.py"].split(b"from phrases import resolve")[0].rstrip()==t.old.reader().rstrip()
    files["usage_focus.py"]=t.old.reader()+b"\nimport phrases, role_spacing\nresolve=role_spacing.SpacedRoles(phrases).resolve\n"
    for path in (DEMO,t.SOURCE,t.gate.RULE,t.gate.IMAGE,t.BIN,t.last.SOURCE,t.gate.dev.PROBE,t.last.last.kit.SOURCE):
        files["조건범위.obc" if path==t.gate.IMAGE else path.name]=path.read_bytes()
    # Keep the existing snapshot checking closure.
    _,sep,body=files["pending.py"].partition(b"class PendingReview:")
    assert sep and files["pending.py"]==t.last.last.kit.compose()
    files["pending.py"]=b"""from pathlib import Path
import decision_scope, approval, future_approval
base=Path(__file__).resolve().parent
reader=decision_scope.Reader(base/"omnis.exe",base/decision_scope.POLICY_FILE,approval,future_approval)
question=reader.question
QUESTION=decision_scope.QUESTION

""".replace(b"decision_scope.POLICY_FILE",'"조건범위.obc"'.encode())+sep+body
    head=b"    app=review.Review(source,lock,libs)"
    assert files["sites.py"].count(head)==1
    files["sites.py"]=files["sites.py"].replace(head,b"""    import pending
    probe=pending.reader.inspect(request)
    if probe["question"]:
        return dict(status="ask",reason=probe["question"],saved=False)
"""+head)
    files["조건확인.cmd"]=files["후보조회.cmd"].replace(b"sites.py",b"decision_scope.py")
    files["조건비교.cmd"]=files["후보조회.cmd"].replace(b"sites.py",b"check_consent.py")
    files["안내.txt"]=NOTE.encode("utf-8-sig")
    cfg=dict(roles=["동부접수","서부접수"],names=["봄빛","여름빛"],func="산정",variant=1,condition="고객동의")
    assert t.gate.original(cfg).decode().split()==files["예제/program.omni"].decode().split()
    files["예제/program.omni"]=t.gate.program(cfg)
    for name,data in files.items():
        if name.startswith("예제/"):(folder/Path(name).name).write_bytes(data)
    src,lock,*libs=t.literal.paths(folder)
    img=folder/"program.obc"
    t.f.flow.call("build",src,img,"--lock",lock,*[v for p in libs for v in ("--library",p)],exe=t.BIN)
    files["예제/program.obc"]=img.read_bytes()
    return files

def test(folder):
    def snapshot():return {p.relative_to(folder).as_posix():t.digest(p) for p in folder.rglob("*") if p.is_file()}
    def cmd(*args,stdin=""):
        reply=subprocess.run([sys.executable,"-I","-B","-X","utf8",*args],cwd=folder,timeout=35,
                             capture_output=True,input=stdin,encoding="utf8")
        assert reply.returncode==0 and not reply.stderr,(reply.stderr[-800:],reply.stdout[-200:])
        return reply.stdout
    before=snapshot()
    answers=json.loads(cmd("check_consent.py","--json"))
    assert answers["original"]=={"false":[0,0],"true":[27,27]}
    yes,no=answers["requests"]
    assert yes["view"]["status"]=="found" and yes["view"]["change"]=="앱::동부접수"
    assert yes["view"]["keep"]=="앱::서부접수" and len(yes["view"]["candidates"])==2
    assert no["view"]["status"]=="ask"
    assert all(not row["view"]["saved"] for row in (yes,no))
    for item in (yes,no):
        assert json.loads(cmd("decision_scope.py","--request",item["request"],"--json"))==item["policy"]
        assert item["policy"]==t.guard.inspect(item["request"])
    asked=json.loads(cmd("ask.py","--stdio","--request",no["request"]))
    assert asked==dict(actions=[],turns=0,question=t.gate.reader.QUESTION,status="ask",saved=False)
    raw=cmd("ask.py","--stdio","--request",yes["request"],stdin='{"tool":"list"}\n{"tool":"ask"}\n')
    replies=[json.loads(r) for r in raw.splitlines()]
    assert len(replies)==3 and replies[-1]["turns"]==2 and not replies[-1]["saved"]
    choices=json.loads(replies[1]["messages"][-1]["content"])["편집후보"]
    action=dict(tool="edit",target=choices[0]["target"],at=1,old=9,new=12)
    raw=cmd("ask.py","--stdio","--request",yes["request"],stdin='{"tool":"list"}\n'+json.dumps(action)+'\n')
    edited=json.loads(raw.splitlines()[-1])
    assert edited["status"]=="review" and not edited["saved"] and edited["change"]["alias"]=="봄빛"
    assert "동부" in cmd("check_consent.py")
    assert before==snapshot()
    image=folder/"조건범위.obc"
    image.write_bytes(image.read_bytes()+b"!")
    bad=json.loads(cmd("sites.py","--request",yes["request"],"--json"))
    assert bad["status"]=="ask" and not bad["saved"]
    return dict(files=len(before),demo=answers,checkedPlan=edited,stopWithoutModel=asked,corrupt="ask",
                changedFiles=0,modelCalls=0)

def check(record=False):
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="조건 실습 ") as d:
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
