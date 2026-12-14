"""Differential checks on signed values, unchanged identities and exact caller traces."""
from item_actions import *
import project_market as market
from random import Random
from time import perf_counter
from statistics import median
import subprocess

def check(w):
    # A retained session covers the whole project, not one visible page.
    args=market.materialize(w/"market")
    orig=files(args[0].parent)
    initial=call(BEFORE,"items",*args)
    assert call(EXE,"items",*args)==initial
    doc=contexts(args)
    session=initial["session"];token=["--session",session]
    assert doc["session"]==session and doc["total"]==4 and not doc["moreSites"]
    assert contexts(args[:3]+args[5:]+args[3:5])==doc
    page1=call(EXE,"items",*args,"--context",1,2)
    page2=call(EXE,"items",*args,*token,"--context",3,2)
    assert page1["moreSites"]and not page2["moreSites"]and page1["rows"]+page2["rows"]==doc["rows"]
    for r,prior in zip(doc["rows"],initial["rows"],strict=True):
        assert all(r[k]==v for k,v in prior.items())
        assert r["values"]==list(map(str,market.VALUES[label(r)]))and not r["moreValues"]
        old=r["values"][0]
        cmd=[*args,*token,"--set",r["site"],old,-70,"--at",1]
        preview=call(BEFORE,"preview-items",*cmd)
        assert preview==call(EXE,"preview-items",*cmd)
        assert r["consumers"]==[v for v in preview["affectedRoots"]if v["unit"]==0]
    assert [r["name"]for r in doc["rows"][2]["consumers"]]==["표시용","주함수"]
    changes=["--add",3,13,-20,"--at",3,"--set",1,814,99,"--add",2,9000,71]
    equivalent=["--set",3,13,-7,"--at",3,"--set",1,814,99,"--set",2,9000,9071]
    plan=call(EXE,"preview-items",*args,*token,*changes)
    absolute=call(BEFORE,"preview-items",*args,*token,*equivalent)
    assert plan["format"]=="omnis-item-plan/2"and absolute["format"]=="omnis-item-plan/1"
    assert plan["ticket"]!=absolute["ticket"]and plan["imageSha256"]==absolute["imageSha256"]
    assert [r.get("delta")for r in plan["changes"]]==["-20",None,"71"]
    assert [r["new"]for r in plan["changes"]]==["-7","99","9071"]
    out=w/"proposed";plain=w/"previous"
    assert plan==call(EXE,"save-items",*args,*token,*changes,"--expect",plan["ticket"],"--out",out)
    assert absolute==call(BEFORE,"save-items",*args,*token,*equivalent,"--expect",absolute["ticket"],"--out",plain)
    assert files(out)==files(plain)
    refused={}
    def no(name,error,verb,tail,argv=args):
        assert name not in refused
        dest=w/"forbidden"
        checked(EXE,verb,*map(str,[*argv,*tail,*(["--expect",plan["ticket"],"--out",dest]if verb=="save-items"else [])]),fail=error)
        assert not dest.exists()
        refused[name]=error
    no("sameNumbersDifferentOperation","E_EXPECT","save-items",[*token,*equivalent])
    no("differentDelta","E_EXPECT","save-items",[*token,*changes[:-1],70])
    no("noSession","E_ARGUMENT","save-items",changes)
    no("invalidSession","E_SNAPSHOT","save-items",["--session","0"*64,*changes])
    no("wrongOld","E_PRIOR","save-items",[*token,"--add",3,14,1,"--at",3])
    no("noDelta","E_ARGUMENT","preview-items",[*token,"--add",3,13])
    no("zero","E_SAME","save-items",[*token,"--add",3,13,0,"--at",1])
    no("ambiguous","E_MULTIPLE","save-items",[*token,"--add",3,13,-2])
    no("overlap","E_OVERLAP","save-items",[*token,*changes,"--set",3,13,66,"--at",3])
    for x in ("-0","3.0","+4","012","5e3","1/2"):
        no("bad"+x,"E_PATCH","save-items",[*token,"--add",3,13,x,"--at",1])
    for tag,code,fields in [
        ("zeroFirst","E_INDEX",["--context",0,1]),("tooMany","E_ARGUMENT",["--context",1,129]),
        ("unbound","E_ARGUMENT",["--context",3,1]),("missing","E_SITE",[*token,"--context",5,1]),
        ("filtered","E_ARGUMENT",["--context",1,2,"--match",814]),("alias","E_ARGUMENT",["--alias","판매","--context",1,1]),
        ("mixed","E_ARGUMENT",[*token,"--read",1,1,1,"--context",1,1]),
        ("twoPages","E_ARGUMENT",["--context",1,2,"--context",1,1])]:
        no(tag,code,"items",fields)
    changed=w/"stale.omni";changed.write_bytes(args[0].read_bytes()+b"\n")
    no("rebound","E_SNAPSHOT","items",[*token,"--context",3,1],[changed,*args[1:]])
    assert files(args[0].parent)==orig
    # A name in a string is not a reference. A shared root is displayed exactly once.
    usage=w/"other.omni"
    usage.write_bytes("""1 함수 표시 모듈:화면 범위:공개
1-1 출력 목록<정수>
1-2 반환 판매::수량()
2 함수 세번 모듈:화면 범위:공개
2-1 출력 목록<목록<정수>>
2-2 반환 [표시(),표시(),판매::수량()]
3 함수 안내 모듈:화면 범위:공개
3-1 출력 글자
3-2 반환 "판매::수량()"
""".encode())
    special=contexts([usage,*args[1:]])
    assert [[v["name"]for v in r["consumers"]]for r in special["rows"]]==[[],[],["표시","세번"],[]]
    # Compare against host exact integers and the previous compiler independently.
    rng=Random(48148)
    edge=[0,1,-1,2**53-1,2**53,-2**53,2**63-1,2**64-1,2**64,-2**64,10**270-1,-(10**270-1)]
    change=[-1,-1,1,2,1,-1,1,1,-1,1,1,-1]
    while len(edge)<128:
        edge.append(rng.randrange(-10**24,10**24))
        change.append(rng.randrange(1,10**20)*rng.choice([1,-1]))
    vals={k:list(v)for k,v in market.VALUES.items()}
    vals["판매::장부"]=edge+[7,11,72]
    big=market.materialize(w/"큰수",vals)
    info=contexts(big)
    book,=[row for row in info["rows"]if label(row)=="판매::장부"]
    assert book["moreValues"]and book["length"]==131 and book["values"]==list(map(str,edge))
    assert call(EXE,"items",*big,"--session",info["session"],"--read",book["site"],129,128)["row"]["values"]==["7","11","72"]
    tail=["--session",info["session"]]
    for i,(val,d)in enumerate(zip(edge,change),1):tail+=["--add",book["site"],val,d,"--at",i]
    large=call(EXE,"preview-items",*big,*tail)
    wanted=[x+d for x,d in zip(edge,change)]
    assert [v["new"]for v in large["changes"]]==list(map(str,wanted))
    largeout=w/"exact"
    assert call(EXE,"save-items",*big,*tail,"--expect",large["ticket"],"--out",largeout)==large
    vals["판매::장부"]=wanted+[7,11,72]
    oracle=market.materialize(w/"oracle",vals)
    for f in [oracle[4],oracle[6]]:
        assert digest(f)==digest(largeout/(read(f)["packageId"]+".ons"))
    assert digest(oracle[2])==digest(largeout/"omnis.lock")
    for tool in (EXE,BEFORE):
        assert call(tool,"run",largeout/"program.obc",market.ENTRY)==market.expected(vals)
    no("129","E_COUNT","preview-items",[*tail,"--add",book["site"],7,15,"--at",129],big)
    return dict(binary=digest(EXE),before=digest(BEFORE),refused=refused,large=large,context=doc,plan=plan,
                equivalent=absolute,shared=special,original=orig)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=check(Path(d))
    save("actions",r)
    print("PASS",len(r["refused"]),len(r["large"]["changes"]))
