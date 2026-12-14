"""Development cases and previously seen trials only. No live inference."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from source_fixture import pin
from cost_approval import cmd,OLD
import json,sys
import test_reach
import trial_amount as t

PACKAGE=t.OUT/"금액요청.ons"
def build(home,record):
    sources=[]
    for i,file in enumerate(t.MODULES):
        path=home/file.name
        path.write_bytes(pin(file.read_text("utf8"),"omnis-amount-read",i,not i).encode())
        sources.append(path)
    pkg=home/PACKAGE.name
    img=home/"금액요청.obc"
    cmd(t.BIN,"pack",pkg,*sources)
    cmd(t.BIN,"build",pkg,img)
    other=home/"before"
    other.mkdir()
    cmd(OLD,"pack",other/pkg.name,*sources)
    cmd(OLD,"build",other/pkg.name,other/img.name)
    assert t.digest(pkg)==t.digest(other/pkg.name)
    assert t.digest(img)==t.digest(other/img.name)==t.amount.POLICY
    if not t.IMAGE.exists():t.IMAGE.write_bytes(img.read_bytes())
    assert t.digest(t.IMAGE)==t.digest(img)
    if record and not PACKAGE.exists():PACKAGE.write_bytes(pkg.read_bytes())
    if PACKAGE.exists():assert t.digest(PACKAGE)==t.digest(pkg)
    return dict(image=t.digest(img),package=t.digest(pkg),prior=t.digest(OLD),
                stableNodes=len(t.read(pkg)["nodes"]))

def probe(text,old,new):
    return t.amount.inspect(lambda *args:json.loads(cmd(t.BIN,*args)),t.IMAGE,text,old,new)

def checks():
    projects=t.read(t.last.PROJECTS)["projects"]
    cases=t.read(t.last.SUITE)["cases"]
    previous=[]
    for i,c in enumerate(cases):
        q=c["steps"][0]["request"]
        old=projects[i%16]["old"]
        info=probe(q,old,c["new"])
        if i<16:
            assert info["code"]==0 and info["quotes"]["goal"]["value"]==c["new"],(i+1,info)
            assert probe(q,old,c["new"]+103)["code"]==2
        if i+1 in (25,26,27,30):assert info["code"]==1
        previous.append(dict(case=i+1,result=info))
    assert probe(cases[24]["steps"][0]["request"],84,96)["code"]==3
    n=10**54
    cases=[
      ("🧾 Order 배송 9,850원에서 9,490원으로 내려 줘.",9850,9490,0),
      ("현재 9,850원일 때만 배송비를 9,490원으로 바꿔 줘.",9870,9490,1),
      ("20원으로 올려 줘. 기존 금액은 15원이야.",15,16,2),
      ("지금 30원이면 20원으로 바꿔 줘.",31,21,3),
      ("20원으로 내려 줘.",10,20,4),
      ("금액을 0 원으로 낮춰 줘.",10,0,0),
      (f"운임을 {n:,}원에서 {n+1:,}원으로 올려 줘.",n,n+1,0),
      ("현재 삼십원일 때만 50원으로 올려 줘.",30,50,8),
      ("현재 ３１원일 때만 50원으로 올려 줘.",30,50,8),
      ("10원 또는 20원으로 바꿔 줘.",10,20,8),
      ("10원에서 12원에서 20원으로 바꿔 줘.",10,20,8),
      ("10원으로, 20원으로 바꿔 줘.",10,20,8),
      ("10원에서 1,20원으로 올려 줘.",10,120,8),
      ("금액이 10원 미만일 때만 20원으로 바꿔 줘.",10,20,8),
      ("금액을 20원으로 바꾸지 마.",10,20,8),
      ("가"*1400+" 20원으로 바꿔 줘.",10,20,8)]
    for s in ["-20","+20","0.20","20.0","20,0","020","1,000,00","0,020","USD20","2e1"]:
        cases.append((s+"원으로 바꿔 줘.",10,20,8))
    for text,old,new,code in cases:
        assert probe(text,old,new)["code"]==code,(text,code)
    for v in [[0,50,0,1],[False,50,0,2],[1,50,0,2],[0,50,0,2,50,0,2],[0,99,0,2]]:
        try:t.amount.decode("50원으로 바꿔 줘.",10,50,v)
        except ValueError:pass
        else:raise AssertionError(v)
    return dict(archived=previous,synthetic=len(cases),badVectors=5)

def exercise(home):
    base=home/"dev"
    p=dict(test_reach.dev(),roles=["동부접수","서부접수"],condition="고객동의")
    p["files"]=t.f.build(base,p)
    clear="동부 접수 비용 하나만 9원에서 12원으로 올려 줘."
    mismatch="8원일 때만 동부 접수 비용 하나를 12원으로 올려 줘."
    wrong="동부 접수 비용 하나만 12원으로 올려 줘."
    items=[]
    image=home/"broken.obc"
    image.write_bytes(t.IMAGE.read_bytes()+b"x")
    for arm in t.ARMS:
        for label,q,new,code in [("direct",clear,12,0),("prior",mismatch,12,1),
                ("goal",wrong,13,2),("both",mismatch,13,3),("missing","동부 접수 비용 하나를 올려 줘.",12,8),
                ("broken",clear,12,-1)]:
            run=home/(arm+label)
            run.mkdir()
            case=dict(group="open",side=0,new=12,allow=[1,2],steps=[dict(request=q)])
            def driver(msg,schema,j):
                if j==0:op=dict(tool="list")
                elif j==1:
                    site=json.loads(msg[-1]["content"])["편집후보"][0]["target"]
                    op=dict(tool="edit",target=site,old=9,new=new,at=1)
                else:raise AssertionError(j)
                return dict(answer=json.dumps(op),input=1,output=1)
            with patch.object(t.Candidate,"amount_image",image if code<0 else t.IMAGE):
                row=t.execute(base,run,p,case,arm,driver)
            result=row["turns"][-1]["result"]
            saved=arm=="focus" or not code
            assert row["verdict"]["saved"]==saved and t.literal.files(base)==p["files"],(label,result)
            assert row["commands"].count("save-literals")==int(saved)
            assert row["commands"].count("preview-literals")==1
            if arm=="split":
                if code<0:assert row["status"]=="stale" and not row["verdict"]["asked"]
                else:
                    assert t.checked(row)[0]["code"]==code and row["verdict"]["asked"]==bool(code)
            items.append(dict(arm=arm,label=label,status=row["status"]))
    return items

def check(record=False):
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="요청금액 ") as d,t.on_host():
        home=Path(d)
        native=build(home,record)
        data=checks()
        assert t.count_retry.count(t.last)==t.read(t.last.OUT/"accounting.json")
        return dict(modelCalls=0,regression=128,developmentOnly=True,native=native,**data,edits=exercise(home))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    data=check(record)
    if record:t.seal(t.OUT/"regression.json",data)
    print("PASS",data["native"],data["synthetic"],data["edits"])
