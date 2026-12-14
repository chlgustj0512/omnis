"""No new tasks, no model. Development experiment for a deterministic draft."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,sys,subprocess
import trial_draft as t
import unique_amount as previous

DEMO=t.SOURCE
KIT=t.OUT/"OMNIS_검토안_Windows-x64.zip"
NOTE="""옴니스 136 · 검토안 비교용 미리보기

압축을 모두 풀고 검토안.cmd를 열면 포장 예제로 조회한 내용과 검토안을 직접 확인할 수 있습니다.
Windows x64와 Python 3.14에서 점검했습니다. 이 연습은 모델이나 인터넷이 필요 없습니다.
명령을 확인한 뒤에는 실제 변경 대신 최종 검사를 거친 미리보기까지만 진행합니다.
원본이나 새 프로젝트를 저장하지 않습니다.

수동 포장 한 개당 비용을 174원에서 201원으로 올려 줘.
수동 포장 한 개당 비용을 175원에서 201원으로 올려 줘.

두 번째 요청은 실제 기존 값이 달라서 검토안이 나오지 않습니다.
동일한 위치와 금액으로 적용해도 되는지는 요청자와 사용처를 보고 직접 확인해야 합니다.
한국어 원화 정수 한 개만 다루는 실험입니다. 모호한 문장이나 부정문은 잘못 해석할 수 있습니다.

사람이 선택하는 예제와 달리 아래 명령은 이 PC의 Ollama와 qwen2.5-coder:7b를 사용합니다.
프로젝트와 요청을 로컬 모델에 보냅니다. 모델도 제안을 거절하거나 틀릴 수 있습니다.
이 경우에도 결과는 저장하지 않습니다. PowerShell에서 실행할 때는 다음과 같습니다.

python -I -B -X utf8 ask.py --local --source 위치찾기/program.omni --lock 위치찾기/omnis.lock --library 위치찾기/unit1.ons --library 위치찾기/unit2.ons --request "수동 포장 한 개당 비용을 201원으로 올려 줘."

기존 한곳제안.cmd는 자동으로 후보를 확인하는 135번의 별도 미리보기입니다.
자연어요청.cmd는 예제 폴더의 접수 앱을 사용합니다. 위 포장 예제와 다릅니다.
검사표는 포함된 파일의 내용 비교용이며 배포자 신원 증명은 아닙니다.
"""
GUIDE=t.ROOT/"src/tools/clauses/review_example.py"

def inspect(root):
    def snapshot():return {p.relative_to(root).as_posix():t.digest(p) for p in root.rglob("*") if p.is_file()}
    before=snapshot()
    clear="수동 포장 한 개당 비용을 174원에서 201원으로 올려 줘."
    def run(script,args,answers):
        proc=subprocess.run([sys.executable,"-I","-B","-X","utf8",script,*args],
            cwd=root,input=answers.encode(),capture_output=True,timeout=30)
        assert not proc.returncode and not proc.stderr,(proc.stdout[-500:].decode(errors="replace"),proc.stderr.decode()[:600])
        return proc.stdout.decode()
    def prompt(q,*ops,base="위치찾기"):
        args=["--stdio","--request",q,"--source",base+"/program.omni","--lock",base+"/omnis.lock",
              "--library",base+"/unit1.ons","--library",base+"/unit2.ons"]
        lines=run("ask.py",args,"".join(json.dumps(op)+"\n" for op in [dict(tool="list"),*ops])).splitlines()
        outcome=json.loads(lines[-1])
        assert outcome["saved"] is False
        return json.loads(json.loads(lines[1])["messages"][-1]["content"]),outcome
    ask=dict(tool="ask")
    result,decline=prompt(clear,ask)
    assert decline["status"]=="ask"
    op=result["검토안"]
    assert op==dict(tool="edit",target=result["편집후보"][0]["target"],old=174,new=201,at=1)
    assert len(result["편집후보"])==1
    _,correct=prompt(clear,op)
    assert correct["status"]=="review" and correct["change"]["new"]=="201" and correct["amount"]["code"]==0
    _,wrong=prompt(clear,dict(op,new=202))
    assert wrong["status"]=="ask" and wrong["amount"]["code"]==2
    _,scope=prompt(clear,dict(op,target=result["나머지표지"][0]),ask)
    assert scope["status"]=="ask" and scope["turns"]==3
    mismatch=clear.replace("174","175")
    data,_=prompt(mismatch,ask)
    assert "검토안" not in data
    multi,_=prompt("동부 접수 비용 하나를 9원에서 12원으로 올려 줘.",ask,base="예제")
    assert "검토안" not in multi and len(multi["편집후보"])==2
    for stdin,word in [("\n예\n","검사 통과"),(clear+"\n아니요\n","직접 보류"),(mismatch+"\n","제안 없음")]:
        assert word in run(GUIDE.name,[],stdin),word
    assert before==snapshot()
    return dict(offer=result,normal=correct,wrongGoal=wrong,wrongSite=scope,changedFiles=0,modelCalls=0)

def check(record=False):
    assert t.digest(previous.KIT)=="9022ec6cac77984dd6fd6b8eb427cfa619217dc8ba68f336b8579e05909a5f32"
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="검토안 실습 ") as tmp:
        home=Path(tmp)
        with ZipFile(previous.KIT) as z:
            files={k:z.read(k) for k in z.namelist()}
        for src in (DEMO,GUIDE):files[src.name]=src.read_bytes()
        name="review.py"
        content=files[name].decode("utf8")
        assert content.count("class Review(AmountGuard,")==content.count("    flow=public_calls")==1
        files[name]=content.replace("class Review(AmountGuard,",
            "import review_draft, unique_proposal, amount_guard\nclass Review(review_draft.Draft,AmountGuard,").replace(
            "    flow=public_calls","    suggestion=unique_proposal.Suggestion\n    amount_reader=staticmethod(amount_guard.inspect)\n    flow=public_calls").encode()
        files["검토안.cmd"]=files["후보조회.cmd"].replace(b"sites.py",GUIDE.name.encode())
        assert GUIDE.name.encode() in files["검토안.cmd"]
        files["검토안.txt"]=NOTE.encode("utf-8-sig")
        files["검사표.json"]=json.dumps({k:t.amount.sha256(b).hexdigest() for k,b in files.items()
            if k!="검사표.json"},ensure_ascii=False,sort_keys=True,indent=2).encode()
        archive=home/"one.zip"
        with ZipFile(archive,"x") as z:
            for k,v in sorted(files.items()):
                z.writestr(ZipInfo(k,(2026,12,14,0,0,0)),v,compress_type=ZIP_DEFLATED)
        root=home/"단독"
        with ZipFile(archive) as z:
            assert z.testzip() is None
            z.extractall(root)
        report=inspect(root)
        if record and not KIT.exists():KIT.write_bytes(archive.read_bytes())
        assert t.digest(KIT)==t.digest(archive)
        return dict(modelCalls=0,sha256=t.digest(archive),files=len(files),kit=report)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check("--record" in sys.argv)
    path=t.OUT/"preview.json"
    if "--record" in sys.argv and not path.exists():t.seal(path,result)
    assert t.read(path)==result
    print("PASS",result["sha256"],result["files"])
