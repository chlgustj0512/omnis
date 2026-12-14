"""Verify each trace row against an independent decode, including real source coordinates."""
from test_operand import (EXE,BEFORE,ROOT,PRIOR,OUT,OLD_BUILD,read,get,save,trace,checked,Path,json,
                          tempfile,setup,stats,digest,sha256,sys,links,base)
from source_fixture import pin,fixed_id
from decode_instructions import decode,SYMBOLS
from operand_lookup import Lookup,wire,key
from review_fold_file import sample
from collections import Counter

SAMPLE=ROOT/"src/tools/별나누기.omni"
def star(i):return fixed_id(f"share-stars/1/{i}")
def verify(binary,doc,rows):
    assert doc["artifactSha256"]==digest(binary)
    v=Lookup(wire(doc),key(wire(doc)))
    assert doc["target"]==doc["selected"]["id"]
    slot=doc["selected"].get("slot")
    actual=[]
    for pc,site,line,t,data,args in doc["rows"]:
        item=doc["sites"][site-1].copy()
        assert item.pop("site")==site
        actual.append(dict(slot=slot,pc=pc,origin=item,line=line,type=t,data=data,inputs=args))
        result=v.resolve(v.stamp,wire(dict(pc=pc)))
        assert result["site"]["site"]==site and result["value"]==data
    assert actual==[row for row in rows if row["slot"]==slot]
    assert {r[1]for r in doc["rows"]}==set(range(1,1+len(doc["sites"])))
    assert set(dict(doc["types"]))=={t for r in doc["rows"]for t in [r[3],*r[5]]}

def build(w,source,opts=()):
    a=w/"now.obc";b=w/"prior.obc"
    checked(BEFORE,"build",source,b,*opts)
    with setup():report=stats(EXE,source,a,*opts)
    assert a.read_bytes()==b.read_bytes()
    rows=[];obj=decode(a.read_bytes(),rows)
    for k,name in enumerate(("literalRows","unaryRows","binaryRows")):
        assert report[name]==sum(len(row["inputs"])==k for row in rows)
    return a,rows,obj,report

def queries(w):
    views={};perf={};out={}
    def case(tag,src,opts,targets):
        folder=w/tag;folder.mkdir()
        binary,rows,_,_=build(folder,src,opts)
        before={p:digest(p)for p in [src,*opts]if isinstance(p,Path)}
        files=list(folder.iterdir())
        for name,uid in targets.items():
            args=["layout",src,*opts,"--operands",uid]
            code,raw,err,perf[name]=sample([EXE,*args])
            assert not code and not err
            doc=json.loads(raw)
            assert doc==json.loads(checked(EXE,*args[:-1],uid.upper()).stdout)
            verify(binary,doc,rows)
            views[name]=doc
        assert files==list(folder.iterdir()) and all(digest(p)==h for p,h in before.items())
    case("stars",SAMPLE,[],dict(stars=star(1),lights=star(2),signal=star(3),main=star(4)))
    for j,name,expected in [(1,"별나누기","9/4"),(2,"표시등","0b00101"),(3,"신호","모름"),(4,"주함수","9/4")]:
        answer=checked(EXE,"go",SAMPLE,name).stdout.decode().strip()
        assert answer==checked(BEFORE,"run",w/"stars/now.obc",name).stdout.decode().strip()==expected
        out[name]=answer
    assert not views["main"]["rows"] and views["main"]["selected"]["reason"]=="local"
    opts=trace.example()[1:]
    summary=json.loads(checked(EXE,"layout",links.SAMPLE,*opts).stdout)
    targets={r["function"]+str(r["unit"])+str(r["declaration"]):r["id"]for r in summary["functions"]}
    case("linked",links.SAMPLE,opts,targets)
    assert any(views[k]["selected"]["reason"]=="omitted"and not views[k]["rows"]for k in targets)
    for n in (3,24,97):
        src=w/("values"+str(n)+".omni")
        numbers=[1000+i for i in range(n)]
        numbers[0]=numbers[-1]=777
        code="1 함수 조사\n1-1 output list<integer>\n1-2 반환 ["+",".join(map(str,numbers))+"]"
        tag="list"+str(n)
        src.write_bytes(pin(code,tag,1,True).encode())
        case(tag,src,[],{tag:fixed_id(f"{tag}/1/1")})
        assert [int(r[4])for r in views[tag]["rows"]]==numbers
    refused=[]
    for opts,err in [([],"E_ARGUMENT"),(["1-2"],"E_ID"),([fixed_id("absent")],"E_LAYOUT_ID"),
        ([fixed_id("share-stars/1/1-2")],"E_LAYOUT_ID"),([star(1),"--summary"],"E_ARGUMENT"),
        ([star(1),"--callers",star(1)],"E_ARGUMENT"),([star(1),"--operands",star(2)],"E_ARGUMENT")]:
        checked(EXE,"layout",SAMPLE,"--operands",*opts,fail=err)
        refused.append(err)
    return dict(binary=digest(EXE),source=digest(SAMPLE),views=views,answers=out,profile=perf,refused=refused)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=queries(Path(d))
    save("operand-view",result)
    print("PASS",result["answers"],len(result["views"]))
