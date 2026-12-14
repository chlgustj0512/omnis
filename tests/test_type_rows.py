"""Check raw OBC type rows, continuation windows, long UTF-8 names and forged checkers."""
from test_type_table import (EXE,BEFORE,OLD_BUILD,ROOT,OUT,checked,digest,save,get,setup,body,Path,
                              tempfile,sys,patch,json)
from decode_instructions import decode
from hashlib import sha256
from source_fixture import pin
from collections import Counter

def panel(p,info=None):
    raw=p.read_bytes()
    ref={}
    doc=decode(raw,table_trace=ref)
    data=json.loads(checked(EXE,"profile",p,"--types").stdout)
    assert data.pop("typeTable")==ref,(p,ref)
    assert data==json.loads(checked(EXE,"profile",p).stdout)
    assert p.read_bytes()==raw and digest(p)==data["sha256"]
    if info:
        assert info["typeReader"]=="omnis"
        assert [info["type"+k.title()]for k in ("bytes","words","chunks")]==[ref[k]for k in ("bytes","words","chunks")]
    at=ref["offset"]
    for row in ref["rows"]:
        if row["family"]=="record":
            assert all(1<=t<len(ref["rows"])+6 for name,t in row["fields"])
        assert row["bytes"]>=2
    assert at+ref["bytes"]<=len(raw)-64
    return ref,doc,None

def varint(n):
    b=bytearray()
    while n>=128:b.append(128+n%128);n>>=7
    b.append(n)
    return bytes(b)
def seal(data):return data+sha256(data).hexdigest().encode()

def boundaries(w):
    # A real registration with an unused record lets us vary only its name
    # encoding without changing program instructions or record references.
    src=w/"이름.omni";out=w/"이름.obc"
    src.write_bytes(pin("1 묶음 R\n1-1 칸 가 종류:정수\n2 함수 main\n2-1 출력 정수\n2-2 반환 1","boundary",1,True).encode())
    checked(EXE,"build",src,out)
    ref=panel(out)[0]
    raw=out.read_bytes()[:-64];a=ref["offset"];b=a+ref["bytes"]
    assert raw[a:b]==bytes([7,5,1,82,1,3])+"가".encode()+b"\x01"
    def table(name,field):
        return b"\x07\x05"+varint(len(name))+name+b"\x01"+varint(len(field))+field+b"\x01"
    f=w/"표.obc";valid=[];bad={}
    for n,m in ((123,128),(123,16384),(124,128),(125,16384),(126,127),(127,128),(128,129),
                (255,255),(4096,130),(16383,129),(16384,16384),(65536,120)):
        name=b"R"*n
        field="한".encode()*(m//3)+b"b"*(m%3)
        data=table(name,field)
        f.write_bytes(seal(raw[:a]+data+raw[b:]))
        item=panel(f)[0]
        assert item["rows"][0]["fields"]==[[field.decode(),1]] and item["rows"][0]["name"]==name.decode()
        assert checked(EXE,"run",f).stdout.strip()==checked(BEFORE,"run",f).stdout.strip()==b"1"
        valid.append(dict(record=n,field=m,bytes=len(data),chunks=item["chunks"],sha256=digest(f)))
    original=raw[a:b]
    tests={"lowCount":b"\x05","highCount":varint(4097),"zeroExtension":b"\x87\x00"+original[1:],
         "overlong":b"\x81\x80\x80\x01","fourth":b"\x81\x80\x80\x80","kind":b"\x07\x14",
         "noBits":b"\x07\x00\x80\x01","noArray":b"\x07\x13\x01\x00","noTask":b"\x07\x06\x01\x04",
         "nullItem":b"\x07\x04\x00\x00","selfItem":b"\x07\x04\x06\x00","nextItem":b"\x07\x04\x07\x00",
         "extraValue":b"\x07\x01\x01\x04","missingFailure":b"\x07\x03\x01\x00",
         "badObservation":b"\x07\x02\x01\x01","emptyRecord":table(b"",b"x"),
         "emptyField":table(b"R",b""),"nfdName":table("가".encode(),b"x"),"badUtf":table(b"R",b"\xf9"),
         "nullByte":table(b"a\x00",b"x"),"badFieldType":original[:-1]+b"\x07",
         "zeroFieldType":original[:-1]+b"\x00","oversized":b"\x07\x05"+varint(1048577),
         "fieldCount":original[:4]+varint(4096),"duplicate":b"\x07\x05\x01R\x02\x01x\x01\x01x\x01"}
    files={k:seal(raw[:a]+x+raw[b:]) for k,x in tests.items()}
    for i in range(len(original)):files["cut"+str(i)]=seal(raw[:a+i])
    for label,data in files.items():
        f.write_bytes(data)
        for exe in (EXE,BEFORE):
            checked(exe,"check",f,fail="E_OBC")
        checked(EXE,"profile",f,"--types",fail="E_OBC")
        bad[label]=digest(f)
    for opts in (["--types","--types"],["--types","--why"],["--why","--types"]):
        checked(EXE,"profile",out,*opts,fail="E_ARGUMENT")
    return dict(valid=valid,invalid=bad)

def overrides(w):
    source=(EXE.parent/"contracts.omni").read_text("utf8")
    src=w/"changed.omni";sample=ROOT/"examples/tasks/게임입력전달.omni";results={}
    target=w/"refused.obc"
    for i,(name,old,new,err) in enumerate([
        ("missing","966 함수 조각읽기","966 함수 다른이름","E_NAME"),
        ("offset","offset:start,size:size","offset:start+1,size:size","E_OBC"),
        ("size","offset:start,size:size","offset:start,size:0","E_OBC"),
        ("value","목록.추가(cells,cell)","목록.추가(cells,숫자칸(offset:cell.offset,size:cell.size,number:n+1,step:cell.step))","E_OBC"),
        ("role","목록.추가(cells,cell)","목록.추가(cells,숫자칸(offset:cell.offset,size:cell.size,number:n,step:0))","E_OBC"),
        ("length","used:pos,cells:cells","used:pos-1,cells:cells","E_OBC"),
        ("count","phase:phase,total:total,index:index","phase:phase,total:total+1,index:index","E_OBC"),
        ("state","phase:phase,total:total,index:index","phase:1,total:total,index:index","E_OBC"),
        ("overflow","목록.추가(cells,cell)","목록.추가(cells,숫자칸(offset:cell.offset,size:cell.size,number:1048577,step:cell.step))","E_BIND_PROFILE"),
        ("empty","used:pos,cells:cells","used:pos,cells:[]","E_BIND_PROFILE")]):
        assert source.count(old)==1,(name,source.count(old))
        src.write_bytes(source.replace(old,new).encode())
        image=w/f"changed{i}.obc";checked(ROOT/"build/omnis.exe","build",src,image)
        checked(EXE,"build",sample,target,"--checker",image,fail=err)
        assert not target.exists()
        results[name]=[digest(image),err]
    old=w/"legacy.obc";new=w/"default.obc"
    a=json.loads(checked(EXE,"build",sample,old,"--using",OLD_BUILD.parent,"--stats").stdout)
    b=json.loads(checked(EXE,"build",sample,new,"--stats").stdout)
    assert a["typeReader"]=="legacy"and a["typeWords"]==0 and b["typeReader"]=="omnis"
    assert old.read_bytes()==new.read_bytes()
    return dict(rejected=results,legacy=digest(old))

def run(w):
    raw=body.panel
    by_sha={}
    def compare(p,stats=None):
        value,doc=raw(p,stats)
        by_sha[digest(p)]=panel(p,stats)[0]
        return value,doc
    with setup(),patch.multiple(body,panel=compare,mutable=lambda w:{}):
        data=body.run(w)
    assert data["cases"]==get("evidence")["cases"]
    refs={k:by_sha[v["report"]["sha256"]] for k,v in data["cases"].items()}
    families=Counter(row["family"]for x in refs.values()for row in x["rows"])
    summary=dict(files=len(refs),words=sum(r["words"]for r in refs.values()),
                 chunks=sum(r["chunks"]for r in refs.values()),families=dict(families))
    return dict(binary=digest(EXE),tables=refs,summary=summary,
                boundaries=boundaries(w),overrides=overrides(w))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=run(Path(d))
    save("tables",result)
    print("PASS",result["summary"])
