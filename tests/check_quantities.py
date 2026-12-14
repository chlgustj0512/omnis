"""Development-only counterexample, negative cases and VM compatibility."""
from quantities_lab import *
import check_equivalence as eq
import unicodedata
def test(w):
    p=w/"diagnostic";c=counterexample(p);q=c["request"]
    pkg=p/"unit0.ons";u=p/"unit0.units";v=p/"unit0.words"
    raw=v.read_bytes()
    def check(basis,fail=None,pin=None):
        return invoke("quantities",pkg,"--check",u,"--words",v,"--basis",basis,
                      "--expect",pin or digest(v),fail=fail)
    labels=[["상자","박스","box"],["주","week"]]
    source=TOOLS/"수량근거.omni"
    obc=w/"probe.obc"
    call("build",source,obc,exe=EXE)
    assert digest(obc)==digest(EXE.parent/"quantities.obc")
    cases=[]
    for text,k,e in [("한 번만",1,0),("박스당",2,0),("per week",3,0),("주당 per box",4,0),
                    ("박스 하나를 한 주 맡길 때마다",4,0),("주와 무관하게 상자마다",2,2),
                    ("box에 상관없이 주당",3,1),("주당·상자당",4,0),("상자당 하루마다",0,0),
                    ("박스당 박스당",0,0),("한 주",0,0),("상자당 말고 주당",0,0),("상자당 그리고 주당",0,0),
                    ("박스 하나를 주 맡길 때마다",0,0),("상자당과 주당",0,0),("per BOX",0,0),("기본료 주마다",0,0)]:
        r=check(text)
        assert r["engine"]==digest(obc)and (r["rule"],r["excluded"])==(k,e),r
        assert len(r["candidates"])==([0,1,1,1,3][k])
        val=invoke("run",obc,"수량::결정","--arg",wire(text),"--arg",wire(labels[0]),"--arg",wire(labels[1]))
        assert val==k+3*bool(e)
        cases.append([text,k,e])
    poison=[]
    for name,a,b in [("same word","week","box"),("axis unit","상자","달"),("wrong order",None,None),
                     ("unicode","박스",unicodedata.normalize("NFD","박스")),("syntax","week","a:b")]:
        lines=raw.decode().splitlines()
        v.write_bytes(raw.replace(a.encode(),b.encode())if a else ("\n".join([lines[0],lines[2],lines[1]])+"\n").encode())
        check("상자당","E_QUANTITY_WORDS")
        poison.append(name)
    v.write_bytes(raw+b"# changed\n");check("상자당","E_QUANTITY_STALE",digest_bytes(raw))
    v.write_bytes(raw)
    original=u.read_bytes()
    u.write_bytes(original+b"# stale contract\n");check("상자당","E_QUANTITY_STALE");u.write_bytes(original)
    u.write_bytes(original.replace(read(pkg)["revision"].encode(),b"0"*64));check("상자당","E_UNIT_STALE");u.write_bytes(original)
    check(unicodedata.normalize("NFD","상자당"),"E_QUANTITY_WORDS")
    def inspect(text,answer=None,run=invoke):
        reply=lambda *xs:wire({"target":"보관","basis":answer})
        return adapter.inspect(p,text,IMAGE,run,[],"quote-units"if answer is not None else "units",reply)
    for bad in ("박스 하나","한 주","한 주 맡길 때마다","","상자당","박스당"):
        assert inspect(q,bad)["status"]!="review"
    for bad in (q.replace("63원","63점").replace("66원","66점"),q.replace("한 주","한 달"),q.replace("보관","보관 운송"),
                q.replace("바꿔","내려"),q.replace("63","-63"),q.replace("63","063"),q+" 운송도 변경해 줘.",q.replace("63원","63점")):
        assert inspect(bad)["status"]!="review"
    def changed(*args):
        r=invoke(*args)
        if args[0]=="quantities":v.write_bytes(raw+b"# later\n")
        return r
    assert inspect(q,run=changed)["reason"]=="stale-registration"
    v.write_bytes(raw)
    def wrong(*args):
        r=invoke(*args)
        if args[0]=="quantities":r["candidates"]=check("상자당")["candidates"]
        return r
    assert inspect(q,run=wrong)["reason"]=="outside-units"
    results={}
    for a in ARMS:
        with tempfile.TemporaryDirectory(dir=w)as home:
            def mock(*args):return dict(answer=wire(dict(target="보관",basis=cases[4][0])),input=1,output=1,requestHash="mock")
            r=episode(p,Path(home),c,a,"mock",mock)
            assert r["check"]["complete"]==(a in ("units","quote-units"))
            results[a]=r["check"]
    assert signature(p)==c["files"]
    return dict(binary=digest(EXE),program=digest(obc),cases=cases,malformed=poison,oldCase=results,files=c["files"])
def digest_bytes(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()
def old(w):
    with patch.object(last,"EXE",EXE),patch.object(eq,"EXE",EXE):
        r=eq.test(w)
    assert r==dict(read(last.OUT/"checks.json"),binary=digest(EXE))
    return digest(last.OUT/"checks.json")
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        result=test(Path(d))
        print("PASS interpreter, identity, scope and mutation checks",flush=True)
        result["equivalence"]=old(Path(d))
    previous()
    if "--record"in sys.argv:driver.sealed(OUT/"checks.json",result)
    assert result==read(OUT/"checks.json")
    print("PASS",len(result["cases"]))
