"""Independent raw function table check. Negative images have renewed checksums."""
from test_signatures import (EXE,BEFORE,OLD_BUILD,ROOT,OUT,checked,digest,save,get,setup,
                             body,Path,tempfile,sys,patch,json)
from test_type_rows import varint,seal
from source_fixture import pin
import test_type_rows as types
from decode_instructions import decode
from collections import Counter

def panel(p,stats=None):
    raw=p.read_bytes();r={};tt={}
    decoded=decode(raw,function_trace=r,table_trace=tt)
    profile=json.loads(checked(EXE,"profile",p,"--functions").stdout)
    assert profile.pop("functionTable")==r
    assert profile==json.loads(checked(EXE,"profile",p).stdout)
    assert r["offset"]==tt["offset"]+tt["bytes"]
    assert digest(p)==profile["sha256"] and p.read_bytes()==raw
    assert r["bytes"]==sum(item["bytes"]for item in r["rows"])+len(varint(len(r["rows"])))
    if stats:
        assert stats["functionReader"]=="omnis" and len(r["rows"])==stats["keptFunctions"]
        assert all(stats["function"+k.title()]==r[k]for k in ("words","chunks","bytes"))
    for row in r["rows"]:
        assert row["instructions"]>0 and all(1<=t<6+len(tt["rows"])for t in [row["result"],*row["inputs"],*row["locals"]])
    assert sum(x["instructions"]for x in r["rows"])==sum(decoded["counts"].values())
    return r

def boundaries(w):
    p=w/"F.omni";out=w/"F.obc";f=w/"edge.obc"
    p.write_bytes(pin("1 함수 F 모듈:M 범위:공개\n1-1 입력 x 종류:정수\n1-2 출력 정수\n1-3 반환 x","h",1,True).encode())
    checked(EXE,"build",p,out)
    ref=panel(out);raw=out.read_bytes()[:-64];a=ref["offset"];b=a+ref["bytes"]
    def table(name=b"F",mod=b"M",local=1):
        return (b"\x01"+varint(len(name))+name+b"\x00\x03"+varint(len(mod))+mod+
             b"\x01\x01"+varint(local)+b"\x01"*local+b"\x00\x05")
    orig=raw[a:b];assert orig==table()
    good=[];bad={}
    for n,m,slots in [(122,128,1),(123,16384,1),(124,129,1),(125,16384,1),(127,1,1),(128,1,1),
                      (16383,20,1),(16384,1,1),(65536,5,1),(1,1,127),(1,1,128),(1,1,256)]:
        name=b"f"*n;module="한".encode()*(m//3)+b"x"*(m%3)
        section=table(name,module,slots)
        f.write_bytes(seal(raw[:a]+section+raw[b:]))
        checked(BEFORE,"check",f)
        item=panel(f)
        assert len(item["rows"][0]["locals"])==slots-1
        assert item["rows"][0]["inputs"]==[1] and item["rows"][0]["name"]==name.decode()
        good.append(dict(name=n,module=m,slots=slots,chunks=item["chunks"],file=digest(f)))
    damage={k:seal(raw[:a]+x+raw[b:])for k,x in [
        ("count",varint(4097)),("overlong",b"\x81\x00"+orig[1:]),("empty",table(b"")),
        ("nfd",table("가".encode())),("badText",table(b"\xf9")),("null",table(b"a\x00b")),
        ("oversize",b"\x01"+varint(1048577)),("module",table(mod=b"")),("colon",table(mod=b"x:z")),
        ("noSlots",table(local=0)),("slots",table(local=257))]}
    for k,at,n in (("origin",3,4096),("scope",4,4),("result",7,0),("resultMax",7,6),
                   ("params",8,17),("noLocalType",10,0),("badType",10,6),("iterators",11,4097),
                   ("emptyBody",12,0),("tooLong",12,1048577)):
        damage[k]=seal(raw[:a+at]+varint(n)+raw[a+at+1:])
    for i in range(len(orig)):damage["cut"+str(i)]=seal(raw[:a+i])
    for k,data in damage.items():
        f.write_bytes(data)
        for exe in (BEFORE,EXE):checked(exe,"check",f,fail="E_OBC")
        assert not checked(EXE,"profile",f,"--functions",fail="E_OBC").stdout
        bad[k]=digest(f)
    for more in (["--types"],["--why"],["--functions"]):
        checked(EXE,"profile",out,"--functions",*more,fail="E_ARGUMENT")
    return dict(valid=good,invalid=bad)

def wrong_reader(w):
    src=(EXE.parent/"contracts.omni").read_text("utf8")
    p=w/"change.omni";demo=ROOT/"examples/tasks/게임입력전달.omni"
    target=w/"refused.obc";rejected={}
    for j,(tag,s,v,code)in enumerate([
        ("noReader","982 함수 조각읽기","982 함수 새이름","E_NAME"),
        ("role","start:pos,phase:phase))\n982","start:pos,phase:1))\n982","E_OBC"),
        ("words","used:pos,words:words","used:pos,words:[]","E_BIND_PROFILE"),
        ("size","used:pos,words:words","used:pos+1,words:words","E_OBC"),
        ("count","total:total, index:index","total:total+1, index:index","E_OBC"),
        ("final","phase:phase,total:total, index:index","phase:1,total:total, index:index","E_OBC"),
        ("params","index:index,params:params,left:left","index:index,params:1,left:left","E_OBC"),
        ("bound","index:index,params:params,left:left","index:index,params:17,left:left","E_BIND_PROFILE")]):
        assert src.count(s)==1,(s,src.count(s))
        p.write_bytes(src.replace(s,v).encode());image=w/f"alt{j}.obc"
        checked(ROOT/"build/omnis.exe","build",p,image)
        checked(EXE,"build",demo,target,"--checker",image,fail=code)
        assert not target.exists()
        rejected[tag]=[digest(image),code]
    p=w/"prior.obc";q=w/"current.obc"
    a=json.loads(checked(EXE,"build",demo,p,"--using",OLD_BUILD.parent,"--stats").stdout)
    b=json.loads(checked(EXE,"build",demo,q,"--stats").stdout)
    assert a["typeReader"]=="omnis" and a["functionReader"]=="legacy" and b["functionReader"]=="omnis"
    assert q.read_bytes()==p.read_bytes()
    return dict(rejected=rejected,legacy=digest(p))

def run(w):
    original=body.panel;by_sha={}
    def compare(p,stats=None):
        value,doc=original(p,stats)
        by_sha[digest(p)]=panel(p,stats)
        return value,doc
    with setup(),patch.multiple(body,panel=compare,mutable=lambda w:{}):
        data=body.run(w)
    assert data["cases"]==get("evidence")["cases"]
    refs={k:by_sha[v["report"]["sha256"]] for k,v in data["cases"].items()}
    rows=[r for d in refs.values()for r in d["rows"]]
    summary=dict(files=len(refs),functions=len(rows),words=sum(v["words"]for v in refs.values()),
        chunks=sum(v["chunks"]for v in refs.values()),inputs=sum(len(v["inputs"])for v in rows),
        locals=sum(len(v["locals"])for v in rows),instructions=sum(v["instructions"]for v in rows),
        versions=dict(Counter(str(c["report"]["version"])for c in data["cases"].values())))
    return dict(binary=digest(EXE),summary=summary,tables=refs,boundaries=boundaries(w),overrides=wrong_reader(w))
def types_again(w):
    with patch.multiple(types,setup=setup,get=get,EXE=EXE,BEFORE=BEFORE):
        return types.run(w)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for name in sys.argv[1:]or ["functions","tables"]:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
            r=(run if name=="functions"else types_again)(Path(d))
        save(name,r)
        print("PASS",name,r["summary"],flush=True)
