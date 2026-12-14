"""Compare two compiler generations, actual bytes, independent VM and field-by-field Omnis."""
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
import json
import os
import subprocess
import sys
import tempfile

from build_encoding import (BASE,BIN,DEST,PARENT,ROOT,LAYOUT,INPUT,derive,table,read,digest)
from check_readback import driver
from check_batch import many
from test_rv64 import independent,program,segment

SAMPLE=ROOT/"examples/rv64/연속득점.omni"
SECOND=INPUT/"검산본문.omni"
MODES=[[],["--exact"],["--exact-small"],["--exact-opt"]]
REPORT=BASE/"layouts.json"


def execute(tool,*args,fail=None):
    p=subprocess.run([tool,*map(str,args)],capture_output=True,env=dict(os.environ,PATH=""),
                     timeout=60,stdin=subprocess.DEVNULL)
    if fail is not None:
        assert p.returncode!=0 and fail in p.stderr.decode() and not p.stdout,(args,p.returncode,p.stderr[:300])
        return
    assert not p.returncode and not p.stderr,(args,p.stderr.decode()[:350])
    return p.stdout.decode().strip()


def export(w,tool=BIN):
    source=w/"명령검산.omni"
    checker=w/"명령검산.obc"
    source.write_bytes(LAYOUT.read_bytes()+b"\n"+SECOND.read_bytes())
    execute(tool,"build",source,checker)
    return source,checker


def evaluate(checker,tests,tool=BIN):
    for start in range(0,len(tests),32):
        parts=tests[start:start+32]
        vals=many(checker,[("명령검산",[json.dumps(k),json.dumps(v,separators=(",",":"))]) for k,v,_ in parts],exe=tool)
        for (_,_,expected),v in zip(parts,vals,strict=True):
            assert v["value"]==expected,(parts[0],expected,v)


def validate(w):
    one=derive(PARENT,LAYOUT)
    assert one==derive(BIN,LAYOUT)
    obj,header,rows,limits=one
    assert (DEST/"generated_fields.h").read_text("utf8")==header and obj==(DEST/"fields.obc").read_bytes()
    bad=[]
    for i,j,v in [(0,1,0),(1,4,7),(4,5,12),(0,6,32),(0,7,0),(1,3,63),
                  (4,0,True),(3,0,103),(4,2,1),(1,8,6),(2,10,1),(0,0,0.0)]:
        changed=deepcopy(rows)
        changed[i][j]=v
        try:
            table(changed,limits,obj)
        except ValueError as e:
            bad.append(str(e))
        else:
            raise AssertionError((i,j,v))
    altered=deepcopy(limits)
    altered[3][5]*=2
    try:
        table(rows,altered,obj)
    except ValueError as e:
        bad.append(str(e))
    else:
        raise AssertionError("offset width")
    src,chk=export(w)
    before=w/"before.obc"
    execute(PARENT,"build",src,before)
    assert before.read_bytes()==chk.read_bytes()
    return chk,dict(rules=digest(DEST/"fields.obc"),source=digest(src),checker=digest(chk),malformed=bad)


def reference(kind,args):
    op,d,f,a,b,t=args
    if kind=="I":
        return (t&4095)<<20 | a<<15 | f<<12 | d<<7 | op
    if kind=="R":
        return t<<25 | b<<20 | a<<15 | f<<12 | d<<7 | op
    if kind=="S":
        return (t&4064)<<20 | b<<20 | a<<15 | f<<12 | (t&31)<<7 | op
    if kind=="J":
        return (t&0x100000)<<11 | (t&0x7fe)<<20 | (t&0x800)<<9 | (t&0xff000) | d<<7 | op
    assert kind=="B"
    return (t&4096)<<19 | (t&2016)<<20 | b<<20 | a<<15 | f<<12 | (t&30)<<7 | (t&2048)>>4 | op


def boundaries(checker):
    tests=[]
    for k,vector,first,last,stride in [
        ("I",[19,31,0,31,0],-2048,2047,1),("R",[51,31,7,31,31],0,127,1),
        ("S",[35,0,3,31,31],-2048,2047,1),("J",[111,31,0,0,0],-1048576,1048572,4),
        ("B",[99,0,1,31,31],-4096,4092,4)]:
        for n in sorted({first,first+stride,0,stride,last-stride,last,
                         *(i for i in (4,12,28,32,64,2044,2048,4096,-4,-32,-2048,-4096) if first<=i<=last)}):
            args=vector+[n]
            tests.append((k,args,f"성공({reference(k,args)})"))
        for n in [first-stride,last+stride,*([2,-2] if stride==4 else [])]:
            tests.append((k,vector+[n],'실패("E_RV_FIELDS")'))
    for k,words,code in [("U",[0]*6,"FORMAT"),("I",[0]*6,"OPCODE"),("J",[99,0,0,0,0,0],"OPCODE"),
                         ("B",[99,0,1,0,0],"FIELDS"),("R",[51,32,0,0,0,0],"FIELDS"),
                         ("S",[35,1,0,0,0,0],"FIELDS"),("I",[3,0,0,0,0,10**50],"FIELDS")]:
        tests.append((k,words,'실패("E_RV_'+code+'")'))
    evaluate(checker,tests)
    return dict(total=len(tests),rejected=sum(v.startswith("실패") for _,_,v in tests))


def walk(src,raw,flags,checker):
    original=json.loads(execute(PARENT,"map-rv64",src,*flags))
    assert original==json.loads(execute(BIN,"map-rv64",src,*flags))
    assert original["sha256"]==sha256(raw).hexdigest()
    tests=[]
    count={k:0 for k in "IRSJB"}
    locations=[]
    pages=(len(raw)+127)//128
    for index in range(pages):
        args=["--page",index+1] if index else []
        result=json.loads(execute(BIN,"explain-rv64",*args,src,*flags))
        assert result["map"]==original and result["words"]*4==len(raw)
        assert result["page"]==index+1 and result["more"]==(index+1<pages)
        assert result["rules"]==digest(DEST/"fields.obc")
        assert len(result["instructions"])==min(32,len(raw)//4-32*index)
        for item in result["instructions"]:
            p=4*len(tests)
            assert item["pc"]==original["base"]+p
            word=int.from_bytes(raw[p:p+4],"little")
            kind,fields=item["form"],item["fields"]
            assert int(item["word"],16)==word==reference(kind,fields)
            tests.append((kind,fields,f"성공({word})"))
            count[kind]+=1
        locations.append(result["counts"])
    assert all(x==count for x in locations) and all(count.values())
    evaluate(checker,tests)
    execute(BIN,"explain-rv64","--page",pages+1,src,*flags,fail="E_RV_PAGE")
    return dict(pages=pages,words=len(tests),forms=count,sha256=original["sha256"])


def report():
    cases=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        checker,proof=validate(w)
        points=boundaries(checker)
        for x in ("-1","0","8193","99999999999999999999","1e2","1x"):
            execute(BIN,"explain-rv64","--page",x,SAMPLE,fail="E_RV_PAGE")
        sample=w/"점수.ons"
        # Pin the package for source map equality across repeated verification.
        text=SAMPLE.read_text("utf-8-sig")
        pinned=w/"pinned.omni"
        pinned.write_text("\n".join(line+f' @id:"10000000-0000-4000-8000-{n:012x}"'
                          for n,line in enumerate(text.splitlines(),1) if line),encoding="utf8")
        execute(BIN,"pack",sample,pinned)
        itemized=[]
        for i,(name,src,expected) in enumerate([
            ("loop",SAMPLE,"140"),("package",sample,"140"),
            ("remainder",ROOT/"examples/rv64/나머지.omni","21"),
            ("fraction",program("1/3 + 1/6","rational"),"1/2"),
            ("large",program("12345678901234567890 * 10000000000"),"123456789012345678900000000000"),
            ("zero",program("7/0","rational"),"E_ZERO_DIVIDE")]):
            if isinstance(src,str):
                loc=w/(name+".omni")
                loc.write_bytes(src.encode())
                src=loc
            for j,flags in enumerate(MODES):
                if i>=3 and j==0:
                    continue
                images=[w/f"machine_{i}_{j}_{k}.elf" for k in (0,1)]
                for tool,path in zip((PARENT,BIN),images):
                    execute(tool,"build",src,path,"--rv64",*flags)
                assert images[0].read_bytes()==images[1].read_bytes()
                raw=segment(images[1])
                value,pc,_=independent(raw)
                assert value==expected,(name,flags,value)
                if name=="zero":
                    execute(BIN,"verify-rv64",images[1],src,*flags,fail=expected)
                else:
                    assert execute(BIN,"verify-rv64",images[1],src,*flags)==expected
                cases.append(dict(case=name,mode=flags,sha=digest(images[1]),value=value,bytes=len(raw),stop=pc))
                if (i,j) in ((0,0),(1,3)):
                    itemized.append(walk(src,raw,flags,checker))
    return dict(format="omnis-rv-layouts/1",compiler=digest(BIN),parent=digest(PARENT),table=proof,
                cases=cases,walks=itemized,fieldBounds=points,invalidPages=6+len(itemized))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    data=report()
    if "--record" in sys.argv:
        driver.sealed(REPORT,data)
    assert data==read(REPORT)
    print("PASS",len(data["cases"]),data["walks"],data["fieldBounds"])
