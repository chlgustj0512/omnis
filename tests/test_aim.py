"""Development checks use only earlier public fixtures. No model calls."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,sys
import trial_route as prior
from trial_route import ROOT,EXE,read,digest,seal
from native_echo import command,run
from witness_route import LIB as WITNESS
import aim_review as tool
from aim_review import Reject,AimReview
OUT=ROOT/"output/aim-0.23"
LIB=OUT/"목표.obc"
RULE=ROOT/"src/stdlib/aim/목표.omni"
SHOP=prior.prior.OUT/"식당요금.ons"
ROOM=prior.OUT/"열람실.ons"

def search(*goals):
    return dict(tool="seek",goals=[dict(cases=cases,value=v) for cases,v in goals])

def check():
    result=[]
    def deny(code,fn):
        try:fn()
        except Reject as e:assert str(e)==code,(str(e),code)
        else:raise AssertionError(code)
        result.append(code)
    def use(path,home):
        h=AimReview(EXE,LIB,WITNESS,*command(path,path.with_suffix(".examples")),home)
        h.act(dict(tool="list"))
        return h
    def apply(h,index):
        return h.act(dict(tool="apply",candidate=index))
    proofs=[]
    for path,action,index,sites in [
        (SHOP,search(([4,6],"500")),1,[[3]]),
        (ROOM,search(([4],"예약"),([6],"true")),2,[[8,1],[9,1]]),
        (ROOM,search(([4],"예약")),1,[[8],[9]]),
        (ROOM,dict(tool="edit",changes=[dict(site=7,old="",new="환영"),dict(site=2,old="false",new="true")]),1,[[7,2]])]:
        with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            h=use(path,tmp)
            view=h.act(action)
            assert [c["sites"] for c in view["후보"]]==sites
            view["후보"].clear()
            assert not h.destination.exists()
            reply=apply(h,index)
            assert reply["revision"]==read(h.destination)["revision"] and reply["proof"]==digest(h.destination)
            h.engine.current()
            deny("E_CLOSED",lambda:apply(h,index))
            if path==SHOP:
                assert run("run",h.destination,"테라스요금","--arg","8").decode().strip()=="500"
            if sites==[[8,1],[9,1]]:
                assert run("run",h.destination,"조명","--arg","참").decode().strip()=="참"
                assert run("run",h.destination,"창가자리","--arg","참").decode().strip()=="예약"
            proofs.append(dict(sites=sites,copy=reply["proof"],tested=len(h.native)))
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        home=Path(tmp)
        h=use(ROOM,tmp)
        deny("E_DUPLICATE_CASE",lambda:h.act(search(([4,4],"예약"))))
        deny("E_BOOLEAN",lambda:h.act(search(([6],"1"))))
        deny("E_TOOL",lambda:h.act(search(([6],"true"))))
        h=use(SHOP,tmp)
        deny("E_INTEGER",lambda:h.act(search(([4],"1.5"))))
        deny("E_UNCHANGED",lambda:h.act(search(([4],"0"))))
        h=use(SHOP,tmp)
        assert h.act(search(([4],"500")))["후보"]==[]
        deny("E_TOOL",lambda:apply(h,1))
        h=use(ROOM,tmp)
        h.act(search(([4],"취소")))
        h.act(search(([6],"true")))
        deny("E_TOOL",lambda:apply(h,1))
        h=use(ROOM,tmp)
        h.act(search(([6],"true")))
        h._choices[1][0]["changed"][1]="x"
        deny("E_EDIT_MISMATCH",lambda:apply(h,1))
        h=use(ROOM,tmp)
        h.act(search(([6],"true")))
        h.aim=ROOM
        deny("E_AIM_IMAGE",lambda:h.act(search(([6],"true"))))
        deny("E_TOOL",lambda:apply(h,1))
        h=use(ROOM,tmp)
        with patch.object(tool,"MAX_PLANS",1):
            deny("E_SEARCH_LIMIT",lambda:h.act(search(([4],"예약"))))
        assert not h.destination.exists()
        h=use(ROOM,tmp)
        h.act(search(([6],"true")))
        h.destination.write_bytes(b"occupied")
        deny("E_CONFLICT",lambda:apply(h,1))
        assert h.destination.read_bytes()==b"occupied"
    for filename,code in (("copy.ons","E_REVISION"),("copy.examples","E_EXAMPLES")):
        with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            home=Path(tmp);copy=home/"copy.ons"
            for ext in [".ons",".examples"]:copy.with_suffix(ext).write_bytes(ROOM.with_suffix(ext).read_bytes())
            h=use(copy,tmp)
            h.act(search(([6],"true")))
            bad=home/filename
            bad.write_bytes(bad.read_bytes()+b" ")
            deny(code,lambda:apply(h,1))
            assert not h.destination.exists()
    return dict(modelCalls=0,copies=proofs,rejections=result,library=digest(LIB),host=digest(EXE))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    p=OUT/"precheck.json"
    doc=check()
    if "--record" in sys.argv and not p.exists():seal(p,doc)
    assert doc==read(p)
    print("PASS",len(doc["copies"]),len(doc["rejections"]))
