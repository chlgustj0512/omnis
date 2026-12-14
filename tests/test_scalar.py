"""Regress typed ONS edits against the canonical package, a previous VM and its own impact command."""
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
import subprocess,sys,json,unicodedata
from test_package import node,revision,canonical

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"output/scalar-0.23"
HOST=ROOT/"build/values138clean/omnis.exe"
EXE=OUT/"omnis.exe"
DEMO=OUT/"표시와알림.ons"

def cli(*args,exe=None,error=None):
    p=subprocess.run([exe or EXE,*map(str,args)],capture_output=True,timeout=20)
    out=p.stdout.decode("utf8").replace("\r\n","\n").removesuffix("\n")
    err=p.stderr.decode("utf8")
    if error:
        assert p.returncode and " "+error+":" in err and not out,(args,p.returncode,out,err)
    else:
        assert not p.returncode and not err,(args,p.returncode,err)
    return out

def check():
    old=DEMO.read_bytes()
    doc=json.loads(old)
    rev=doc["revision"]
    assert canonical(doc)==old and revision(doc)==rev
    assert json.loads(cli("doctor","--json"))["ok"]
    v=json.loads(cli("value-sites",DEMO,rev,"--uses"))
    assert v["revision"]==rev and v["packageId"]==doc["packageId"] and len(v["sites"])==6
    assert [r["at"] for r in v["sites"]]==[1,2]*3
    assert len(v["usage"])==3
    for row in v["usage"]:
        key=row["selected"]["id"]
        prior=json.loads(cli("impact",DEMO,rev,key,exe=HOST))
        assert all(row[k]==prior[k] for k in row)
        assert [s for s in v["sites"] if s["owner"]["id"]==key]
    by_module={r["owner"].get("module"):r["statement"]["id"] for r in v["sites"]}
    a,b,c=map(by_module.__getitem__,("새벽","정오",None))
    assert json.loads(cli("value-sites",DEMO,rev,a))["sites"]==[r for r in v["sites"] if r["statement"]["id"]==a]
    with TemporaryDirectory(dir=ROOT/"tmp") as td:
        w=Path(td)
        q=w/"result.ons"
        def plan(*args):return json.loads(cli("plan-value",DEMO,rev,*args))
        body=[a,2,"글자","대기","준비",c,1,"판정","거짓","참"]
        receipt=plan(*body)
        ticket=receipt["ticket"]
        assert len(receipt["plan"]["changes"])==2
        for cmd,err in [
            (["value-sites",DEMO,"0"*64],"E_REVISION"),
            (["value-sites",DEMO,rev,"1-2"],"E_ID"),
            (["plan-value",DEMO,rev,a,0,"text","대기","X"],"E_INDEX"),
            (["plan-value",DEMO,rev,a,3,"text","대기","X"],"E_PATCH"),
            (["plan-value",DEMO,rev,a,1,"boolean","true","false"],"E_TYPE"),
            (["plan-value",DEMO,rev,a,1,"text","대기","대기"],"E_PATCH"),
            (["edit-value",DEMO,rev,q,ticket,*body,*body[:5]],"E_PATCH"),
            (["edit-value",DEMO,rev,q,ticket,a,1,*body[2:]],"E_PATCH"),
            (["edit-value",DEMO,rev,q,ticket,b,*body[1:]],"E_PATCH"),
            (["edit-value",DEMO,rev,q,ticket,*body[:3],"틀림",*body[4:]],"E_PATCH"),
            (["edit-value",DEMO,rev,q,ticket,*body[:-1],"모름"],"E_PATCH"),
            (["edit-value",DEMO,"0"*64,q,ticket,*body],"E_REVISION"),
            (["edit-value",DEMO,rev,q,ticket,*body[:4],"준비중",*body[5:]],"E_PATCH"),
            (["edit-value",DEMO,rev,q,ticket,*body[5:],*body[:5]],"E_PATCH")]:
            cli(*cmd,error=err)
            assert not q.exists()
        want=deepcopy(doc)
        node(want,a)["attributes"]["value"][2][1]=["text","준비"]
        node(want,c)["attributes"]["value"][2][0]=["boolean",True]
        want["revision"]=revision(want)
        for _ in range(2):
            assert cli("edit-value",DEMO,rev,q,ticket,*body)==want["revision"]
            assert q.read_bytes()==canonical(want)
        verified=json.loads(cli("verify-value",DEMO,rev,q,ticket,*body))
        assert verified==dict(verified=True,count=2,revision=want["revision"])
        cli("verify-value",DEMO,rev,DEMO,ticket,*body,error="E_EDIT_MISMATCH")
        args=[b,*body[1:]]
        cli("edit-value",DEMO,rev,q,plan(*args)["ticket"],*args,error="E_CONFLICT")
        assert q.read_bytes()==canonical(want)
        for j,exe in enumerate((HOST,EXE)):
            obj=w/f"{j}.obc"
            cli("build",q,obj,exe=exe)
            for source in (obj,q):
                assert cli("run",source,exe=exe)=='[["대기", "준비"], ["대기", "대기"]]'
                assert cli("run",source,"알림",exe=exe)=="[참, 거짓]"
        values=["",'a"b\\c\n\t🍐',"없음","모름","실패","1+1",unicodedata.normalize("NFD","대기"),"표시: test  "]
        for j,val in enumerate(values):
            d=w/f"글자{j}.ons"
            args=[a,2,"text","대기",val]
            t=plan(*args)["ticket"]
            cli("edit-value",DEMO,rev,d,t,*args)
            assert node(json.loads(d.read_bytes()),a)["attributes"]["value"][2][1]==["text",val]
            cli("verify-value",DEMO,rev,d,t,*args)
        src=w/"nested.omni"
        src.write_text('1 function twice\n1-1 input x type:integer\n1-2 output integer\n1-3 return x*2\n'
                       '2 function main\n2-1 output list<integer>\n2-2 return [twice(x:-7),+7,7,-7]\n',encoding="utf8")
        base=w/"n.ons"
        cli("pack",base,src)
        v0=json.loads(base.read_bytes())["revision"]
        xs=[x for x in json.loads(cli("value-sites",base,v0))["sites"] if x["owner"]["name"]=="main"]
        assert [x["at"] for x in xs]==[1,2,3,4]
        big=2**200+3
        args=[xs[0]["statement"]["id"],1,"integer",-7,big,xs[1]["statement"]["id"],2,"정수",7,-3]
        key=json.loads(cli("plan-value",base,v0,*args))["ticket"]
        last=w/"big.ons"
        cli("edit-value",base,v0,last,key,*args)
        assert cli("run",last)==f"[{2*big}, -3, 7, -7]"
        cli("verify-value",base,v0,last,key,*args)
        assert DEMO.read_bytes()==old
    return dict(verified=verified,usageComparisons=len(v["usage"]),textCases=len(values),largeInteger=str(big),
                oldAndNewVM=True,baseUnchanged=True)

if __name__=="__main__":
    if not __debug__:raise RuntimeError("enable assertions")
    print(check())
