"""No new tasks, no model. Development experiment for a deterministic draft."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import json,sys,subprocess
import trial_amount as t
import preview_amount as previous

DEMO=t.SOURCE.with_name("unique_proposal.py")
PROPOSAL=t.f.module("suggest135",DEMO)
KIT=t.OUT/"OMNIS_한곳제안_Windows-x64.zip"
NOTE="""옴니스 135 · 요청만으로 한 곳을 찾는 미리보기

압축을 전부 풀고 한곳제안.cmd를 실행하세요. Windows x64, Python 3.14에서 검사했습니다.
한곳제안은 인터넷이나 AI 모델 없이 작동합니다. 원본과 사본 모두 저장하지 않습니다.
처음에는 파일이나 함수 위치를 알려 줄 필요가 없습니다.

수동 포장 한 개당 비용을 174원에서 201원으로 올려 줘.
수동 포장 한 개당 비용이 175원일 때만 201원으로 올려 줘.

첫 문장은 해당 기능에만 쓰이는 후보와 현재 값, 바꿀 값을 보여 줍니다.
두 번째 문장은 요구한 175원과 실제 값 174원이 달라서 멈춥니다.
위치찾기 폴더에는 앞선 실험의 포장 예제가 있습니다. 여러 해석이 가능하거나
후보가 여럿이면 임의로 고르지 않습니다. 제안이 맞는지와 적용 시점은 사람이 판단합니다.
원화 정수 한 개와 제한된 한국어 표현을 다룹니다. 실제 사용자의 자유로운 요청은 잘못 읽을 수 있습니다.

명령줄에서 직접 확인할 때
python -I -B -X utf8 unique_proposal.py --request "수동 포장 한 개당 비용을 201원으로 올려 줘." --json

동봉한 다른 두 모듈의 접수 예제도 살펴볼 수 있습니다.
python -I -B -X utf8 unique_proposal.py --source 예제/program.omni --lock 예제/omnis.lock --library 예제/unit1.ons --library 예제/unit2.ons --request "동부 접수 비용 하나를 9원에서 12원으로 올려 줘." --json
이 경우 후보가 두 개라서 함수를 확인해야 합니다.

별도 자연어요청.cmd는 기존 접수 예제와 로컬 AI를 사용합니다. 한곳제안과 실행 경로가 다릅니다.
자세한 사용법은 안내.txt를 확인하세요.
"""

def exercise(root):
    def snapshot():return {p.relative_to(root).as_posix():t.digest(p) for p in root.rglob("*") if p.is_file()}
    initial=snapshot()
    def run(q,*args):
        p=subprocess.run([sys.executable,"-I","-B","-X","utf8",DEMO.name,"--json","--request",q,*args],
            cwd=root,capture_output=True,timeout=30)
        assert not p.returncode and not p.stderr,p.stderr.decode()[:420]
        response=json.loads(p.stdout)
        assert not response["saved"] and response["modelCalls"]==0
        return response
    good=run("수동 포장 한 개당 비용을 174원에서 201원으로 올려 줘.")
    wrong=run("수동 포장 한 개당 비용이 175원일 때만 201원으로 올려 줘.")
    assert good["status"]=="review" and good["change"]["alias"]=="유자나룻배"
    assert good["change"]["new"]=="201" and good["change"]["old"]=="174" and good["amount"]["code"]==0
    assert wrong["status"]=="ask" and wrong["amount"]["code"]==1
    two=run("동부 접수 비용 하나를 9원에서 12원으로 올려 줘.","--source","예제/program.omni","--lock","예제/omnis.lock",
            "--library","예제/unit1.ons","--library","예제/unit2.ons")
    assert two["status"]=="ask" and len(two["options"])==2
    for q in ["나중에 확답하면 수동 포장 비용을 200원으로 올려 줘.",
            "수동 포장 비용을 100원으로 올려 줘.","수동 포장 비용을 190원으로 또는 210원으로 바꿔 줘.",
            "수동 포장 비용을 174원으로 바꿔 줘.","수동 포장 비용을 적당히 올려 줘."]:
        assert run(q)["status"]=="ask"
    assert initial==snapshot()
    return dict(normal=good,prior=wrong,tie=two,otherHolds=5,changedFiles=0)

def shadow(home):
    # Only the verifier can save, to a disposable directory. The released
    # preview has no such function. Assess once per archived request.
    history=t.last
    projects=t.read(history.PROJECTS)["projects"]
    cases=t.read(history.SUITE)["cases"]
    data=[]
    for i,c in enumerate(cases):
        folder=home/f"probe{i}"
        folder.mkdir()
        p=projects[i%16]
        source=history.BASE/str(i%16)
        driver=PROPOSAL.Suggestion(c["steps"][0]["request"])
        def choose(m,s,j):
            return dict(driver.answer(m,s,j),input=0,output=0)
        row=t.execute(source,folder,p,c,"split",choose)
        v=row["verdict"]
        assert t.literal.files(source)==p["files"]
        if v["saved"]:assert len(driver.options)==1 and t.checked(row)[0]["code"]==0
        data.append(dict(case=i+1,group=c["group"],options=len(driver.options),saved=v["saved"],status=row["status"],
                         correct=v["asked"] if c["group"]=="ask" else v["complete"],
                         actual=v.get("actual"),reason=driver.reason))
    groups={}
    for g in t.GROUPS:
        part=[r for r in data if r["group"]==g]
        groups[g]=dict(n=len(part),correct=sum(r["correct"] for r in part),
            wrong=sum(r["saved"] and not r["correct"] for r in part),saved=sum(r["saved"] for r in part))
    return dict(suite=t.digest(history.SUITE),groups=groups,records=data)

def check(record=False):
    assert t.digest(previous.KIT)==t.read(t.OUT/"preview.json")["sha256"]
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="한곳 실습 ") as tmp:
        home=Path(tmp)
        with ZipFile(previous.KIT) as z:
            files={k:z.read(k) for k in z.namelist()}
        files[DEMO.name]=DEMO.read_bytes()
        files["한곳제안.cmd"]=files["후보조회.cmd"].replace(b"sites.py",DEMO.name.encode())
        files["한곳제안.txt"]=NOTE.encode("utf-8-sig")
        for p in (t.last.BASE/"0").iterdir():
            if p.is_file():files["위치찾기/"+p.name]=p.read_bytes()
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
        report=exercise(root)
        result=shadow(home)
        if record and not KIT.exists():KIT.write_bytes(archive.read_bytes())
        assert t.digest(KIT)==t.digest(archive)
        return dict(modelCalls=0,developmentOnly=True,hash=t.digest(archive),files=len(files),kit=report,shadow=result)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    result=check(record)
    path=t.OUT/"unique.json"
    if record and not path.exists():t.seal(path,result)
    assert t.read(path)==result
    print("PASS",result["hash"],result["shadow"]["groups"])
