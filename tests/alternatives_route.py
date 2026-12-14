"""Run actual edits, validate witnesses against independent outputs and test refusal paths."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from itertools import combinations
import json,subprocess,sys
from trial_route import ROOT,OUT,EXE,prior,read,seal,digest
from witness_route import LIB,PART,reference
from native_echo import run,pin,pack,command
import alternative_review as tool
from alternative_review import compare,Reject

SOURCE=PART.with_name("열람실.omni")
ROOM=OUT/"열람실.ons"
SHOP=prior.OUT/"식당요금.ons"
STATE=prior.OUT/"검산.ons"
ITEMS=OUT/"alternatives.json"

def proposal(site,old,new):
    return dict(site=site,old=old,new=new)

def designs():
    def fee(*ids):return [proposal(i,"0","500") for i in ids]
    yield ("요금",SHOP,["테라스 인당","테라스 정액","안쪽 정액","두 곳 정액"],
           [fee(2),fee(3),fee(7),fee(3,7)])
    def word(i):return proposal(i,"","예약")
    toggle=proposal(1,"false","true")
    yield ("열람실",ROOM,["창가 첫 칸","창가 둘째 칸","안쪽","조명","창가와 조명","주함수만"],
           [[word(8)],[word(9)],[word(7)],[toggle],[word(8),toggle],[proposal(4,"true","false")]])
    yield ("상태",STATE,["미확인 사유","실패 사유","누적 시작값"],
           [[proposal(3,"대기","재확인")],[proposal(2,"범위 밖","한도 초과")],[proposal(5,"0","1")]])

def check(record=False):
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        home=Path(tmp)
        p=home/ROOM.name
        pack(SOURCE,p)
        # A new pack intentionally receives fresh identities. Compare the entire
        # canonical function bodies by qualified name, then pin the actual original.
        def bodies(path):
            groups=[]
            for line in run("show",path).decode().splitlines():
                pos,body=line.split(" ",1)
                if "-" not in pos:groups.append([])
                groups[-1].append((pos.partition("-")[2],body))
            return sorted(groups)
        assert bodies(p)==bodies(ROOM)
        pin(ROOM,p.with_suffix(".examples"),[(r,[s]) for s in ["거짓","참"] for r in ["창가자리","안쪽자리","조명"]])
        assert digest(p.with_suffix(".examples"))==digest(ROOM.with_suffix(".examples"))
        bundle={}
        for title,p,labels,plans in designs():
            x=p.with_suffix(".examples")
            original=digest(p),digest(x)
            doc=compare(EXE,LIB,*command(p,x),plans,temp=home)
            assert doc["reportSha256"]==tool.digest_data({k:v for k,v in doc.items() if k!="reportSha256"})
            assert len(doc["columns"])==len(plans)+1
            assert len(doc["commands"])==3+4*len(plans)
            assert all(doc["commands"].count(k)==len(plans) for k in (
                "plan-value","edit-value","verify-value","compare-examples"))
            assert reference([r["labels"] for r in doc["rows"]])==f'성공({doc["witnesses"]})'
            for a,b in combinations(range(len(plans)+1),2):
                same=any(a in g and b in g for g in doc["sameOnExamples"])
                for chosen in (doc["rows"],[doc["rows"][k-1] for k in doc["witnesses"]]):
                    assert all(r["outputs"][a]==r["outputs"][b] for r in chosen)==same
            assert original==(digest(p),digest(x))
            bundle[title]=dict(labels=["원본",*labels],report=doc)
        restaurant,library,states=(d["report"] for d in bundle.values())
        assert restaurant["witnesses"]==[3,6]
        for i,n in enumerate([0,1,8]):
            flat="500" if n else "0"
            assert restaurant["rows"][2*i]["outputs"]==["0","0","0",flat,flat]
            assert restaurant["rows"][2*i+1]["outputs"]==["0",str(500*n),flat,"0",flat]
        assert library["sameOnExamples"]==[[0,6],[1,2],[3],[4],[5]]
        assert library["witnesses"]==[4,5,6]
        assert library["rows"][3]["outputs"][1:3]==['"예약"','"예약"']
        assert states["witnesses"]==[3,4,5]
        assert len(set(r["states"][0] for r in states["rows"][:4]))==4
        assert states["rows"][4]["states"]==states["rows"][7]["states"]
        assert set(home.iterdir())=={home/ROOM.name,(home/ROOM.name).with_suffix(".examples")}
        return bundle

def guards():
    path=SHOP.with_suffix(".examples")
    origin=digest(SHOP),digest(path)
    item=proposal(2,"0","500")
    errors=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        home=Path(tmp)
        def denied(code,fn):
            try:fn()
            except Reject as exc:
                assert str(exc)==code,(code,str(exc))
                errors.append(code)
            else:raise AssertionError(code)
        args=command(SHOP,path)
        for val,code in (([],"E_ALTERNATIVES"),([[]],"E_CHANGES"),([[item]]*16,"E_ALTERNATIVES"),
            ([[item]*9],"E_CHANGES"),([[item,item]],"E_DUPLICATE"),([[item],[item]],"E_REPEATED"),
            ([[dict(item,extra=2)]],"E_CHANGE"),([[dict(item,site=True)]],"E_SITE"),
            ([[dict(item,site=0)]],"E_SITE"),([[dict(item,site=999)]],"E_SITE"),
            ([[dict(item,new="0")]],"E_UNCHANGED"),([[dict(item,old="1")]],"E_OLD"),
            ([[dict(item,new=500)]],"E_VALUE"),([[dict(item,new="a\x00b")]],"E_VALUE"),
            ([[item],[dict(item,new="not-an-integer")]],"E_PATCH")):
            denied(code,lambda:compare(EXE,LIB,*args,val,temp=home))
            assert not list(home.iterdir())
        for pos,code in [(1,"E_REVISION"),(3,"E_EXAMPLES")]:
            invalid=list(args);invalid[pos]="0"*64
            denied(code,lambda:compare(EXE,LIB,*invalid,[[item]],temp=home))
        s=tool.PinnedSession(EXE,*args)
        denied("E_WITNESS_IMAGE",lambda:tool.select(s,SHOP,[[1,2]]))
        for answer,code in (("[]","E_PAIR_LOST"),("[2,1]","E_PAIR_SELECTION"),("[1,2]","E_PAIR_REDUNDANT"),
                            ("[true]","E_PAIR_SELECTION"),("[0]","E_PAIR_SELECTION")):
            with patch.object(s,"run",return_value=f"성공({answer})"):
                denied(code,lambda:tool.select(s,LIB,[[1,2],[1,2]]))
        original=tool.PinnedSession.observe_inputs
        def tamper(self,*argv,**kwargs):
            result=original(self,*argv,**kwargs)
            if argv:result["results"][0]["changed"]=not result["results"][0]["changed"]
            return result
        with patch.object(tool.PinnedSession,"observe_inputs",tamper):
            denied("E_STATE",lambda:compare(EXE,LIB,*args,[[item]],temp=home))
        assert not list(home.iterdir())
    assert origin==(digest(SHOP),digest(path))
    return dict(rejected=errors,count=len(errors),originals= list(origin),publishedCopies=0)

def verify(record=False):
    for file,result in ((ITEMS,check(record)),(OUT/"guard.json",guards())):
        if record and not file.exists():seal(file,result)
        assert read(file)==result
    print("PASS",len(read(ITEMS)),read(OUT/"guard.json")["count"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    verify("--record" in sys.argv)
