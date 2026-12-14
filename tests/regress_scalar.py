"""Cross-check the new general path against old argument edits and the previous compiler."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from unittest.mock import patch
import sys,json,subprocess
from test_scalar import cli,check,ROOT,OUT,EXE,HOST,DEMO
from judge_scalar import v

def digest(p):return sha256(p.read_bytes()).hexdigest()

def execute_regressions():
    tests=check()
    runs={}
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="값 대조 ") as path:
        w=Path(path)
        orders=ROOT/"output/build-args-0.23/두주문.ons"
        rev=json.loads(orders.read_bytes())["revision"]
        info=json.loads(cli("value-sites",orders,rev))
        sites=[s for s in info["sites"] if s["owner"]["name"]=="주함수"]
        assert [s["kind"] for s in sites]==["text","integer","boolean","boolean","integer","text"]
        key=sites[0]["statement"]["id"]
        legacy=[key,"right",1,"상품","text","우유","차",key,"right",1,"수량","integer",2,3,
                key,"right",1,"포장","boolean","false","true"]
        current=[key,6,"text","우유","차",key,5,"integer",2,3,key,4,"boolean","false","true"]
        receipts=[]
        for j,(tool,op,values) in enumerate(((HOST,"args",legacy),(EXE,"args",legacy),(EXE,"value",current))):
            dest=w/f"{j}.ons"
            ticket=json.loads(cli("plan-"+op,orders,rev,*values,exe=tool))["ticket"]
            args=[orders,rev,dest,ticket,*values]
            saved=cli("edit-"+op,*args,exe=tool)
            verification=json.loads(cli("verify-"+op,*args,exe=tool))
            assert verification==dict(verified=True,count=3,revision=saved)
            value=cli("run",dest,exe=tool)
            assert '상품: "차"' in value and '상품: "우유"' in value and '금액: 6500' in value
            receipts.append(dict(hash=digest(dest),revision=saved,value=value))
        assert len({r["hash"] for r in receipts})==1
        s=v.Session(EXE,DEMO)
        assert "현재출력" not in s.list(True)
        src=w/"sample.ons"
        src.write_bytes(DEMO.read_bytes())
        trial=v.Session(EXE,src)
        trial.list()
        src.write_bytes(orders.read_bytes())
        for operation in (lambda:trial.list(),lambda:trial.source(),lambda:trial.propose(1,"대기","다음")):
            try:operation()
            except v.Reject as e:assert str(e)=="E_REVISION"
            else:raise AssertionError("stale selection")
        for rel,want in [("01-혼용-더하기.omni","5"),("02-정확한-계산.omni","참"),
                         ("tasks/저녁준비.omni","성공(성공(13))"),("control/라운드판정.omni","신호 대기"),
                         ("values/두갈래보상.omni","1/2"),("modules/대회점수.omni","[17, 14]")]:
            src=ROOT/"examples"/rel
            packed=w/(src.stem+".ons")
            cli("pack",packed,src)
            revision=json.loads(packed.read_bytes())["revision"]
            # Unknown facts, rational literals and empty choices are not booleans or editable strings.
            sites=json.loads(cli("value-sites",packed,revision,"--uses"))
            assert all(s["kind"] in ("integer","text","boolean") for s in sites["sites"])
            if rel.startswith("control/"):
                assert [s["kind"] for s in sites["sites"]]==["text"]*3
            images=[]
            for i,tool in enumerate((HOST,EXE)):
                build=w/(str(i)+src.stem+".obc")
                cli("build",packed,build,exe=tool)
                images.append(build.read_bytes())
                for p in (src,packed,build):
                    assert cli("run",p,exe=tool)==want,(p,want,cli("run",p,exe=tool))
            assert images[0]==images[1]
            runs[rel]=want
        # Rebuild a previous Omnis tool using the exact same basename on both hosts.
        agreed={}
        for name in ("항목대조","편집실측"):
            src=ROOT/"output/binding-0.23"/(name+".ons")
            hashes=[]
            for i,tool in enumerate((HOST,EXE)):
                img=w/f"{name}{i}.obc"
                cli("build",src,img,exe=tool)
                hashes.append(digest(img))
            assert hashes[0]==hashes[1]
            agreed[name]=hashes[0]
    return dict(native=tests,examples=runs,backward=receipts,staleRejected=3,oldModules=agreed)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=execute_regressions()
    f=OUT/"regression.json"
    if "--record" in sys.argv and not f.exists():f.write_text(json.dumps(result,ensure_ascii=False),encoding="utf8")
    assert json.loads(f.read_bytes())==result
    print("PASS",len(result["examples"]),len(result["backward"]))
