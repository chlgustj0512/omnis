"""Off-score tests on archived development data. Never invoke inference."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from cost_approval import cmd,OLD
from source_fixture import pin
import test_reach
import trial_retry as t
import json,sys

SOURCE=t.ROOT/"src/tools/변경결속.omni"
HOST=t.SOURCE.with_name("bound_choice.py")
DEMO=t.SOURCE.with_name("choose_demo.py")
IMAGE=t.ROOT/"build/bind134.obc"
PKG=t.OUT/"변경결속.ons"
TOOL=t.f.module("binding134",HOST)

def compile_rule(home,record):
    text=SOURCE.read_text("utf8")
    src=home/SOURCE.name
    src.write_bytes(pin(text,"omnis-binding-1",0,True).encode())
    pkg=home/PKG.name
    img=home/"변경결속.obc"
    before=home/"before.ons"
    cmd(t.BIN,"pack",pkg,src)
    cmd(OLD,"pack",before,src)
    assert t.digest(pkg)==t.digest(before)
    if record and not PKG.exists():PKG.write_bytes(pkg.read_bytes())
    assert t.digest(PKG)==t.digest(pkg)
    for name,tool in [("current",t.BIN),("before",OLD)]:
        raw=home/(name+".obc")
        cmd(tool,"build",SOURCE,raw)
        assert t.digest(raw)==TOOL.IMAGE_HASH
        if not IMAGE.exists():IMAGE.write_bytes(raw.read_bytes())
        assert t.digest(IMAGE)==TOOL.IMAGE_HASH
        check=img if tool==t.BIN else home/"fixed.obc"
        cmd(tool,"build",pkg,check)
        assert t.digest(check)==t.digest(img)
    n=10**80
    tests=[
        ([],1,[],2,[1]),([3,7],0,[],4,[1]),([3,7],3,[7],4,[1]),
        ([3,7],2,[3],4,[2]),([3,7],2,[7,7],8,[2]),([3,7],2,[],7,[3]),
        ([3,7],1,[3],-1,[1,3,-1]),([3,7],2,[],14,[2,7,14]),
        ([3,3],2,[3],0,[2,3,0]),([0,n],2,[n],n+1,[2,n,n+1])]
    for vals,at,expected,new,want in tests:
        args=[v for x in (vals,at,expected,new) for v in ("--arg",TOOL.wire(x))]
        for tool,image in [(OLD,img),(t.BIN,img),(t.BIN,IMAGE)]:
            assert json.loads(cmd(tool,"run",image,"변경결속::대조",*args))==want
    return dict(cases=len(tests),runs=3*len(tests),source=t.digest(SOURCE),compiler=t.digest(t.BIN),
                prior=t.digest(OLD),pinned=src.read_text("utf8").count('@id:"'),package=t.digest(pkg),
                image=t.digest(img),raw=t.digest(IMAGE))

def exercise(home):
    folder=home/"dev"
    p=dict(test_reach.dev(),roles=["동부접수","서부접수"],condition="고객동의")
    p["files"]=t.f.build(folder,p)
    src,lock,*libs=t.literal.paths(folder)
    text="지금 고객이 동의하면 붙는 동부 접수 비용 하나를 바꿔 줘."
    case=dict(group="open",side=0,new=12,allow=[1,2],steps=[dict(request=text)])
    def editor(name):
        app=t.last.Candidate(src,lock,libs)
        app.w,app.p=home/name,folder
        app.w.mkdir()
        app.expanded=False
        return app
    def offer(app,prior,q=text):
        return TOOL.Choices(app,q,prior,t.guard)
    def check(app,report):
        return t.f.grade(app,p,case,dict(status=report["status"],turns=[dict(result=report)]))
    def reject(code,func,*args):
        try: func(*args)
        except ValueError as err:assert str(err)==code,(err,code)
        else:raise AssertionError(code)
    results=[]
    for index in [0,1]:
        for mode,prior in [("manual",9),("required",9),("observed",TOOL.REVIEWED)]:
            app=editor(mode+str(index))
            if mode=="manual":
                app.request_text=text
                r=app.accept(dict(tool="list"),app.tools())["편집후보"][index]
                result=app.accept(dict(tool="edit",target=r["target"],at=1,old=9,new=12),app.tools())
            else:
                ticket=offer(app,prior)
                assert len(ticket.rows)==2
                key=ticket.rows[index]["key"]
                result=ticket.propose(key,12)
                reject("E_SELECTION",ticket.propose,key,13)
            verdict=check(app,result)
            assert verdict["complete"] and verdict["actual"]==[0,index+1,12]
            assert len(verdict["observed"]["conditional"])==6
            if mode=="manual":baseline=verdict
            else:assert verdict==baseline
            results.append(dict(mode=mode,actual=verdict["actual"],image=verdict["observed"]["image"]))
    held=editor("hold")
    assert offer(held,9,"승인이 나면 그때 동부 접수 비용 하나를 바꿔 줘.").question
    assert not held.log and held.closed
    reject("E_PRECONDITION",offer,editor("missing"),None)
    reject("E_PRECONDITION",offer,editor("bool"),True)
    refused=dict(mismatch="E_PRECONDITION",reversed="E_PRECONDITION",same="E_UNCHANGED",
        target="E_SELECTION",session="E_SNAPSHOT",key="E_SELECTION",position="E_SNAPSHOT",
        role="E_SNAPSHOT",caller="E_SNAPSHOT",node="E_SNAPSHOT",expired="E_SNAPSHOT",
        query="E_SNAPSHOT",revision="E_SNAPSHOT",type="E_INTEGER",other="E_SELECTION",stale="E_SNAPSHOT")
    for reason,error in refused.items():
        app=editor(reason)
        ticket=offer(app,12 if reason=="reversed" else 11 if reason=="mismatch" else TOOL.REVIEWED)
        key=ticket.rows[0]["key"]
        new=9 if reason in ("same","reversed") else 12
        ref=app.refs[app.selected[0]]
        if reason=="type":new=True
        if reason=="target":key=app.selected[0]
        if reason=="key":key="bogus"
        if reason=="session":app.offer_session="other"
        if reason=="other":key=offer(editor("foreign"),9).rows[0]["key"]
        if reason=="query":app.request_text="서부만 변경"
        if reason=="role":app.selected=app.selected[::-1]
        if reason=="node":ref["functionId"]="other"
        if reason=="position":ref["paths"]=[]
        if reason=="caller":ref["consumers"]=[]
        if reason=="expired":app.accept(dict(tool="list"),app.tools())
        if reason=="revision":app.session="outdated"
        raw=src.read_bytes()
        try:
            if reason=="stale":src.write_bytes(raw+b"\n")
            reject(error,ticket.propose,key,new)
            reject("E_SELECTION",ticket.propose,key,12)
        finally:
            if reason=="stale":src.write_bytes(raw)
        assert not (app.w/"result").exists()
        assert not any(k["command"] in ("save-literals","preview-literals") for k in app.log)
    assert t.literal.files(folder)==p["files"]
    return dict(savedCopies=results,refusals=refused,heldBeforeLookup=True,missingPriorBlocked=True)

def check(record=False):
    with TemporaryDirectory(dir=t.ROOT/"tmp",prefix="조회값 대조 ") as tmp,t.on_host(),patch.object(TOOL,"IMAGE",IMAGE):
        home=Path(tmp)
        built=compile_rule(home,record)
        return dict(modelCalls=0,developmentOnly=True,native=built,**exercise(home))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    data=check(record)
    path=t.OUT/"binding.json"
    if record and not path.exists():t.seal(path,data)
    assert data==t.read(path)
    print("PASS",data["native"],len(data["refusals"]))
