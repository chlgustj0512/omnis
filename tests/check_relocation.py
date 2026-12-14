"""Replay the prior RV64 checks, independently decode offsets, check long hops."""
from pathlib import Path
from unittest.mock import patch
import tempfile, sys, json
from build_relocation import BASE, BIN, DEST, PARENT, ADDRESS, ROOT, digest, execute
from check_readback import read, driver
import check_encoding as old
import native_encoding as native

def previous():
    export,evaluate=old.export,old.evaluate
    with patch.multiple(old,BIN=BIN,DEST=DEST,PARENT=PARENT,
                        export=lambda w:export(w,BIN),evaluate=lambda chk,x:evaluate(chk,x,BIN)):
        report=old.report()
    assert report==dict(read(old.REPORT),compiler=digest(BIN),parent=digest(PARENT))
    with patch.multiple(native,BIN=BIN,PARENT=PARENT):
        result=native.test()
    assert result==dict(read(old.BASE/"native.json"),compiler=digest(BIN),reference=digest(PARENT))
    return report,result


def signed(v,width):
    return v-(1<<width) if v>>(width-1) else v


def decoded(word):
    op=word&127
    if op==111:
        return signed((word>>31<<20)|(word&0xff000)|((word>>20&1)<<11)|((word>>21&1023)<<1),21)
    if op==99:
        return signed((word>>31<<12)|((word>>7&1)<<11)|((word>>25&63)<<5)|((word>>8&15)<<1),13)
    return None


def boundary(w):
    image=w/"address.obc"
    execute(BIN,"build",ADDRESS,image)
    assert digest(image)==digest(DEST/image.name.replace("address","relocation"))
    cases=[]
    def test(fn,base,nums,want):
        r=execute(BIN,"run",image,"주소::"+fn,"--arg",base,"--arg",json.dumps(nums))
        if isinstance(want,list):
            assert r.startswith("성공(") and json.loads(r[3:-1])==want,r
        else:
            assert r=='실패("'+want+'")',r
        cases.append(dict(fn=fn,base=base,nums=nums,expected=want))
    top=1048576
    for base,nums,want in [
        (0,[],[]),(4,[0,0,2,7],[4,4,12,40]),(0,[262144],[top]),(top,[0],[top]),
        (-4,[],"E_RV_BASE"),(2,[1],"E_RV_BASE"),(top,[1],"E_RV_LIMIT"),
        (0,[1,-1],"E_RV_LENGTH"),(4,[10**30],"E_RV_LIMIT"),(0,[1]*128,list(range(4,513,4)))]:
        test("위치표",base,nums,want)
    for size,nums,want in [
        (top,[0,0,top-4,0,top-4,0,1,0,4092,1,4096,0,0,4,4],[top-4,4-top,4092,-4096,0]),
        (8,[],[]),(0,[],"E_RV_SIZE"),(2,[],"E_RV_SIZE"),(top+4,[],"E_RV_SIZE"),
        (8,[0,0,8],"E_RV_ADDRESS"),(8,[0,-4,4],"E_RV_ADDRESS"),(8,[1,2,4],"E_RV_ADDRESS"),
        (8,[1,4,2],"E_RV_ADDRESS"),(8,[2,0,4],"E_RV_FORM"),(8,[0,4],"E_RV_TRIPLE"),
        (8,[1,4,0,1],"E_RV_TRIPLE"),(top,[1,0,4096],"E_RV_DISTANCE"),
        (top,[1,4100,0],"E_RV_DISTANCE"),(8,[0,4,0]*128,[-4]*128)]:
        test("이동표",size,nums,want)
    return cases


def trial(w,src,flags,name,expected):
    img=w/"current.elf"
    ref=w/"before.elf"
    for tool,f in ((BIN,img),(PARENT,ref)):
        execute(tool,"build",src,f,"--rv64",*flags)
    assert ref.read_bytes()==img.read_bytes()
    raw=old.segment(img)
    value,_,_=old.independent(raw)
    assert value==execute(BIN,"verify-rv64",img,src,*flags)==expected
    before=json.loads(execute(PARENT,"map-rv64",src,*flags))
    assert before==json.loads(execute(BIN,"map-rv64",src,*flags))
    base=before["base"]
    pairs=[]
    for off in range(0,len(raw),4):
        word=int.from_bytes(raw[off:off+4],"little")
        distance=decoded(word)
        if distance is None:
            continue
        target=base+off+distance
        assert base<=target<base+len(raw) and target%4==0
        pairs.append([base+off,distance,target])
    # Check each explanation in the short example, and the most distant
    # targets + batch boundaries for the larger programs.
    picks=pairs if name=="score" else [min(pairs,key=lambda r:r[1]),max(pairs,key=lambda r:r[1]),*pairs[126:130]]
    pages={}
    for pc,delta,target in picks:
        n=1+(pc-base)//128
        if n not in pages:
            doc=json.loads(execute(BIN,"explain-rv64","--page",n,src,*flags))
            assert doc["map"]==before and doc["addressRules"]==digest(DEST/"relocation.obc")
            assert doc["counts"]["J"]+doc["counts"]["B"]==len(pairs)
            for item in doc["instructions"]:
                pos=item["pc"]-base
                assert int(item["word"],16)==int.from_bytes(raw[pos:pos+4],"little")
                assert ("target" in item)==(item["form"] in ("J","B"))
            pages[n]=doc
        row=pages[n]["instructions"][(pc-base)//4%32]
        assert row["pc"]==pc and row["fields"][-1]==delta and row["target"]==target
    return dict(name=name,mode=flags,sha=digest(img),bytes=len(raw),value=value,count=len(pairs),
                shortest=min(p[1] for p in pairs),longest=max(p[1] for p in pairs),
                helper=before.get("arithmeticStart"),targets=picks)


def detail():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        nearby=w/"score"
        nearby.mkdir()
        tests=[trial(nearby,old.SAMPLE,[],"score","140")]
        source=w/"wide.omni"
        source.write_bytes(("1 function main\n1-1 output integer\n1-2 var n type:integer value:7\n"
             "1-3 loop mode:times count:2\n"+"".join(
                f"1-3-{i} set target:n value:n+1\n" for i in range(1,154))+
             "1-4 return tail(x:n)\n2 function tail\n2-1 input x type:integer\n"
             "2-2 output integer\n2-3 return x+1\n").encode())
        for j,flags in enumerate(old.MODES):
            folder=w/str(j)
            folder.mkdir()
            r=trial(folder,source,flags,"wide","314")
            assert r["shortest"]< -4096 and r["longest"]>=4096
            tests.append(r)
        return dict(compiler=digest(BIN),source=digest(ADDRESS),image=digest(DEST/"relocation.obc"),
                    boundaries=boundary(w),examples=tests)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    for name,result in (zip(("layouts","native"),previous()) if "--previous" in sys.argv else [("addresses",detail())]):
        path=BASE/(name+".json")
        if "--record" in sys.argv:
            driver.sealed(path,result)
        assert result==read(path)
        print("PASS",name,digest(path))
