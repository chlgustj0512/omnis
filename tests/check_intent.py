"""Development-only acceptance tests. These cases cannot be in the scored set."""
from intent_lab import *

def alternatives(p,c):
    a=flags(p)
    meta=lab.book(c)
    selected=meta["roles"][c["side"]]
    spec=ui.checks(meta,selected,c["index"]+1,c["new"]-c["amount"])
    g=go("goals",*a,*spec)
    result=lab.find(a,spec,g,c["amount"],c["new"])
    assert result["matches"]==2 and result["status"]=="ambiguous"
    saved=[]
    for row in result["candidates"]:
        if not row["pass"]:continue
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:
            home=Path(tmp)
            args=lab.command(a,g,row,c["amount"],c["new"])
            plan=go("preview-goals",*args,*spec)
            receipt=go("save-goals",*args,"--expect",plan["ticket"],"--out",home/"result",*spec)
            got=oracle(c,home,receipt,lambda *args,exe:call(*map(str,args),exe=exe))
            assert got["complete"]
            saved.append(got)
    x,y=saved
    assert x["diff"]!=y["diff"]and x["observed"]==y["observed"]and x["hashes"]!=y["hashes"]
    return saved

def tests(w):
    tmp=w/"control.obc"
    call("build",TOOLS/"요청근거.omni",tmp)
    assert tmp.read_bytes()==IMAGE.read_bytes()
    c=controls(w);p=w/"dev";a=flags(p)
    meta=lab.book(c);listing=go("literals",*a,"--context",1,128)
    index=ui.discover(meta,listing)
    def parse(q,answer=None):return ui.interpret(q,meta,index,IMAGE,go,answer)
    for text in ("출근과 퇴근 거리당","신출근 거리당","퇴근 대신 출근 거리당","출근 고정금 거리당",
                 "출근 거리당 인원당 한 번만","출근 구간","출근 거리당 말고","출근 거리당 제외"):
        assert parse(text+" 27원에서 31원으로 올려 줘.")["status"]!="intent",text
    for phrase in ("27.5원에서 31원으로","27달러에서 31원으로","31원으로 27원에서","27원에서 23원으로",
                   "27만원에서 31만원으로","27원 31원","-27원에서 31원으로","27원에서 31원으로 2번"):
        assert parse("출근 거리당 "+phrase+" 올려 줘.")["status"]!="intent",phrase
    for ans in ('{}','{"target":"출근","target":"퇴근","basis":"거리당"}','{"target":7,"basis":"거리당"}',
                'null','{"target":"출근","basis":"거리당","n":1}'):
        assert parse(DEVQ,ans)["status"]=="held"
    for k,unit in enumerate(("한 번만","인원당","거리마다","인원당 거리마다"),1):
        phrase="출근 "+unit+" 27원에서 31원으로"
        assert parse(phrase)["rule"]==k
        assert parse(phrase,wire(dict(target="출근",basis=unit)))["rule"]==k
    assert parse("단풍::정가 거리당 27에서 31로")["role"]=="앱::출근요금"
    assert parse("출근과 퇴근 거리당 27에서 31로",wire(dict(target="출근",basis="거리당")))["reason"]=="ask-target"
    assert parse(DEVQ,wire(dict(target="출근",basis=DEVQ)))["status"]=="held"
    assert ui.native(go,IMAGE,"구분","one 😀 한글","😀","한글",[["X"],["😀"]],[["한글"]])==[2,1]
    assert ui.native(go,IMAGE,"구분","가나다","가","다",[["가"],["가나"]],[["다"]])==[0,1]
    assert ui.native(go,IMAGE,"구분","가나다","나","거",[["나"]],[["거"]])==[1,0]
    assert ui.native(go,IMAGE,"차이",1,-3,[0,1],[])==[]
    rng=random.Random(101)
    xs=[rng.randrange(-10**15,10**15)for _ in range(23)]+[0,1,10**100]
    ys=list(reversed(xs))
    for k in range(1,5):
        for d in (0,-1,10**80):
            observed=ui.native(go,IMAGE,"차이",k,d,xs,ys)
            assert observed==[d*(1,x,y,x*y)[k-1]for x,y in zip(xs,ys)]
    assert ui.preview(a,meta,dict(listing,session="changed"),parse(DEVQ),IMAGE,go,[])==ui.hold("stale")
    swapped=deepcopy(meta);swapped["rules"][1:3]=swapped["rules"][1:3][::-1]
    assert ui.preview(a,swapped,listing,parse(DEVQ),IMAGE,go,[])==ui.hold("bad-rule")
    multi=dict(c,index=0,request="출근 한 번만 27원에서 31원으로")
    assert ui.preview(a,meta,listing,parse(multi["request"]),IMAGE,go,[])==dict(ui.hold("ambiguous"),matches=2)
    accepted=alternatives(p,multi)
    # The other role looks identical at (1,1) if only the overall total is checked.
    wrong=dict(c,request=DEVQ.replace("출근","퇴근"))
    with tempfile.TemporaryDirectory(dir=w)as f:
        r=episode(p,Path(f),wrong,"direct","none",None)
        assert r["check"]["saved"]and not r["check"]["complete"]and not r["check"]["scopeOK"]
        assert sum(r["check"]["observed"][::len(INPUTS)])==sum(expected(c,j,1,1)for j in (0,1))
    return dict(accepted=accepted,wrong=r["check"],binary=digest(EXE),image=digest(IMAGE),
                dev=c["files"],numericChecks=12*len(xs))
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        data=tests(Path(d))
    if "--record"in sys.argv:save("checks",data)
    assert read(OUT/"checks.json")==data
    print("PASS",len(data["accepted"]),data["numericChecks"])
